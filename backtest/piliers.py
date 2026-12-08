"""Moteur de rejeu empirique sur données réelles pour chacun des piliers."""
from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from . import loaders
from .math_utils import (
    cluster_ci95,
    is_cloture_figee,
    is_finite_num,
    kelly_middle_stake,
    kelly_sports_stake,
    max_drawdown,
    parse_iso,
    sharpe_annualized,
)

# ---------------------------------------------------------------------------
# Constantes fidèles à cotes-value/cotes/simulation.py (état au 08/12/2026)
# ---------------------------------------------------------------------------
REGLES_STATUTS = frozenset({"gagne", "perdu", "demi_gagne", "demi_perdu", "rembourse"})
COTE_MAX_PRISE = 5.0
ECART_MIN_PRISE = 0.03
ECART_MIN_JEU = 0.04
ECART_MIN_BETCLIC = 0.10
AVANCE_MAX_JEU_H = 36.0
MISE_MIN_JEU = 4.0
BOOKMAKERS_EXCLUS = frozenset({"OlyBet"})
BOOKMAKERS_OBSERVES = frozenset({"Betclic"})
BOOKMAKERS_SEULEMENT_OBSERVES = frozenset({"Genybet"})
REPRISES = {"Winamax": datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)}
REFERENCES_ORDRE = [
    "Pinnacle", "Betfair", "Polymarket", "Matchbook",
    "Smarkets", "Kalshi", "Modèle", "Consensus",
]
REFERENCES_JOUEES = frozenset({"Pinnacle", "Polymarket", "Matchbook"})
REFERENCES_OBSERVEES = frozenset({"Betfair", "Smarkets", "Kalshi", "Modèle"})
REFERENCES_SEULES_OBSERVEES = frozenset({"Polymarket"})
SPORTS_MATCHBOOK_VERIFIES = frozenset({"football", "tennis"})
REFERENCES_AGE_PINNACLE = frozenset({"Pinnacle", "Consensus"})
MEME_RELEVE_S = 60
FENETRE_SOURCES_MIN = 15
PLAFOND_TICKET = 0.05
PLAFOND_MATCH = 0.05
DELAI_JOUABLE_S = 180
CLOTURE_MAX_MIN = 30.0

P2_START = datetime(2026, 11, 20, tzinfo=timezone.utc)
P3_START = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _decide_le(p: dict[str, Any]) -> datetime | None:
    t = parse_iso(p.get("detecte"))
    if t is None:
        return None
    d = parse_iso(p.get("decide_le"))
    return d if (d is not None and d > t) else t


def _motif_hors_regle(p: dict[str, Any], avance_max_h: float = AVANCE_MAX_JEU_H) -> str | None:
    cote, ecart = p.get("cote"), p.get("ecart")
    if is_finite_num(cote) and float(cote) > COTE_MAX_PRISE:
        return f"cote > {COTE_MAX_PRISE:g}"
    if is_finite_num(ecart) and round(float(ecart), 6) < ECART_MIN_PRISE:
        return "écart < 3 %"
    bk = p.get("bookmaker")
    if bk in BOOKMAKERS_EXCLUS:
        return str(bk)
    if bk in REPRISES:
        t = parse_iso(p.get("detecte"))
        if t is None or t < REPRISES[bk]:
            return str(bk)
    t = parse_iso(p.get("detecte"))
    debut = parse_iso(p.get("debut"))
    if t is not None and debut is not None and (debut - t).total_seconds() > avance_max_h * 3600.0:
        return f"plus de {avance_max_h:g} h"
    return None


def _cle_selection_unique(p: dict[str, Any]) -> tuple | None:
    if not p.get("match_id"):
        return None
    return tuple(p.get(c) for c in ("match_id", "marche", "periode", "ligne", "issue", "joueur"))


def _nombre_sources(reference: Any, refs: set[str]) -> int:
    kept = set(refs) & REFERENCES_JOUEES
    if reference in REFERENCES_JOUEES:
        kept.add(str(reference))
    elif kept <= REFERENCES_SEULES_OBSERVEES:
        return 0
    return len(kept)


