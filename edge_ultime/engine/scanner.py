"""Orchestrateur de scan Edge Ultime : 2 cadences (rapide 60s / complète 300s), Sniper Stage 2, Anti-Steam et alertes."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from edge_ultime.alertes.pushover import PushoverRouter
from edge_ultime.config import (
    ANJ_BOOKMAKERS,
    HORIZON_HOURS,
    MIN_RAW_EDGE_SURVEILLER,
    PINNACLE_FRESH_SNIPER_S,
    SHARP_SOURCES,
    get_bankroll,
)
from edge_ultime.db import Database
from edge_ultime.engine.ep2 import detect_ep2_opportunities
from edge_ultime.engine.ledger import LedgerService
from edge_ultime.math.arbitrage import find_anj_middles, find_anj_surebets
from edge_ultime.math.kelly import (
    asymmetric_bankroll,
    cap_match_stakes,
    check_anti_steam,
    classify_verdict_and_confidence,
    effective_edge,
    kelly_stake_pct,
    min_playable_odds,
    sharp_multiplier,
    stake_eur_ceil,
)
from edge_ultime.math.matching import canonical_match_key, match_pair_score
from edge_ultime.models import (
    BookQuote,
    EP2Opp,
    FreshnessTier,
    MiddleOpp,
    Opportunity,
    ScanSummary,
    SharpDetail,
    SharpQuote,
    Surebet,
)
from edge_ultime.sources.base import FetchResult
from edge_ultime.sources.betclic import collect_betclic
from edge_ultime.sources.betconstruct import collect_betconstruct
from edge_ultime.sources.matchbook import collect_matchbook
from edge_ultime.sources.netbet import collect_netbet
from edge_ultime.sources.pinnacle import collect_pinnacle, fetch_single_matchup_fresh
from edge_ultime.sources.pmu import collect_pmu
from edge_ultime.sources.polymarket import collect_polymarket
from edge_ultime.sources.smarkets import collect_smarkets
from edge_ultime.sources.unibet_psel import collect_unibet_psel
from edge_ultime.sources.winamax import collect_winamax

log = logging.getLogger("edge_ultime.scanner")

_INVERT_OUTCOME = {"DOM": "EXT", "EXT": "DOM"}
_INVERT_MARKET = {"TOTAL_DOM": "TOTAL_EXT", "TOTAL_EXT": "TOTAL_DOM"}
_HANDICAP_MARKETS = {"HANDICAP", "JEUX_HANDICAP", "SETS_HANDICAP", "POINTS_HANDICAP"}

_FRESHNESS_WEIGHT: dict[FreshnessTier, float] = {
    "LIVE_EXCHANGE": 2.5,
    "PINNACLE_SNIPER": 2.2,
    "PINNACLE_CACHE": 1.2,
    "STALE": 0.5,
    "POLYMARKET_ONLY": 0.25,
}
_FRESHNESS_RANK: dict[FreshnessTier, int] = {
    "LIVE_EXCHANGE": 0,
    "PINNACLE_SNIPER": 1,
    "PINNACLE_CACHE": 2,
    "STALE": 3,
    "POLYMARKET_ONLY": 4,
}


def _norm_line(val: float | None) -> float | None:
    if val is None:
        return None
    v = round(float(val), 4)
    return 0.0 if v == 0.0 else v


def _lookup_sharp_quote(
    sharp_map: dict[tuple[str, str, float | None, str], SharpQuote],
    market: str,
    period: str,
    line: float | None,
    outcome: str,
    inverted: bool,
) -> SharpQuote | None:
    if not inverted:
        return sharp_map.get((market, period, _norm_line(line), outcome))
    oc = _INVERT_OUTCOME.get(outcome, outcome)
    mkt = _INVERT_MARKET.get(market, market)
    ln = _norm_line(-float(line)) if (line is not None and market in _HANDICAP_MARKETS) else _norm_line(line)
    return sharp_map.get((mkt, period, ln, oc))


def _dedup_book_quotes(quotes: list[BookQuote]) -> list[BookQuote]:
    best: dict[tuple[str, str, str, str, float | None, str], BookQuote] = {}
    for q in quotes:
        mkey = canonical_match_key(q.sport, q.home, q.away, q.kickoff, q.league)
        k = (mkey, q.bookmaker, q.market, q.period, _norm_line(q.line), q.outcome)
        prev = best.get(k)
        if prev is None or q.odds > prev.odds:
            best[k] = q
    return list(best.values())


def _consensus_sharp(candidates: list[SharpQuote]) -> dict[str, Any] | None:
    if not candidates:
        return None
    non_poly = [sq for sq in candidates if sq.source in ("pinnacle", "matchbook", "smarkets") and not sq.corroboration_only]
    poly = [sq for sq in candidates if sq.source == "polymarket"]

    if not non_poly:
        if not poly:
            return None
        ref = poly[0]
        return {
            "fair_prob": ref.fair_prob,
            "non_poly_count": 0,
            "total_sources": len({s.source for s in poly}),
            "primary_sharp": "polymarket",
            "sharp_age_s": ref.age_s,
            "freshness_tier": "POLYMARKET_ONLY",
            "sharp_sources": ["polymarket"],
            "sharp_details": [
                SharpDetail(
                    source=ref.source,
                    fair_prob=ref.fair_prob,
                    fair_odds=ref.fair_odds,
                    age_s=ref.age_s,
                    freshness=ref.freshness,
                    liquidity=ref.liquidity,
                    is_sniper=ref.is_sniper,
                )
            ],
        }

    # Meilleur représentant par source non-poly
    by_src: dict[str, SharpQuote] = {}
    for sq in non_poly:
        prev = by_src.get(sq.source)
        if prev is None or (
            _FRESHNESS_RANK.get(sq.freshness, 9),
            sq.age_s if sq.age_s is not None else 9999,
        ) < (
            _FRESHNESS_RANK.get(prev.freshness, 9),
            prev.age_s if prev.age_s is not None else 9999,
        ):
            by_src[sq.source] = sq

    ordered = sorted(
        by_src.values(),
        key=lambda s: (_FRESHNESS_RANK.get(s.freshness, 9), s.age_s if s.age_s is not None else 9999),
    )
    anchor = ordered[0]
    concordant = [s for s in ordered if abs(s.fair_prob - anchor.fair_prob) <= 0.06]
    if not concordant:
        concordant = [anchor]

    w_sum = 0.0
    p_sum = 0.0
    for s in concordant:
        w = _FRESHNESS_WEIGHT.get(s.freshness, 1.0)
        w_sum += w
        p_sum += w * s.fair_prob
    fair_prob = min(0.995, max(0.005, p_sum / w_sum))

    concordant_poly = [p for p in poly if abs(p.fair_prob - fair_prob) <= 0.06]
    all_details = [
        SharpDetail(
            source=s.source,
            fair_prob=s.fair_prob,
            fair_odds=s.fair_odds,
            age_s=s.age_s,
            freshness=s.freshness,
            liquidity=s.liquidity,
            is_sniper=s.is_sniper,
        )
        for s in concordant + concordant_poly[:1]
    ]
    sources_names = [s.source for s in concordant] + ([concordant_poly[0].source] if concordant_poly else [])
    ages = [s.age_s for s in concordant if s.age_s is not None]
    best_age = 0 if anchor.freshness == "LIVE_EXCHANGE" else (min(ages) if ages else None)

    return {
        "fair_prob": fair_prob,
        "non_poly_count": len(concordant),
        "total_sources": len(sources_names),
        "primary_sharp": anchor.source,
        "sharp_age_s": best_age,
        "freshness_tier": anchor.freshness,
        "sharp_sources": sources_names,
        "sharp_details": all_details,
    }


_CORE_HEALTH_SOURCES = frozenset({"pinnacle", "pmu", "winamax", "betclic", "unibet_psel"})


class EdgeScanner:
    """Scanner temps réel multi-sources ANJ & Sharps avec Sniper Pinnacle et Anti-Steam."""

    def __init__(
        self,
        db: Database,
        pushover: PushoverRouter | None = None,
        env: dict[str, str] | None = None,
        collectors: dict[str, Callable[[], FetchResult]] | None = None,
        sniper_fn: Callable[[list[tuple[str, str]], dict[str, dict[str, Any]], str, float], dict[str, list[SharpQuote]]] | None = None,
    ):
        self.db = db
        self.pushover = pushover or PushoverRouter(db, env=env)
        self.ledger = LedgerService(db)
        self.env = env
        self.sniper_fn = sniper_fn or fetch_single_matchup_fresh
        self._custom_collectors = collectors

    def _build_collectors(self, mode: str) -> dict[str, Callable[[], FetchResult]]:
        if self._custom_collectors is not None:
            if mode == "fast":
                return {k: v for k, v in self._custom_collectors.items() if k not in ("vbet", "olybet")}
            return dict(self._custom_collectors)

        cols: dict[str, Callable[[], FetchResult]] = {
            "pinnacle": lambda: collect_pinnacle(HORIZON_HOURS, timeout_s=28.0),
            "matchbook": lambda: collect_matchbook(HORIZON_HOURS, timeout_s=16.0),
            "smarkets": lambda: collect_smarkets(HORIZON_HOURS, timeout_s=15.0),
            "polymarket": lambda: collect_polymarket(HORIZON_HOURS, timeout_s=12.0),
            "pmu": lambda: collect_pmu(HORIZON_HOURS, timeout_s=35.0),
            "unibet_psel": lambda: collect_unibet_psel(HORIZON_HOURS, timeout_s=35.0),
            "winamax": lambda: collect_winamax(HORIZON_HOURS, timeout_s=40.0),
            "betclic": lambda: collect_betclic(HORIZON_HOURS, timeout_s=35.0),
            "netbet": lambda: collect_netbet(HORIZON_HOURS, timeout_s=30.0),
        }
        if mode == "complete":
            cols["vbet"] = lambda: collect_betconstruct("vbet", HORIZON_HOURS, timeout_s=30.0)
            cols["olybet"] = lambda: collect_betconstruct("olybet", HORIZON_HOURS, timeout_s=30.0)
        return cols

    def _record_source_health(self, res: FetchResult, now: datetime) -> None:
        now_iso = now.isoformat()
        cnt = len(res.sharp_quotes) if res.role == "sharp" else len(res.book_quotes)
        self.db.upsert_source_health(
            {
                "source_name": res.source_name,
                "display_name": res.display_name,
                "role": res.role,
                "ok": res.ok,
                "quotes_count": cnt,
                "matches_count": res.matches_count,
                "latency_ms": res.latency_ms,
                "last_ok_at": now_iso if res.ok else None,
                "last_error": res.error,
                "age_median_s": res.age_median_s,
                "updated_at": now_iso,
            }
        )
        streak_key = f"err_streak|{res.source_name}"
        if res.ok:
            if self.db.get_meta(streak_key, "0") != "0":
                self.db.set_meta(streak_key, "0", now=now)
        else:
            prev = int(self.db.get_meta(streak_key, "0") or "0")
            streak = prev + 1
            self.db.set_meta(streak_key, str(streak), now=now)
            if streak == 5 and res.source_name in _CORE_HEALTH_SOURCES:
                self.pushover.send_health_alert(res.display_name, res.error or "0 cote collectée", now=now)

    def run_cycle(self, mode: str = "fast", now: datetime | None = None) -> ScanSummary:
        t0 = time.monotonic()
        ref_now = now or datetime.now(UTC)
        now_iso = ref_now.isoformat()

        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO cycles(started_at, mode, status) VALUES (?, ?, 'running')",
                (now_iso, mode),
            )
            cycle_id = int(cur.lastrowid)

        cfg = self.db.get_settings()
        env_br = get_bankroll(self.env)
        cur_br = float(cfg.get("bankroll") or env_br)
        ref_br = float(cfg.get("reference_bankroll") or env_br)
        eff_br = asymmetric_bankroll(ref_br, cur_br)
        if eff_br != ref_br:
            self.db.update_settings({"reference_bankroll": eff_br})
        kelly_frac = float(cfg.get("kelly_fraction") or 0.125)

        collectors = self._build_collectors(mode)
        sharp_quotes: list[SharpQuote] = []
        book_quotes_raw: list[BookQuote] = []
        pinnacle_meta: dict[str, Any] = {}

        with ThreadPoolExecutor(max_workers=min(8, max(1, len(collectors)))) as pool:
            futs = {pool.submit(fn): name for name, fn in collectors.items()}
            for fut in as_completed(futs):
                name = futs[fut]
                try:
                    res = fut.result()
                except Exception as exc:
                    res = FetchResult(
                        source_name=name,
                        display_name=name,
                        role="sharp" if name in SHARP_SOURCES else "bookmaker",
                        ok=False,
                        error=type(exc).__name__,
                    )
                self._record_source_health(res, ref_now)
                if res.role == "sharp":
                    sharp_quotes.extend(res.sharp_quotes)
                    if res.source_name == "pinnacle" and res.meta:
                        pinnacle_meta = res.meta
                else:
                    book_quotes_raw.extend(res.book_quotes)

        book_quotes = _dedup_book_quotes(book_quotes_raw)

        # Historisation Anti-Steam WAL
        qh_rows: list[tuple[str, str, float, str]] = []
        books_by_match: dict[str, list[BookQuote]] = defaultdict(list)
        for bq in book_quotes:
            mkey = canonical_match_key(bq.sport, bq.home, bq.away, bq.kickoff, bq.league)
            books_by_match[mkey].append(bq)
            skey = f"{mkey}|{bq.market}|{bq.period}|{_norm_line(bq.line)}|{bq.outcome}"
            qh_rows.append((skey, bq.bookmaker, float(bq.odds), now_iso))
        self.db.record_quotes_history(qh_rows)

        # Groupement des événements sharp par (source, sport, match_id)
        sharp_events_by_sport: dict[str, dict[tuple[str, str], dict[str, Any]]] = defaultdict(dict)
        for sq in sharp_quotes:
            ek = (sq.source, sq.match_id)
            ev = sharp_events_by_sport[sq.sport].get(ek)
            if ev is None:
                ev = {
                    "source": sq.source,
                    "match_id": sq.match_id,
                    "raw_matchup_id": sq.raw_matchup_id,
                    "sport": sq.sport,
                    "home": sq.home,
                    "away": sq.away,
                    "kickoff": sq.kickoff,
                    "league": sq.league,
                    "quotes": {},
                }
                sharp_events_by_sport[sq.sport][ek] = ev
            ev["quotes"][(sq.market, sq.period, _norm_line(sq.line), sq.outcome)] = sq

        # Association ANJ <-> Sharp Stage 1
        matched_sharps: dict[str, dict[str, tuple[dict[str, Any], bool]]] = {}
        for mkey, bqs in books_by_match.items():
            ref_b = bqs[0]
            sport_evs = sharp_events_by_sport.get(ref_b.sport, {})
            if not sport_evs:
                continue
            best_by_src: dict[str, tuple[float, dict[str, Any], bool]] = {}
            for _ek, ev in sport_evs.items():
                mp = match_pair_score(
                    ref_b.home,
                    ref_b.away,
                    ref_b.kickoff,
                    ev["home"],
                    ev["away"],
                    ev["kickoff"],
                    sport=ref_b.sport,
                    league_a=ref_b.league,
                    league_b=ev["league"],
                )
                if not mp:
                    continue
                score, inverted = mp
                src = ev["source"]
                prev = best_by_src.get(src)
                if prev is None or score > prev[0]:
                    best_by_src[src] = (score, ev, inverted)
            if best_by_src:
                matched_sharps[mkey] = {src: (ev, inv) for src, (_sc, ev, inv) in best_by_src.items()}

        # Stage 2 Sniper : rafraîchit Pinnacle à 0–30 s sur toute cote candidate périmée (y compris lignes alt)
        sniper_pairs: list[tuple[str, str]] = []
        seen_sniper_ids: set[str] = set()
        for mkey, src_map in matched_sharps.items():
            if "pinnacle" not in src_map:
                continue
            pin_ev, inv = src_map["pinnacle"]
            raw_mid = pin_ev.get("raw_matchup_id")
            if not raw_mid or str(raw_mid) in seen_sniper_ids:
                continue
            for bq in books_by_match[mkey]:
                sq = _lookup_sharp_quote(pin_ev["quotes"], bq.market, bq.period, bq.line, bq.outcome, inv)
                if not sq:
                    continue
                is_stale_quote = (sq.age_s is None or sq.age_s > PINNACLE_FRESH_SNIPER_S) and not sq.is_sniper
                if is_stale_quote and (bq.odds * sq.fair_prob - 1.0) >= 0.020:
                    sniper_pairs.append((str(raw_mid), bq.sport))
                    seen_sniper_ids.add(str(raw_mid))
                    break

        sniper_refreshed = 0
        if sniper_pairs and pinnacle_meta.get("api_key") and pinnacle_meta.get("matchups_cache"):
            try:
                fresh_map = self.sniper_fn(
                    sniper_pairs[:40],
                    pinnacle_meta["matchups_cache"],
                    str(pinnacle_meta["api_key"]),
                    HORIZON_HOURS,
                )
                for mid, fresh_qs in fresh_map.items():
                    if not fresh_qs:
                        continue
                    sniper_refreshed += 1
                    sharp_quotes.extend(fresh_qs)
                    for mkey, src_map in matched_sharps.items():
                        if "pinnacle" in src_map and src_map["pinnacle"][0].get("raw_matchup_id") == mid:
                            ev = src_map["pinnacle"][0]
                            for fq in fresh_qs:
                                ev["quotes"][(fq.market, fq.period, _norm_line(fq.line), fq.outcome)] = fq
            except Exception as exc:
                log.warning("Stage 2 Sniper échec : %s", exc)

        # Calcul des consensus & sélection des candidats pour Anti-Steam
        prelim_candidates: list[tuple[str, BookQuote, dict[str, Any], float]] = []
        skeys_needed: set[str] = set()
        sharp_probs_by_match: dict[str, dict[tuple[str, str, float | None, str], float]] = {}

        for mkey, src_map in matched_sharps.items():
            # Map de probabilités pour find_anj_middles
            sp_map: dict[tuple[str, str, float | None, str], float] = {}
            for src, (ev, inv) in src_map.items():
                if src not in ("pinnacle", "matchbook", "smarkets"):
                    continue
                for (mk, per, ln, oc), sq in ev["quotes"].items():
                    if sq.corroboration_only:
                        continue
                    target_oc = _INVERT_OUTCOME.get(oc, oc) if inv else oc
                    target_mk = _INVERT_MARKET.get(mk, mk) if inv else mk
                    target_ln = _norm_line(-float(ln)) if (inv and ln is not None and mk in _HANDICAP_MARKETS) else ln
                    key_m = (target_mk, per, target_ln, target_oc)
                    if src == "pinnacle" or key_m not in sp_map:
                        sp_map[key_m] = float(sq.fair_prob)
            if sp_map:
                sharp_probs_by_match[mkey] = sp_map

            for bq in books_by_match[mkey]:
                sq_cands: list[SharpQuote] = []
                for ev, inv in src_map.values():
                    sq = _lookup_sharp_quote(ev["quotes"], bq.market, bq.period, bq.line, bq.outcome, inv)
                    if sq is not None:
                        sq_cands.append(sq)
                cons = _consensus_sharp(sq_cands)
                if not cons:
                    continue
                raw_edge = bq.odds * cons["fair_prob"] - 1.0
                if raw_edge < -0.05:
                    continue
                if raw_edge >= MIN_RAW_EDGE_SURVEILLER:
                    skeys_needed.add(f"{mkey}|{bq.market}|{bq.period}|{_norm_line(bq.line)}|{bq.outcome}")
                prelim_candidates.append((mkey, bq, cons, raw_edge))

        since_15m = (ref_now - timedelta(minutes=16)).isoformat()
        quote_series = self.db.get_recent_quote_series(sorted(skeys_needed), since_15m) if skeys_needed else {}

        opps_raw: list[Opportunity] = []
        for mkey, bq, cons, raw_edge in prelim_candidates:
            fair_prob = float(cons["fair_prob"])
            fair_odds = round(1.0 / fair_prob, 4)
            eff = effective_edge(raw_edge)
            mult = sharp_multiplier(cons["non_poly_count"], cons["total_sources"])
            spct = kelly_stake_pct(bq.odds, eff, fraction=kelly_frac, multiplier=mult)
            stake_eur = stake_eur_ceil(spct, eff_br)

            steam_warn = False
            steam_reason: str | None = None
            if raw_edge >= MIN_RAW_EDGE_SURVEILLER:
                skey = f"{mkey}|{bq.market}|{bq.period}|{_norm_line(bq.line)}|{bq.outcome}"
                self_series = quote_series.get((skey, bq.bookmaker), [])
                others_series = {
                    bk: s for (sk, bk), s in quote_series.items() if sk == skey and bk != bq.bookmaker
                }
                steam_warn, steam_reason = check_anti_steam(bq.odds, self_series, others_series, ref_now)

            hours_to_ko = (bq.kickoff - ref_now).total_seconds() / 3600.0
            verdict, conf, reasons = classify_verdict_and_confidence(
                bookmaker=bq.bookmaker,
                book_odds=bq.odds,
                raw_edge=raw_edge,
                eff_edge=eff,
                stake_pct=spct,
                freshness=cons["freshness_tier"],
                sharp_age_s=cons["sharp_age_s"],
                non_poly_count=cons["non_poly_count"],
                total_sources=cons["total_sources"],
                steam_warning=steam_warn,
                hours_to_kickoff=hours_to_ko,
                max_horizon_h=HORIZON_HOURS,
            )
            if verdict == "PIEGE" and not steam_warn and raw_edge < MIN_RAW_EDGE_SURVEILLER:
                continue

            opp_id = hashlib.sha1(
                f"{mkey}|{bq.bookmaker}|{bq.market}|{bq.period}|{_norm_line(bq.line)}|{bq.outcome}".encode("utf-8")
            ).hexdigest()[:14]

            opps_raw.append(
                Opportunity(
                    id=opp_id,
                    match_key=mkey,
                    sport=bq.sport,
                    league=bq.league,
                    home=bq.home,
                    away=bq.away,
                    kickoff=bq.kickoff,
                    market=bq.market,
                    period=bq.period,
                    line=bq.line,
                    outcome=bq.outcome,
                    bookmaker=bq.bookmaker,
                    bookmaker_label=bq.bookmaker_label,
                    book_odds=round(bq.odds, 3),
                    fair_prob=round(fair_prob, 5),
                    fair_odds=fair_odds,
                    raw_edge=round(raw_edge, 5),
                    eff_edge=round(eff, 5),
                    min_odds=min_playable_odds(fair_prob),
                    verdict=verdict,
                    confidence=conf,
                    kelly_stake_pct=spct,
                    kelly_stake_eur=stake_eur,
                    sharp_sources=cons["sharp_sources"],
                    sharp_details=cons["sharp_details"],
                    primary_sharp=cons["primary_sharp"],
                    sharp_age_s=cons["sharp_age_s"],
                    freshness_tier=cons["freshness_tier"],
                    steam_warning=steam_warn,
                    steam_reason=steam_reason,
                    reasons=reasons,
                    url=bq.url,
                    secondary_url=bq.secondary_url,
                    ep_included=bq.ep_included,
                    detected_at=ref_now,
                )
            )

        opps = cap_match_stakes(opps_raw, bankroll=eff_br)

        surebets: list[Surebet] = []
        middles: list[MiddleOpp] = []
        ep2_opps: list[EP2Opp] = []
        if mode == "complete":
            surebets = find_anj_surebets(book_quotes)
            middles = find_anj_middles(book_quotes, sharp_probs_by_match, bankroll=eff_br)
            ep2_opps = detect_ep2_opportunities(
                sharp_quotes,
                book_quotes,
                bankroll=eff_br,
                kelly_fraction=kelly_frac,
                sharp_probs_by_match=sharp_probs_by_match,
            )

        # Persistance des opportunités courantes
        with self.db.connect() as conn:
            conn.execute("DELETE FROM current_opportunities")
            for opp in opps[:250]:
                conn.execute(
                    "INSERT INTO current_opportunities(id, payload_json, updated_at) VALUES (?, ?, ?)",
                    (opp.id, json.dumps(opp.model_dump(mode="json")), now_iso),
                )

        # Ledger scientifique & règlement automatique toutes les 15 min
        self.ledger.record_cycle_opportunities(opps, sharp_quotes=sharp_quotes, book_quotes=book_quotes, now=ref_now)
        last_settle_s = self.db.get_meta("last_settle_ts")
        should_settle = last_settle_s is None
        if last_settle_s:
            try:
                last_dt = datetime.fromisoformat(last_settle_s)
                if (ref_now - last_dt).total_seconds() >= 900:
                    should_settle = True
            except ValueError:
                should_settle = True

        if should_settle:
            self.db.set_meta("last_settle_ts", now_iso, now=ref_now)
            try:
                settled = self.ledger.settle_pending_automatic(days_back=4, now=ref_now)
                if settled:
                    log.info("Règlement automatique Sports : %d pari(s) réglé(s)", settled)
            except Exception as exc:
                log.warning("Règlement automatique échec : %s", exc)
            for bk in ANJ_BOOKMAKERS:
                try:
                    stats = self.db.check_anj_limitation(bk, now=ref_now)
                    if stats.get("limited"):
                        self.pushover.send_limitation_alert(bk, stats, now=ref_now)
                except Exception:
                    continue

        push_stats = self.pushover.dispatch_cycle(
            opps,
            middles=middles,
            surebets=surebets,
            ep2_opps=ep2_opps,
            now=ref_now,
        )

        duration_s = round(time.monotonic() - t0, 2)
        fin_now = datetime.now(UTC).isoformat()
        jouer_cnt = sum(1 for o in opps if o.verdict == "JOUER")
        surv_cnt = sum(1 for o in opps if o.verdict == "SURVEILLER")
        piege_cnt = sum(1 for o in opps if o.verdict == "PIEGE")

        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE cycles
                SET finished_at = ?, duration_s = ?, sharp_quotes = ?, book_quotes = ?,
                    matched_matches = ?, opportunities_count = ?, sniper_refreshed = ?, status = 'done'
                WHERE id = ?
                """,
                (
                    fin_now,
                    duration_s,
                    len(sharp_quotes),
                    len(book_quotes),
                    len(matched_sharps),
                    jouer_cnt + surv_cnt,
                    sniper_refreshed,
                    cycle_id,
                ),
            )

        extra_info: dict[str, Any] = {}
        if pinnacle_meta.get("pinnfeed"):
            extra_info["pinnfeed"] = pinnacle_meta["pinnfeed"]

        return ScanSummary(
            cycle_id=cycle_id,
            running=False,
            mode=mode,
            started_at=ref_now,
            finished_at=datetime.now(UTC),
            duration_s=duration_s,
            sharp_quotes=len(sharp_quotes),
            book_quotes=len(book_quotes),
            matched_matches=len(matched_sharps),
            opportunities_jouer=jouer_cnt,
            opportunities_surveiller=surv_cnt,
            opportunities_piege=piege_cnt,
            surebets_count=len(surebets),
            middles_count=len(middles),
            ep2_count=len(ep2_opps),
            sniper_refreshed=sniper_refreshed,
            pushover_sent=push_stats["sent"],
            pushover_queued=push_stats["queued"],
            extra=extra_info,
        )
