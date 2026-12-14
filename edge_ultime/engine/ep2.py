"""Détection Football Early Payout +2 buts (EP+2) par calibration Dixon-Coles exacte."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import UTC, datetime

from edge_ultime.config import DEFAULT_BANKROLL, DEFAULT_KELLY_FRACTION, MAX_ODDS_JOUER_MULTI, MIN_ODDS_JOUER
from edge_ultime.math.dixon_coles import calibrer_dixon_coles, proba_early_payout_2buts
from edge_ultime.math.kelly import effective_edge, kelly_stake_pct, stake_eur_ceil
from edge_ultime.math.matching import canonical_match_key
from edge_ultime.models import BookQuote, EP2Opp, SharpQuote


def detect_ep2_opportunities(
    sharp_quotes: list[SharpQuote],
    book_quotes: list[BookQuote],
    bankroll: float = DEFAULT_BANKROLL,
    min_ev: float = 0.025,
    min_bonus: float = 0.012,
    kelly_fraction: float = DEFAULT_KELLY_FRACTION,
    sharp_probs_by_match: dict[str, dict[tuple[str, str, float | None, str], float]] | None = None,
) -> list[EP2Opp]:
    """Calibre (lam_h, lam_a, rho) sur Pinnacle/Sharps Football et valorise EP+2 (Winamax/Betclic).

    Ne jamais appliquer au Tennis (Abandon exclu).
    """
    now = datetime.now(UTC)

    calibrated: dict[str, dict[str, float]] = {}

    if sharp_probs_by_match is not None:
        for mkey, pmap in sharp_probs_by_match.items():
            if not mkey.startswith("football|"):
                continue
            p_dom = pmap.get(("RESULTAT_1N2", "MATCH", None, "DOM"))
            p_nul = pmap.get(("RESULTAT_1N2", "MATCH", None, "NUL"))
            p_ext = pmap.get(("RESULTAT_1N2", "MATCH", None, "EXT"))
            if p_dom is None or p_nul is None or p_ext is None:
                continue

            totaux: list[tuple[float, float]] = [
                (float(ln), float(prob))
                for (mkt, per, ln, oc), prob in pmap.items()
                if mkt == "TOTAL" and per == "MATCH" and ln is not None and oc == "PLUS"
            ]
            totaux.sort(key=lambda t: (0 if abs(t[0] - 2.5) < 1e-6 else 1, abs(t[0] - 2.5)))
            p_btts = pmap.get(("BOTH_TEAMS_TO_SCORE", "MATCH", None, "YES"))

            cal = calibrer_dixon_coles(float(p_dom), float(p_nul), float(p_ext), totaux, p_btts=p_btts)
            if not cal:
                continue
            lh, la, rho = cal["lam_h"], cal["lam_a"], cal["rho"]
            calibrated[mkey] = {
                "DOM_win": float(p_dom),
                "EXT_win": float(p_ext),
                "DOM_ep2": proba_early_payout_2buts(lh, la, rho, "DOM"),
                "EXT_ep2": proba_early_payout_2buts(lh, la, rho, "EXT"),
            }
    else:
        # Regroupe les probabilités sharp Football par match canonique (fallback autonome)
        prio = {"pinnacle": 0, "matchbook": 1, "smarkets": 2}
        sharp_by_match: dict[str, dict[tuple[str, str, float | None, str], tuple[int, SharpQuote]]] = defaultdict(dict)
        for sq in sharp_quotes:
            if sq.sport != "football" or sq.period != "MATCH" or sq.corroboration_only:
                continue
            p = prio.get(sq.source, 9)
            mkey = canonical_match_key(sq.sport, sq.home, sq.away, sq.kickoff, sq.league)
            k = (sq.market, sq.period, sq.line, sq.outcome)
            prev = sharp_by_match[mkey].get(k)
            if prev is None or (p, sq.age_s or 9999) < (prev[0], prev[1].age_s or 9999):
                sharp_by_match[mkey][k] = (p, sq)

        for mkey, mmap in sharp_by_match.items():
            q_dom = mmap.get(("RESULTAT_1N2", "MATCH", None, "DOM"))
            q_nul = mmap.get(("RESULTAT_1N2", "MATCH", None, "NUL"))
            q_ext = mmap.get(("RESULTAT_1N2", "MATCH", None, "EXT"))
            if not q_dom or not q_nul or not q_ext:
                continue

            p_dom = float(q_dom[1].fair_prob)
            p_nul = float(q_nul[1].fair_prob)
            p_ext = float(q_ext[1].fair_prob)

            totaux_fb: list[tuple[float, float]] = [
                (float(ln), float(sq.fair_prob))
                for (mkt, per, ln, oc), (_pr, sq) in mmap.items()
                if mkt == "TOTAL" and per == "MATCH" and ln is not None and oc == "PLUS"
            ]
            totaux_fb.sort(key=lambda t: (0 if abs(t[0] - 2.5) < 1e-6 else 1, abs(t[0] - 2.5)))

            q_btts = mmap.get(("BOTH_TEAMS_TO_SCORE", "MATCH", None, "YES"))
            p_btts = float(q_btts[1].fair_prob) if q_btts else None

            cal = calibrer_dixon_coles(p_dom, p_nul, p_ext, totaux_fb, p_btts=p_btts)
            if not cal:
                continue

            lh, la, rho = cal["lam_h"], cal["lam_a"], cal["rho"]
            calibrated[mkey] = {
                "DOM_win": p_dom,
                "EXT_win": p_ext,
                "DOM_ep2": proba_early_payout_2buts(lh, la, rho, "DOM"),
                "EXT_ep2": proba_early_payout_2buts(lh, la, rho, "EXT"),
            }

    best_by_key: dict[tuple[str, str, str], EP2Opp] = {}
    for bq in book_quotes:
        if (
            bq.sport != "football"
            or not bq.ep_included
            or bq.market != "RESULTAT_1N2"
            or bq.period != "MATCH"
            or bq.outcome not in ("DOM", "EXT")
            or not (MIN_ODDS_JOUER <= bq.odds <= MAX_ODDS_JOUER_MULTI)
        ):
            continue

        mkey = canonical_match_key(bq.sport, bq.home, bq.away, bq.kickoff, bq.league)
        probs = calibrated.get(mkey)
        if not probs:
            continue

        oc = "DOM" if bq.outcome == "DOM" else "EXT"
        p_win = probs[f"{oc}_win"]
        p_ep2 = probs[f"{oc}_ep2"]
        bonus = p_ep2 - p_win
        if bonus < min_bonus:
            continue

        raw_ev = p_ep2 * bq.odds - 1.0
        if raw_ev < min_ev:
            continue

        eff = max(0.005, effective_edge(raw_ev))
        spct = kelly_stake_pct(bq.odds, eff, fraction=kelly_fraction, multiplier=1.0)
        if spct <= 0.0:
            continue
        stake_eur = stake_eur_ceil(spct, bankroll)
        team_name = bq.home if oc == "DOM" else bq.away
        opp_id = hashlib.sha1(f"ep2|{mkey}|{bq.bookmaker}|{oc}".encode("utf-8")).hexdigest()[:14]

        cand = EP2Opp(
            id=opp_id,
            match_key=mkey,
            sport="football",
            league=bq.league,
            home=bq.home,
            away=bq.away,
            kickoff=bq.kickoff,
            bookmaker=bq.bookmaker,
            bookmaker_label=bq.bookmaker_label,
            outcome=oc,
            team_name=team_name,
            book_odds=round(bq.odds, 3),
            p_win=round(p_win, 5),
            p_ep2=round(p_ep2, 5),
            bonus_ep=round(bonus, 5),
            ev=round(raw_ev, 5),
            kelly_stake_eur=stake_eur,
            url=bq.url,
            detected_at=now,
        )
        dedup_k = (mkey, bq.bookmaker, oc)
        prev = best_by_key.get(dedup_k)
        if prev is None or cand.ev > prev.ev:
            best_by_key[dedup_k] = cand

    out = list(best_by_key.values())
    out.sort(key=lambda o: -o.ev)
    return out