def _motif_hors_jeu(
    p: dict[str, Any],
    sources: int,
    age_pin_max_s: int = 60,
    ecart_min_jeu: float = ECART_MIN_JEU,
) -> str | None:
    motif = _motif_hors_regle(p, AVANCE_MAX_JEU_H)
    if motif:
        return motif
    ecart = p.get("ecart")
    if is_finite_num(ecart) and round(float(ecart), 6) < ecart_min_jeu:
        return "écart < seuil"
    bk = p.get("bookmaker")
    if bk in BOOKMAKERS_SEULEMENT_OBSERVES:
        return f"{bk} (observé)"
    if bk in BOOKMAKERS_OBSERVES and (not is_finite_num(ecart) or round(float(ecart), 6) < ECART_MIN_BETCLIC):
        return f"{bk} (observé)"
    if bk == "Winamax" and sources < 2:
        return "Winamax, 1 source"
    ref = p.get("reference")
    if ref in REFERENCES_SEULES_OBSERVEES and sources < 2:
        return f"{ref} seul"
    if ref == "Matchbook" and p.get("sport") not in SPORTS_MATCHBOOK_VERIFIES and sources < 2:
        return f"Matchbook {p.get('sport')} seul"
    if ref in REFERENCES_OBSERVEES:
        return f"référence {ref}"
    if ref == "Consensus" and sources < 1:
        return "Consensus sans source"
    age = p.get("age_prix_pinnacle_s")
    if ref in REFERENCES_AGE_PINNACLE and sources < 2 and is_finite_num(age) and float(age) > age_pin_max_s:
        return f"prix Pinnacle > {age_pin_max_s} s"
    stake_unit = kelly_sports_stake(1000.0, float(p["cote"]), float(p["ecart"]), n_sources=sources, min_stake_pct=0.0)
    if stake_unit < MISE_MIN_JEU:
        return "mise < 4 €"
    return None


def _compteur_sources(paris: list[dict[str, Any]], age_pin_max_s: int = 60):
    premieres: dict[tuple, dict[str, datetime]] = {}
    for p in paris:
        k = _cle_selection_unique(p)
        r = p.get("reference")
        t = _decide_le(p)
        if k is None or t is None or r not in REFERENCES_JOUEES:
            continue
        if _motif_hors_regle(p, float("inf")) is not None:
            continue
        d = premieres.setdefault(k, {})
        if r not in d or t < d[r]:
            d[r] = t

    def compter(p: dict[str, Any]) -> int:
        k = _cle_selection_unique(p)
        d = premieres.get(k) if k is not None else None
        if not d:
            d = {}
        r = p.get("reference")
        t = _decide_le(p)
        if t is None:
            return _nombre_sources(r, set(d.keys()))
        n = _nombre_sources(r, {x for x, u in d.items() if u <= t + timedelta(seconds=MEME_RELEVE_S)})
        if _motif_hors_jeu(p, n, age_pin_max_s=age_pin_max_s) is not None:
            n = _nombre_sources(r, {x for x, u in d.items() if u <= t + timedelta(minutes=FENETRE_SOURCES_MIN)})
        return n

    return compter


