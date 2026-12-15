"""Ledger scientifique : paper trading, CLV jouable à +3 min, clôture figée et règlement auto."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from edge_ultime.config import PLAYABLE_CHECK_MIN_S
from edge_ultime.db import Database
from edge_ultime.math.clv import compute_clv, is_closing_frozen, parse_utc
from edge_ultime.math.matching import canonical_match_key
from edge_ultime.models import BookQuote, Opportunity, SharpQuote, UserBetCreate, UserBetUpdate
from edge_ultime.sources.results import fetch_recent_results, settle_bet_against_results


class LedgerService:
    """Enregistre, suit la CLV jouable/clôture et règle les paris détectés et réels."""

    def __init__(self, db: Database):
        self.db = db

    def record_cycle_opportunities(
        self,
        opps: list[Opportunity],
        sharp_quotes: list[SharpQuote] | None = None,
        book_quotes: list[BookQuote] | None = None,
        now: datetime | None = None,
    ) -> dict[str, int]:
        ref_now = now or datetime.now(UTC)
        now_iso = ref_now.isoformat()

        # Index rapide des cotes ANJ et sharps du cycle courant pour mettre à jour playable_odds et clôture
        book_idx: dict[tuple[str, str, str, str, float | None, str], float] = {}
        for bq in book_quotes or []:
            mkey = canonical_match_key(bq.sport, bq.home, bq.away, bq.kickoff, bq.league)
            k = (mkey, bq.bookmaker, bq.market, bq.period, bq.line, bq.outcome)
            if k not in book_idx or bq.odds > book_idx[k]:
                book_idx[k] = float(bq.odds)

        sharp_idx: dict[tuple[str, str, str, float | None, str], SharpQuote] = {}
        prio = {"matchbook": 0, "smarkets": 1, "pinnacle": 2, "polymarket": 3}
        for sq in sharp_quotes or []:
            if sq.corroboration_only:
                continue
            mkey = canonical_match_key(sq.sport, sq.home, sq.away, sq.kickoff, sq.league)
            k = (mkey, sq.market, sq.period, sq.line, sq.outcome)
            prev = sharp_idx.get(k)
            if prev is None:
                sharp_idx[k] = sq
            else:
                cur_rank = (0 if sq.freshness == "LIVE_EXCHANGE" else (1 if sq.is_sniper else 2), prio.get(sq.source, 9), sq.age_s or 9999)
                prev_rank = (0 if prev.freshness == "LIVE_EXCHANGE" else (1 if prev.is_sniper else 2), prio.get(prev.source, 9), prev.age_s or 9999)
                if cur_rank < prev_rank:
                    sharp_idx[k] = sq

        inserted = 0
        updated_closing = 0
        updated_playable = 0

        with self.db.connect() as conn:
            for opp in opps:
                if opp.verdict not in ("JOUER", "SURVEILLER"):
                    continue
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO paper_bets (
                        bet_key, match_key, created_at, kickoff, sport, league, home, away,
                        bookmaker, bookmaker_label, market, period, line, outcome,
                        book_odds, fair_prob, raw_edge, eff_edge, verdict,
                        sharp_sources, primary_sharp, sharp_age_s, freshness_tier,
                        steam_warning, kelly_stake_pct, min_odds, url, secondary_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        opp.id,
                        opp.match_key,
                        opp.detected_at.isoformat(),
                        opp.kickoff.isoformat(),
                        opp.sport,
                        opp.league,
                        opp.home,
                        opp.away,
                        opp.bookmaker,
                        opp.bookmaker_label,
                        opp.market,
                        opp.period,
                        opp.line,
                        opp.outcome,
                        opp.book_odds,
                        opp.fair_prob,
                        opp.raw_edge,
                        opp.eff_edge,
                        opp.verdict,
                        json.dumps(opp.sharp_sources),
                        opp.primary_sharp,
                        opp.sharp_age_s,
                        opp.freshness_tier,
                        1 if opp.steam_warning else 0,
                        opp.kelly_stake_pct,
                        opp.min_odds,
                        opp.url,
                        opp.secondary_url,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1

            pending = conn.execute("SELECT * FROM paper_bets WHERE status = 'pending'").fetchall()
            for r in pending:
                ko = parse_utc(r["kickoff"])
                if ko and ko <= ref_now:
                    continue
                created_dt = parse_utc(r["created_at"])

                if r["playable_odds"] is None and created_dt:
                    elapsed_s = (ref_now - created_dt).total_seconds()
                    if elapsed_s >= PLAYABLE_CHECK_MIN_S:
                        bk_key = (
                            r["match_key"],
                            r["bookmaker"],
                            r["market"],
                            r["period"],
                            r["line"],
                            r["outcome"],
                        )
                        cur_odds = book_idx.get(bk_key)
                        if cur_odds is not None:
                            conn.execute(
                                "UPDATE paper_bets SET playable_odds = ?, playable_checked_at = ? WHERE id = ?",
                                (cur_odds, now_iso, r["id"]),
                            )
                            updated_playable += 1

                sq = sharp_idx.get((r["match_key"], r["market"], r["period"], r["line"], r["outcome"]))
                if sq is not None and created_dt is not None:
                    frozen = is_closing_frozen(
                        created_dt,
                        sq.collected_at,
                        float(r["fair_prob"]),
                        float(sq.fair_prob),
                        sq.source,
                    )
                    conn.execute(
                        """
                        UPDATE paper_bets
                        SET closing_fair_prob = ?, closing_ts = ?, closing_source = ?, closing_frozen = ?
                        WHERE id = ?
                        """,
                        (sq.fair_prob, sq.collected_at.isoformat(), sq.source, 1 if frozen else 0, r["id"]),
                    )
                    updated_closing += 1

        return {"inserted": inserted, "closing_updated": updated_closing, "playable_updated": updated_playable}

    def settle_pending_automatic(self, days_back: int = 4, now: datetime | None = None) -> int:
        ref_now = now or datetime.now(UTC)
        cutoff_dt = ref_now - timedelta(minutes=95)
        with self.db.connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM paper_bets WHERE status = 'pending' ORDER BY kickoff ASC"
                ).fetchall()
            ]
        pending: list[dict[str, Any]] = []
        for bet in rows:
            ko = parse_utc(bet.get("kickoff"))
            if ko and ko <= cutoff_dt:
                pending.append(bet)
        if not pending:
            return 0

        results = fetch_recent_results(days_back=days_back, pending_bets=pending, now=ref_now)
        if not results:
            return 0

        settled = 0
        now_iso = ref_now.isoformat()
        with self.db.connect() as conn:
            for bet in pending:
                verdict_res = settle_bet_against_results(bet, results, now=ref_now)
                if not verdict_res:
                    continue
                status, score_txt, src = verdict_res
                stake = float(bet["kelly_stake_pct"]) * 100.0
                odds = float(bet["book_odds"])
                if status == "won":
                    profit_u = round(stake * (odds - 1.0), 4)
                elif status == "lost":
                    profit_u = round(-stake, 4)
                else:
                    profit_u = 0.0
                conn.execute(
                    """
                    UPDATE paper_bets
                    SET status = ?, score_text = ?, result_source = ?, profit_units = ?, settled_at = ?
                    WHERE id = ?
                    """,
                    (status, score_txt, src, profit_u, now_iso, bet["id"]),
                )
                settled += 1
        return settled

    def settle_paper_manual(self, bet_id: int, status: str, score_text: str = "", source: str = "manual") -> dict[str, Any] | None:
        now_iso = datetime.now(UTC).isoformat()
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM paper_bets WHERE id = ?", (bet_id,)).fetchone()
            if not row:
                return None
            stake = float(row["kelly_stake_pct"]) * 100.0
            odds = float(row["book_odds"])
            profit_u = round(stake * (odds - 1.0), 4) if status == "won" else (round(-stake, 4) if status == "lost" else 0.0)
            conn.execute(
                """
                UPDATE paper_bets
                SET status = ?, score_text = ?, result_source = ?, profit_units = ?, settled_at = ?
                WHERE id = ?
                """,
                (status, score_text, source, profit_u, now_iso, bet_id),
            )
            updated = conn.execute("SELECT * FROM paper_bets WHERE id = ?", (bet_id,)).fetchone()
            return dict(updated) if updated else None

    def get_paper_ledger_summary(self, verdict_filter: str | None = None) -> dict[str, Any]:
        with self.db.connect() as conn:
            q = "SELECT * FROM paper_bets"
            params: tuple = ()
            if verdict_filter in ("JOUER", "SURVEILLER"):
                q += " WHERE verdict = ?"
                params = (verdict_filter,)
            q += " ORDER BY created_at DESC LIMIT 500"
            rows = [dict(r) for r in conn.execute(q, params).fetchall()]

        enriched = []
        clvs_valid: list[float] = []
        playable_clvs: list[float] = []
        total_staked_u = 0.0
        total_profit_u = 0.0
        expected_profit_u = 0.0
        won_cnt = lost_cnt = pending_cnt = void_cnt = 0

        by_freshness: dict[str, list[float]] = {}
        by_bookmaker: dict[str, dict[str, Any]] = {}
        by_sport: dict[str, dict[str, Any]] = {}
        curve_points: list[dict[str, Any]] = []
        cum_profit = 0.0
        cum_ev = 0.0

        for r in reversed(rows):
            clv = None if r["closing_frozen"] else compute_clv(float(r["book_odds"]), r["closing_fair_prob"])
            pclv = None
            if r["playable_odds"] and r["closing_fair_prob"] and not r["closing_frozen"]:
                pclv = compute_clv(float(r["playable_odds"]), r["closing_fair_prob"])

            r["clv"] = clv
            r["playable_clv"] = pclv
            if clv is not None:
                clvs_valid.append(clv)
                age = r["sharp_age_s"]
                bucket = (
                    "Bourse Live (0s)"
                    if r["freshness_tier"] == "LIVE_EXCHANGE"
                    else ("< 60s" if age is not None and age < 60 else ("60-180s" if age is not None and age <= 180 else "> 180s"))
                )
                by_freshness.setdefault(bucket, []).append(clv)
            if pclv is not None:
                playable_clvs.append(pclv)

            st_u = float(r["kelly_stake_pct"]) * 100.0
            ev_u = st_u * float(r["eff_edge"])
            bk = r["bookmaker_label"]
            sp = r["sport"]
            by_bookmaker.setdefault(bk, {"bookmaker": bk, "count": 0, "settled": 0, "profit_u": 0.0, "staked_u": 0.0, "clvs": []})
            by_bookmaker[bk]["count"] += 1
            if clv is not None:
                by_bookmaker[bk]["clvs"].append(clv)

            by_sport.setdefault(sp, {"sport": sp, "count": 0, "settled": 0, "profit_u": 0.0, "staked_u": 0.0, "clvs": []})
            by_sport[sp]["count"] += 1
            if clv is not None:
                by_sport[sp]["clvs"].append(clv)

            if r["status"] == "pending":
                pending_cnt += 1
            elif r["status"] == "void":
                void_cnt += 1
            else:
                prof = float(r["profit_units"] or 0.0)
                if r["status"] == "won":
                    won_cnt += 1
                else:
                    lost_cnt += 1
                total_staked_u += st_u
                total_profit_u += prof
                expected_profit_u += ev_u
                cum_profit += prof
                cum_ev += ev_u
                by_bookmaker[bk]["settled"] += 1
                by_bookmaker[bk]["profit_u"] += prof
                by_bookmaker[bk]["staked_u"] += st_u
                by_sport[sp]["settled"] += 1
                by_sport[sp]["profit_u"] += prof
                by_sport[sp]["staked_u"] += st_u
                curve_points.append(
                    {
                        "idx": len(curve_points) + 1,
                        "date": str(r["settled_at"] or r["created_at"])[:10],
                        "profit_u": round(cum_profit, 2),
                        "expected_u": round(cum_ev, 2),
                    }
                )
            enriched.append(r)

        enriched.reverse()
        roi_pct = round((total_profit_u / total_staked_u) * 100.0, 2) if total_staked_u > 0 else 0.0
        avg_clv = round((sum(clvs_valid) / len(clvs_valid)) * 100.0, 2) if clvs_valid else None
        avg_pclv = round((sum(playable_clvs) / len(playable_clvs)) * 100.0, 2) if playable_clvs else None
        clv_beat_rate = round((sum(1 for x in clvs_valid if x > 0) / len(clvs_valid)) * 100.0, 1) if clvs_valid else None

        freshness_stats = [
            {
                "tier": k,
                "count": len(vals),
                "avg_clv_pct": round((sum(vals) / len(vals)) * 100.0, 2),
            }
            for k, vals in by_freshness.items()
        ]
        book_stats = [
            {
                "bookmaker": v["bookmaker"],
                "count": v["count"],
                "settled": v["settled"],
                "roi_pct": round((v["profit_u"] / v["staked_u"]) * 100.0, 2) if v["staked_u"] > 0 else 0.0,
                "profit_u": round(v["profit_u"], 2),
                "avg_clv_pct": round((sum(v["clvs"]) / len(v["clvs"])) * 100.0, 2) if v["clvs"] else None,
            }
            for v in by_bookmaker.values()
        ]
        sport_stats = [
            {
                "sport": v["sport"],
                "count": v["count"],
                "settled": v["settled"],
                "roi_pct": round((v["profit_u"] / v["staked_u"]) * 100.0, 2) if v["staked_u"] > 0 else 0.0,
                "profit_u": round(v["profit_u"], 2),
                "avg_clv_pct": round((sum(v["clvs"]) / len(v["clvs"])) * 100.0, 2) if v["clvs"] else None,
            }
            for v in by_sport.values()
        ]

        return {
            "bets": enriched,
            "kpis": {
                "total": len(rows),
                "won": won_cnt,
                "lost": lost_cnt,
                "void": void_cnt,
                "pending": pending_cnt,
                "staked_u": round(total_staked_u, 2),
                "profit_u": round(total_profit_u, 2),
                "expected_u": round(expected_profit_u, 2),
                "roi_pct": roi_pct,
                "avg_clv_pct": avg_clv,
                "avg_playable_clv_pct": avg_pclv,
                "clv_samples": len(clvs_valid),
                "clv_beat_rate_pct": clv_beat_rate,
            },
            "by_freshness": freshness_stats,
            "by_bookmaker": book_stats,
            "by_sport": sport_stats,
            "curve": curve_points,
        }

    def list_user_bets(self) -> dict[str, Any]:
        with self.db.connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM user_bets ORDER BY created_at DESC").fetchall()]
        staked = sum(float(r["stake_eur"]) for r in rows if r["status"] in ("won", "lost"))
        profit = sum(float(r["profit_eur"] or 0.0) for r in rows if r["status"] in ("won", "lost"))
        roi = round((profit / staked) * 100.0, 2) if staked > 0 else 0.0
        return {
            "bets": rows,
            "kpis": {
                "total": len(rows),
                "pending": sum(1 for r in rows if r["status"] == "pending"),
                "won": sum(1 for r in rows if r["status"] == "won"),
                "lost": sum(1 for r in rows if r["status"] == "lost"),
                "staked_eur": round(staked, 2),
                "profit_eur": round(profit, 2),
                "roi_pct": roi,
            },
        }

    def create_user_bet(self, payload: UserBetCreate) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO user_bets(created_at, sport, match_label, bookmaker, selection, odds, stake_eur, fair_prob, notes, url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_iso,
                    payload.sport,
                    payload.match_label,
                    payload.bookmaker,
                    payload.selection,
                    payload.odds,
                    payload.stake_eur,
                    payload.fair_prob,
                    payload.notes,
                    payload.url,
                ),
            )
            row = conn.execute("SELECT * FROM user_bets WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def update_user_bet(self, bet_id: int, payload: UserBetUpdate) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM user_bets WHERE id = ?", (bet_id,)).fetchone()
            if not row:
                return None
            r = dict(row)
            status = payload.status or r["status"]
            odds = payload.odds if payload.odds is not None else float(r["odds"])
            stake = payload.stake_eur if payload.stake_eur is not None else float(r["stake_eur"])
            notes = payload.notes if payload.notes is not None else r["notes"]
            profit_eur = r["profit_eur"]
            settled_at = r["settled_at"]
            if status in ("won", "lost", "void"):
                profit_eur = round(stake * (odds - 1.0), 2) if status == "won" else (round(-stake, 2) if status == "lost" else 0.0)
                settled_at = settled_at or datetime.now(UTC).isoformat()
            else:
                profit_eur = None
                settled_at = None
            conn.execute(
                """
                UPDATE user_bets
                SET status = ?, odds = ?, stake_eur = ?, notes = ?, profit_eur = ?, settled_at = ?
                WHERE id = ?
                """,
                (status, odds, stake, notes, profit_eur, settled_at, bet_id),
            )
            updated = conn.execute("SELECT * FROM user_bets WHERE id = ?", (bet_id,)).fetchone()
            return dict(updated)

    def delete_user_bet(self, bet_id: int) -> bool:
        with self.db.connect() as conn:
            cur = conn.execute("DELETE FROM user_bets WHERE id = ?", (bet_id,))
            return cur.rowcount > 0