def _premiers_par_selection(paris: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordre = {r: i for i, r in enumerate(REFERENCES_ORDRE)}
    premiers: dict[tuple, tuple[tuple[str, int], dict[str, Any]]] = {}
    for p in paris:
        k = _cle_selection_unique(p)
        if k is None:
            k = (id(p),)
        rang = (str(p.get("detecte") or ""), ordre.get(str(p.get("reference")), 99))
        if k not in premiers or rang < premiers[k][0]:
            premiers[k] = (rang, p)
    return [pair[1] for pair in premiers.values()]


def _groupes_match(paris: list[dict[str, Any]]) -> dict[int, str]:
    parent: dict[str, str] = {}

    def racine(c: str) -> str:
        parent.setdefault(c, c)
        while parent[c] != c:
            parent[c] = parent[parent[c]]
            c = parent[c]
        return c

    cles_par_p: dict[int, tuple[str, ...]] = {}
    for p in paris:
        out: list[str] = []
        nom = p.get("match_reference")
        if nom:
            out.append(f"{str(nom).strip().lower()}|{str(p.get('debut') or '')[:10]}")
        if p.get("match_id"):
            out.append(f"{p.get('bookmaker')}#{p['match_id']}")
        cles = tuple(out) or (str(p.get("id") or id(p)),)
        cles_par_p[id(p)] = cles
        r = racine(cles[0])
        for c in cles[1:]:
            a = racine(c)
            if a != r:
                parent[a] = r
    return {id(p): racine(cles_par_p[id(p)][0]) for p in paris}


def _clv_pinnacle(p: dict[str, Any]) -> float | None:
    if p.get("statut") in ("en_cours", "a_regler"):
        return None
    debut = parse_iso(p.get("debut"))
    if debut is None:
        return None
    if p.get("reference") == "Pinnacle":
        clv = p.get("clv")
        if clv is None:
            return None
        t = parse_iso(p.get("cloture_lue"))
        if t is None:
            return None
        if is_cloture_figee(p.get("lu_reference"), p.get("cote_juste"), p.get("cloture_lue"), p.get("cote_juste_cloture")):
            return None
        dt = (debut - t).total_seconds()
        return float(clv) if 0 < dt <= CLOTURE_MAX_MIN * 60.0 else None

    juste_clot = p.get("cote_juste_cloture_pinnacle")
    if not is_finite_num(juste_clot) or float(juste_clot) <= 1.0:
        return None
    t = parse_iso(p.get("cloture_pinnacle_lue"))
    if t is None:
        return None
    # cote juste pinnacle à la détection
    juste_det = None
    if is_finite_num(p.get("cote")) and is_finite_num(p.get("ecart_pinnacle")) and float(p["ecart_pinnacle"]) > -1.0:
        juste_det = float(p["cote"]) / (1.0 + float(p["ecart_pinnacle"]))
    if is_cloture_figee(p.get("detecte"), juste_det, p.get("cloture_pinnacle_lue"), float(juste_clot)):
        return None
    dt = (debut - t).total_seconds()
    return float(p["cote"]) / float(juste_clot) - 1.0 if 0 < dt <= CLOTURE_MAX_MIN * 60.0 else None


def _clv_jouable(p: dict[str, Any]) -> float | None:
    clv = _clv_pinnacle(p)
    cote = p.get("cote")
    jouable = p.get("cote_jouable")
    if clv is None or not is_finite_num(cote) or not is_finite_num(jouable):
        return None
    if float(cote) <= 1.0 or float(jouable) <= 1.0:
        return None
    return float(jouable) * (1.0 + clv) / float(cote) - 1.0


def _simuler_regle_sports(
    paris: list[dict[str, Any]],
    mode: str = "jouee_60",
    fraction: float = 0.125,
    cap_pct: float = 0.05,
) -> dict[str, Any]:
    """Rejoue une règle de cotes-value avec plafonds ticket + match sur 1 000 €."""
    age_max = 60 if mode in ("jouee_60", "fraiche") else 120
    sources_fn = _compteur_sources(paris, age_pin_max_s=age_max)

    if mode == "fraiche":
        candidats = [
            p for p in paris
            if p.get("reference") == "Pinnacle"
            and _motif_hors_regle(p, AVANCE_MAX_JEU_H) is None
            and p.get("bookmaker") not in BOOKMAKERS_SEULEMENT_OBSERVES
            and is_finite_num(p.get("age_prix_pinnacle_s"))
            and float(p["age_prix_pinnacle_s"]) < 60.0
        ]
    else:
        candidats = [
            p for p in paris
            if _motif_hors_jeu(p, sources_fn(p), age_pin_max_s=age_max) is None
        ]

    uniques = _premiers_par_selection(candidats)
    groupes = _groupes_match(uniques)
    engage: dict[str, float] = {}
    ordered = sorted(uniques, key=lambda p: _decide_le(p) or datetime.max.replace(tzinfo=timezone.utc))

    selected: list[tuple[dict[str, Any], float, int]] = []
    for p in ordered:
        n_src = sources_fn(p)
        stake_raw = kelly_sports_stake(
            1000.0, float(p["cote"]), float(p["ecart"]),
            n_sources=n_src, fraction=fraction, cap_pct=cap_pct, min_stake_pct=0.0,
        )
        k = groupes[id(p)]
        reste = max(0.0, 1000.0 * cap_pct - engage.get(k, 0.0))
        stake = round(min(stake_raw, reste), 2)
        if stake < MISE_MIN_JEU:
            continue
        engage[k] = engage.get(k, 0.0) + stake
        if p.get("statut") in REGLES_STATUTS and is_finite_num(p.get("mise")) and float(p["mise"]) > 0:
            selected.append((p, stake, n_src))

    def summarize(items: list[tuple[dict[str, Any], float, int]]) -> dict[str, Any]:
        if not items:
            return {"n": 0, "mises": 0.0, "gain": 0.0, "roi": None, "clv_match": None, "clv_ci95": None, "clv_n_match": 0, "espere_clv": 0.0, "max_dd_eur": 0.0, "paris_par_jour": 0.0}
        mises = sum(st for _, st, _ in items)
        gains = sum((float(p.get("gain") or 0.0) / float(p["mise"])) * st for p, st, _ in items)
        clv_by_match: dict[str, list[float]] = defaultdict(list)
        jouable_by_match: dict[str, list[float]] = defaultdict(list)
        espere_clv = 0.0
        clv_n_bets = 0
        equity = [1000.0]
        cur = 1000.0
        daily_pnl: dict[str, float] = defaultdict(float)
        dates: list[datetime] = []
        for p, st, _ in items:
            net = (float(p.get("gain") or 0.0) / float(p["mise"])) * st
            cur += net
            equity.append(cur)
            dt = _decide_le(p)
            if dt is not None:
                dates.append(dt)
                daily_pnl[dt.date().isoformat()] += net
            mk = groupes[id(p)]
            c = _clv_pinnacle(p)
            if c is not None:
                clv_by_match[mk].append(c)
                espere_clv += st * c
                clv_n_bets += 1
            cj = _clv_jouable(p)
            if cj is not None:
                jouable_by_match[mk].append(cj)

        clv_mean, clv_ci, clv_nm = cluster_ci95(clv_by_match)
        cj_mean, cj_ci, cj_nm = cluster_ci95(jouable_by_match)
        dd_eur, dd_pct = max_drawdown(equity)
        span_days = max(1, ((max(dates) - min(dates)).days + 1)) if dates else 1
        return {
            "n": len(items),
            "jours": span_days,
            "paris_par_jour": round(len(items) / span_days, 2),
            "mises": round(mises, 2),
            "gain": round(gains, 2),
            "roi": round(gains / mises, 4) if mises else None,
            "clv_n_paris": clv_n_bets,
            "clv_n_match": clv_nm,
            "clv_match": round(clv_mean, 4) if clv_mean is not None else None,
            "clv_ci95": round(clv_ci, 4) if clv_ci is not None else None,
            "clv_jouable_match": round(cj_mean, 4) if cj_mean is not None else None,
            "clv_jouable_n_match": cj_nm,
            "espere_clv": round(espere_clv, 2),
            "attendu_par_30j": round(espere_clv / span_days * 30.0, 2),
            "max_dd_eur": dd_eur,
            "max_dd_pct": dd_pct,
            "sharpe_annuel": sharpe_annualized([v / 1000.0 for v in daily_pnl.values()]),
            "daily_pnl": {k: round(v, 2) for k, v in sorted(daily_pnl.items())},
        }

    full = summarize(selected)
    p1 = summarize([(p, st, ns) for p, st, ns in selected if (_decide_le(p) or P2_START) < P2_START])
    oos = summarize([(p, st, ns) for p, st, ns in selected if (_decide_le(p) or P2_START) >= P2_START])
    p3 = summarize([(p, st, ns) for p, st, ns in selected if (_decide_le(p) or P2_START) >= P3_START])

    # Découpage par bookmaker et par sport (sur Full et OOS)
    by_book: dict[str, Any] = {}
    for bk in sorted({str(p.get("bookmaker")) for p, _, _ in selected}):
        sub = [(p, st, ns) for p, st, ns in selected if p.get("bookmaker") == bk]
        by_book[bk] = summarize(sub)
        by_book[bk].pop("daily_pnl", None)

    by_sport: dict[str, Any] = {}
    for sp in sorted({str(p.get("sport")) for p, _, _ in selected}):
        sub = [(p, st, ns) for p, st, ns in selected if p.get("sport") == sp]
        by_sport[sp] = summarize(sub)
        by_sport[sp].pop("daily_pnl", None)

    return {
        "mode": mode,
        "fraction": fraction,
        "full": full,
        "p1_in_sample": p1,
        "oos_post_20_11": oos,
        "p3_vps_dec": p3,
        "par_bookmaker": by_book,
        "par_sport": by_sport,
    }


def analyser_value_sports() -> dict[str, Any]:
    """Pilier 1 : rejeu complet cotes-value (<=60s, <=120s, fraîche, Kelly 1/8 vs 1/6 vs 1/4)."""
    paris = loaders.load_cotes_value_paris()
    jouee_60 = _simuler_regle_sports(paris, mode="jouee_60", fraction=0.125)
    jouee_120 = _simuler_regle_sports(paris, mode="jouee_120", fraction=0.125)
    fraiche_60 = _simuler_regle_sports(paris, mode="fraiche", fraction=0.125)
    kelly_1_6 = _simuler_regle_sports(paris, mode="jouee_60", fraction=1.0 / 6.0)
    kelly_1_4 = _simuler_regle_sports(paris, mode="jouee_60", fraction=0.25)

    # Extraire la série quotidienne principale avant nettoyage pour alléger JSON final
    daily_series = jouee_60["full"]["daily_pnl"]
    for block in (jouee_60, jouee_120, fraiche_60, kelly_1_6, kelly_1_4):
        for seg in ("full", "p1_in_sample", "oos_post_20_11", "p3_vps_dec"):
            block[seg].pop("daily_pnl", None)

    return {
        "nb_brut_total": len(paris),
        "jouee_60s_kelly_1_8": jouee_60,
        "jouee_120s_kelly_1_8": jouee_120,
        "observee_fraiche_60s": fraiche_60,
        "jouee_60s_kelly_1_6": kelly_1_6,
        "jouee_60s_kelly_1_4": kelly_1_4,
        "daily_pnl": daily_series,
    }


# ---------------------------------------------------------------------------
# Pilier 2 : Turf PMU Parimutuel
# ---------------------------------------------------------------------------
def analyser_turf() -> dict[str, Any]:
    """Pilier 2 : rejeu walk-forward 2026 + holdout 2024-25 + stress tests argent tardif."""
    strats_cibles = {
        "couple_CG_1.30",
        "couple_CP_1.30",
        "sp_P_1.05",
        "sp_G_1.10",
        "drz_P_fav",
        "placemod_P_trot",
        "steam_G",
        "favori_P",
    }
    grouped = loaders.load_turf_backtest_rows(strats_cibles)
    vf_turf = loaders.load_valuebet_fr_turf()

    out_strats: dict[str, Any] = {}
    daily_by_strat: dict[str, dict[str, float]] = {}
    for name in (
        "couple_CG_1.30", "couple_CP_1.30", "sp_P_1.05",
        "sp_G_1.10", "drz_P_fav", "placemod_P_trot", "steam_G", "favori_P",
    ):
        rows = grouped.get(name, [])
        if not rows:
            continue
        n = len(rows)
        gains_1u = [r["gain"] for r in rows]
        prof_1u = sum(gains_1u)
        roi = prof_1u / n
        sd = math.sqrt(sum((g - roi) ** 2 for g in gains_1u) / max(1, n - 1))
        z = (roi / (sd / math.sqrt(n))) if sd > 0 else 0.0

        # Ex top 1%
        sorted_g = sorted(gains_1u)
        cut = max(1, int(0.01 * n))
        ex1 = sorted_g[:-cut]
        roi_ex1 = sum(ex1) / len(ex1) if ex1 else 0.0

        # Regroupement journalier et mensuel
        by_day: dict[str, float] = defaultdict(float)
        by_month: dict[str, float] = defaultdict(float)
        eq = [0.0]
        cur = 0.0
        for r in rows:
            cur += r["gain"]
            eq.append(cur)
            by_day[r["date"]] += r["gain"]
            by_month[r["mois"]] += r["gain"]

        day_vals = list(by_day.values())
        day_mean = sum(day_vals) / len(day_vals)
        day_sd = math.sqrt(sum((v - day_mean) ** 2 for v in day_vals) / max(1, len(day_vals) - 1))
        z_day = (day_mean / (day_sd / math.sqrt(len(day_vals)))) if day_sd > 0 else 0.0

        dd_1u, _ = max_drawdown(eq)
        nb_jours = len(by_day)
        nb_mois_pos = sum(1 for v in by_month.values() if v > 0)
        nb_mois_tot = len(by_month)
        hits = sum(1 for r in rows if r["retour"] > 0)
        holdout = loaders.TURF_HOLDOUT_2024_2025.get(name)

        # Simulation 2€ et 5€ plats (base pour comparaison portefeuille)
        st2 = {
            "mise_eur": 2.0,
            "profit_2026_eur": round(prof_1u * 2.0, 2),
            "dd_max_eur": round(dd_1u * 2.0, 2),
        }
        st5 = {
            "mise_eur": 5.0,
            "profit_2026_eur": round(prof_1u * 5.0, 2),
            "dd_max_eur": round(dd_1u * 5.0, 2),
        }

        # Stress test argent tardif sur ROI holdout (ou 2026)
        ref_roi = holdout["roi"] if holdout else roi
        haircuts = {
            "final_100pct_roi": round(ref_roi, 4),
            "t_minus_2_50pct_roi": round(ref_roi * 0.50, 4),
            "stress_30pct_roi": round(ref_roi * 0.30, 4),
        }

        daily_by_strat[name] = {d: round(v, 4) for d, v in sorted(by_day.items())}
        out_strats[name] = {
            "pari": rows[0]["pari"],
            "n_paris_2026": n,
            "jours": nb_jours,
            "paris_par_jour": round(n / max(1, nb_jours), 1),
            "taux_reussite": round(hits / n, 4),
            "roi_2026": round(roi, 4),
            "z_2026": round(z, 2),
            "z_jour_2026": round(z_day, 2),
            "roi_ex_top1pct": round(roi_ex1, 4),
            "mois_positifs_2026": f"{nb_mois_pos}/{nb_mois_tot}",
            "dd_max_1u": dd_1u,
            "mise_2eur": st2,
            "mise_5eur": st5,
            "holdout_2024_2025": holdout,
            "haircut_argent_tardif": haircuts,
        }

    # Portefeuille Turf opérationnel retenu : couple_CG_1.30 > couple_CP_1.30 > sp_P_1.05 > sp_G_1.10
    # Plafond opérationnel fidèle à turf/docs/RESULTATS.md : max 22 paris/jour à la main (max 2/course), 2 € plats.
    core_strats = ("couple_CG_1.30", "couple_CP_1.30", "sp_P_1.05", "sp_G_1.10")
    prio = {s: idx for idx, s in enumerate(core_strats)}
    by_day_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in core_strats:
        for r in grouped.get(s, []):
            by_day_rows[r["date"]].append(r)

    core_daily_2eur: dict[str, float] = {}
    capped_n = 0
    capped_gain_1u = 0.0
    for d in sorted(by_day_rows):
        rows_ord = sorted(by_day_rows[d], key=lambda x: (prio.get(x["strategie"], 9), x["course_id"]))
        race_cnt: dict[str, int] = defaultdict(int)
        picked_gain = 0.0
        picked_cnt = 0
        for r in rows_ord:
            cid = r["course_id"]
            if race_cnt[cid] >= 2:
                continue
            race_cnt[cid] += 1
            picked_gain += r["gain"]
            picked_cnt += 1
            if picked_cnt >= 22:
                break
        capped_n += picked_cnt
        capped_gain_1u += picked_gain
        core_daily_2eur[d] = round(picked_gain * 2.0, 2)

    return {
        "strategies": out_strats,
        "portefeuille_turf_plafonne_22j": {
            "jours": len(core_daily_2eur),
            "paris": capped_n,
            "paris_par_jour": round(capped_n / max(1, len(core_daily_2eur)), 1),
            "roi_final_2026": round(capped_gain_1u / max(1, capped_n), 4),
            "gain_mensuel_2eur_brut_final": round(capped_gain_1u * 2.0 / max(1, len(core_daily_2eur)) * 30.0, 2),
        },
        "daily_pnl_core_2eur_pools_finaux": core_daily_2eur,
        "valuebet_fr_offline_sg": {
            "n_paris": vf_turf.get("n_bets"),
            "roi": vf_turf.get("roi"),
            "takeout_moyen": vf_turf.get("avg_takeout"),
            "z": vf_turf.get("z_score"),
        },
    }


# ---------------------------------------------------------------------------
# Pilier 3 : Props Joueurs NBA/NHL
# ---------------------------------------------------------------------------
def analyser_props() -> dict[str, Any]:
    """Pilier 3 : rejeu props_papier.json (148 réglés vs Pinnacle) + cotes-lab props_us."""
    doc = loaders.load_props_papier()
    paris = doc.get("paris", [])
    regles = [p for p in paris if p.get("statut") in ("gagne", "perdu", "rembourse")]
    regles_sorted = sorted(regles, key=lambda p: str(p.get("detecte") or p.get("debut") or ""))

    mises_10 = sum(float(p.get("mise") or 10.0) for p in regles_sorted)
    gains_10 = sum(float(p.get("gain") or 0.0) for p in regles_sorted)
    clvs = [float(p["clv"]) for p in regles_sorted if is_finite_num(p.get("clv"))]
    by_day_kelly: dict[str, float] = defaultdict(float)
    mises_kelly = 0.0
    gains_kelly = 0.0
    eq = [1000.0]
    cur = 1000.0
    dates: list[datetime] = []

    for p in regles_sorted:
        cote = float(p.get("cote") or 0.0)
        ecart = float(p.get("ecart") or 0.0)
        # Kelly prudent 1/12 avec plafond 1.5% pour props (risque limitation + interpolation)
        st = 0.0
        if cote > 1.0 and ecart >= 0.04:
            st = min(15.0, round(1000.0 * (1.0 / 12.0) * ecart / (cote - 1.0), 2))
        if st < 2.0:
            st = 5.0  # simulation plancher 5€ sur props éligibles
        m_base = float(p.get("mise") or 10.0)
        net = (float(p.get("gain") or 0.0) / m_base) * st if m_base > 0 else 0.0
        mises_kelly += st
        gains_kelly += net
        cur += net
        eq.append(cur)
        dt = parse_iso(p.get("detecte") or p.get("debut"))
        if dt is not None:
            dates.append(dt)
            by_day_kelly[dt.date().isoformat()] += net

    dd_eur, dd_pct = max_drawdown(eq)
    span = max(1, (max(dates) - min(dates)).days + 1) if dates else 1

    # cotes-lab props_us live
    lab = loaders.load_cotes_lab_data()
    lab_props = [p for p in lab.get("paris_papier", []) if p.get("strategie") == "props_us"]
    lab_reg = [p for p in lab_props if p.get("statut") in ("gagne", "perdu", "rembourse")]
    lab_mises = sum(float(p.get("mise") or 0.0) for p in lab_reg)
    lab_gains = sum(float(p.get("profit") if p.get("profit") is not None else (p.get("gain") or 0.0)) for p in lab_reg)

    return {
        "cotes_value_props_papier": {
            "n_total": len(paris),
            "n_regles": len(regles_sorted),
            "paris_par_jour": round(len(regles_sorted) / span, 2),
            "fixe_10eur_mises": round(mises_10, 2),
            "fixe_10eur_gain": round(gains_10, 2),
            "fixe_10eur_roi": round(gains_10 / mises_10, 4) if mises_10 else None,
            "clv_n": len(clvs),
            "clv_moyenne": round(sum(clvs) / len(clvs), 4) if clvs else None,
            "espere_clv_kelly": round(sum(c * (mises_kelly / max(1, len(regles_sorted))) for c in clvs), 2),
            "sim_kelly_mises": round(mises_kelly, 2),
            "sim_kelly_gain": round(gains_kelly, 2),
            "sim_kelly_roi": round(gains_kelly / mises_kelly, 4) if mises_kelly else None,
            "max_dd_eur": dd_eur,
        },
        "cotes_lab_props_us": {
            "n_total": len(lab_props),
            "n_regles": len(lab_reg),
            "mises": round(lab_mises, 2),
            "gain": round(lab_gains, 2),
            "roi": round(lab_gains / lab_mises, 4) if lab_mises else None,
        },
        "daily_pnl": {k: round(v, 2) for k, v in sorted(by_day_kelly.items())},
    }


# ---------------------------------------------------------------------------
# Pilier 4 : Milieux Euria Phase A
# ---------------------------------------------------------------------------
def _infer_euria_model(e: dict[str, Any]) -> str:
    if e.get("modele"):
        return str(e["modele"])
    if e.get("estime") is False:
        return "pinnacle"
    if e.get("sport") == "football" and e.get("marche") == "TOTAL":
        return "poisson"
    return "normale"


def _euria_upm(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_m: dict[str, dict[str, Any]] = {}
    for e in items:
        cle = str(e.get("cle") or "")
        parts = cle.split("|")
        mk = f"{parts[0]}|{parts[1]}" if len(parts) >= 2 and parts[0] and parts[1] else f"{e.get('match')}|{str(e.get('debut'))[:10]}"
        cur_ev = float(e.get("esperance_initiale") or -999.0)
        prev_ev = float(by_m[mk].get("esperance_initiale") or -999.0) if mk in by_m else -1e9
        if mk not in by_m or cur_ev > prev_ev:
            by_m[mk] = e
    return sorted(by_m.values(), key=lambda x: str(x.get("debut") or x.get("premier") or ""))


def analyser_euria() -> dict[str, Any]:
    """Pilier 4 : comparaison Normale cassée vs Exact Pinnacle vs Phase A stricte."""
    episodes = loaders.load_euria_episodes()
    settled = [e for e in episodes if e.get("resultat_100") is not None]

    normale_broken = _euria_upm([
        e for e in settled
        if _infer_euria_model(e) == "normale" and float(e.get("esperance_initiale") or -999.0) > 0.0
    ])
    pinnacle_ev_pos = _euria_upm([
        e for e in settled
        if _infer_euria_model(e) == "pinnacle" and float(e.get("esperance_initiale") or -999.0) > 0.0
    ])

    def passes_phase_a(e: dict[str, Any]) -> bool:
        mod = _infer_euria_model(e)
        if mod not in ("pinnacle", "poisson", "autre_reference"):
            return False
        if mod == "poisson" and not (e.get("sport") == "football" and e.get("marche") == "TOTAL"):
            return False
        if mod == "autre_reference" and "Polymarket" in str(e.get("autre_reference") or ""):
            return False
        bks = set(e.get("bookmakers") or [])
        if bks & {"Vbet", "OlyBet"}:
            return False
        cotes = e.get("cotes") or []
        if len(cotes) < 2 or min(cotes) < 1.35:
            return False
        de, a = e.get("de"), e.get("a")
        if isinstance(de, int) and isinstance(a, int) and (a - de + 1) > 10 and min(cotes) < 1.25:
            return False
        if float(e.get("esperance_initiale") or -999.0) < 0.5:
            return False
        if float(e.get("hors_100") or -999.0) < -20.0:
            return False
        return True

    phase_a_upm = _euria_upm([e for e in settled if passes_phase_a(e)])

    def stats_euria(upm: list[dict[str, Any]], use_kelly: bool = False) -> dict[str, Any]:
        if not upm:
            return {"n_matchs": 0, "tombes": 0, "attendus": 0.0, "roi_100": None, "gain_kelly_eur": 0.0}
        tombes = sum(1 for e in upm if e.get("tombe"))
        att = sum(float(e.get("p_milieu_initiale") or 0.0) for e in upm)
        ev_100 = sum(float(e.get("esperance_initiale") or 0.0) for e in upm) / len(upm)
        roi_100 = sum(float(e.get("resultat_100") or 0.0) for e in upm) / len(upm)
        mises_k = 0.0
        gains_k = 0.0
        daily_pnl: dict[str, float] = defaultdict(float)
        eq = [1000.0]
        cur = 1000.0
        for e in upm:
            st = kelly_middle_stake(
                1000.0,
                float(e.get("esperance_initiale") or 0.0),
                float(e.get("milieu_100") or 0.0),
                float(e.get("hors_100") or -10.0),
            ) if use_kelly else 100.0
            net = (float(e.get("resultat_100") or 0.0) / 100.0) * st
            mises_k += st
            gains_k += net
            cur += net
            eq.append(cur)
            d = str(e.get("debut") or e.get("premier") or "")[:10]
            if d:
                daily_pnl[d] += net
        dd_eur, _ = max_drawdown(eq)
        return {
            "n_matchs": len(upm),
            "tombes": tombes,
            "attendus": round(att, 2),
            "ev_moyenne_100": round(ev_100, 2),
            "roi_100": round(roi_100 / 100.0, 4),
            "mises_eur": round(mises_k, 2),
            "gain_eur": round(gains_k, 2),
            "max_dd_eur": dd_eur,
            "daily_pnl": {k: round(v, 2) for k, v in sorted(daily_pnl.items())},
        }

    st_norm = stats_euria(normale_broken, use_kelly=True)
    st_norm.pop("daily_pnl", None)
    st_pin = stats_euria(pinnacle_ev_pos, use_kelly=True)
    daily_pin = st_pin.pop("daily_pnl", {})
    st_pa = stats_euria(phase_a_upm, use_kelly=True)
    st_pa.pop("daily_pnl", None)

    return {
        "nb_episodes_total": len(episodes),
        "normale_non_calibree_upm": st_norm,
        "pinnacle_exact_ev_pos_upm": st_pin,
        "phase_a_stricte_upm": st_pa,
        "daily_pnl": daily_pin,
    }


# ---------------------------------------------------------------------------
# Pilier 5/6 : Boosts, Règles Spéciales (EP+2) & Cotes-Lab
# ---------------------------------------------------------------------------
def analyser_promos_lab() -> dict[str, Any]:
    """Piliers 5 & 6 : empirical cotes-boostees (979), cotes-value boosts (95), et cotes-lab."""
    boosts = loaders.load_boosts_datasets()
    ci = boosts["conseil_initial"]
    br = list(boosts["boosts_resultats"].values())
    br_reg = [x for x in br if x.get("statut") in ("gagne", "perdu", "rembourse")]
    br_mises = sum(float(x.get("mise") or 0.0) for x in br_reg)
    br_gains = sum(float(x.get("gain") or 0.0) for x in br_reg)

    lab = loaders.load_cotes_lab_data()
    lab_bilan = lab.get("bilan", {}).get("strategies", [])
    lab_summary = {}
    for s in lab_bilan:
        sid = s.get("id")
        if not sid:
            continue
        lab_summary[sid] = {
            "nom": s.get("nom"),
            "n_paris": s.get("nb_paris"),
            "n_decides": s.get("nb_decides"),
            "mises": s.get("mises_totales"),
            "gain_net": s.get("gain_net"),
            "roi": s.get("roi"),
            "ev_moyenne": s.get("ev_moyenne"),
            "z_score": s.get("z_score"),
            "clv_moyenne": s.get("clv_moyenne"),
        }

    dims = ci.get("dimensions", {})
    return {
        "cotes_boostees_979": {
            "global": ci.get("global"),
            "par_type": dims.get("type"),
            "par_sport": dims.get("sport"),
            "par_hausse": dims.get("hausse"),
            "par_bookmaker": dims.get("bookmaker"),
            "validation_walk_forward": ci.get("validation", {}).get("classes"),
        },
        "cotes_value_boosts_95": {
            "n_regles": len(br_reg),
            "mises": round(br_mises, 2),
            "gain": round(br_gains, 2),
            "roi": round(br_gains / br_mises, 4) if br_mises else None,
        },
        "cotes_lab_live": lab_summary,
    }
