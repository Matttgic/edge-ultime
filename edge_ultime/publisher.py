"""Export JSON unifié et publication automatique vers la branche GitHub `donnees` (sans secret)."""
from __future__ import annotations

import base64
import json
import math
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from edge_ultime.config import (
    ANJ_BOOKMAKERS,
    env_str,
    get_bankroll,
    get_periode_s,
    get_publication_s,
    get_turf_max_bets_day,
    get_turf_mode,
    get_turf_stake_eur,
)
from edge_ultime.db import Database
from edge_ultime.engine.ledger import LedgerService
from edge_ultime.turf.store import Store

_TRIM_OPP_FIELDS = (
    "id",
    "sport",
    "league",
    "home",
    "away",
    "kickoff",
    "bookmaker",
    "bookmaker_label",
    "market",
    "period",
    "line",
    "outcome",
    "book_odds",
    "fair_odds",
    "raw_edge",
    "eff_edge",
    "verdict",
    "confidence",
    "kelly_stake_pct",
    "kelly_stake_eur",
    "sharp_sources",
    "sharp_age_s",
    "freshness_tier",
    "steam_warning",
    "url",
)

_TRIM_BET_FIELDS = (
    "id",
    "bet_key",
    "clv",
    "playable_clv",
    "status",
    "profit_units",
    "book_odds",
    "playable_odds",
    "closing_fair_prob",
    "fair_prob",
    "raw_edge",
    "eff_edge",
    "kelly_stake_pct",
    "sharp_age_s",
    "verdict",
    "bookmaker",
    "bookmaker_label",
    "sport",
    "league",
    "home",
    "away",
    "market",
    "period",
    "outcome",
    "line",
    "created_at",
    "kickoff",
    "settled_at",
    "score_text",
    "result_source",
    "closing_source",
    "closing_frozen",
    "url",
)


def _clean_json_val(v: Any) -> Any:
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass
    if isinstance(v, (bool, str, int)):
        return v
    if isinstance(v, float):
        return round(v, 4) if math.isfinite(v) else None
    if hasattr(v, "item"):
        return _clean_json_val(v.item())
    return str(v)


def _read_heartbeat(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _compute_turf_ledger(
    data_dir: Path,
    turf_mode: str,
    stake_eur: float,
    max_bets_day: int,
) -> dict[str, Any]:
    turf_dir = data_dir / "turf"
    store = Store(turf_dir)
    history_days = len(store.days("partants"))

    df = pd.DataFrame()
    if (turf_dir / "paper").exists():
        try:
            df = store.read_range("paper")
        except Exception:
            df = pd.DataFrame()

    base_win = {"n": 0, "settled": 0, "roi_pct": 0.0, "profit_eur": 0.0}
    if df is None or df.empty:
        return {
            "turf_mode": turf_mode,
            "stake_eur": stake_eur,
            "max_bets_day": max_bets_day,
            "history_days": history_days,
            "total_signals": 0,
            "settled": 0,
            "pending": 0,
            "won": 0,
            "lost": 0,
            "staked_eur": 0.0,
            "profit_eur": 0.0,
            "roi_pct": 0.0,
            "t1": dict(base_win),
            "t2": dict(base_win),
            "gate1": {
                "target_settled": 100,
                "target_roi_pct": 5.0,
                "current_settled": 0,
                "current_roi_t1_pct": 0.0,
                "passed": False,
            },
            "by_strategy": [],
            "curve": [],
            "recent_bets": [],
        }

    records = df.to_dict(orient="records")
    total_signals = len(records)
    settled_cnt = 0
    pending_cnt = 0
    won_cnt = 0
    lost_cnt = 0
    staked_total = 0.0
    profit_total = 0.0

    win_stats: dict[str, dict[str, float | int]] = {
        "T-1": {"n": 0, "settled": 0, "staked": 0.0, "profit": 0.0},
        "T-2": {"n": 0, "settled": 0, "staked": 0.0, "profit": 0.0},
    }
    strat_stats: dict[str, dict[str, float | int]] = {}
    settled_rows: list[dict[str, Any]] = []
    normalized_rows: list[dict[str, Any]] = []

    for r in records:
        fenetre = str(_clean_json_val(r.get("fenetre")) or _clean_json_val(r.get("releve")) or "T-4")
        strat = str(_clean_json_val(r.get("strategie")) or "inconnue")

        raw_stake = _clean_json_val(r.get("mise_eur"))
        if raw_stake is None:
            raw_stake = _clean_json_val(r.get("mise_ref"))
        row_stake = float(raw_stake) if isinstance(raw_stake, (int, float)) and raw_stake > 0 else float(stake_eur)

        regle_raw = _clean_json_val(r.get("regle"))
        is_settled = bool(regle_raw is True or regle_raw == 1 or str(regle_raw).lower() == "true")
        gain_raw = _clean_json_val(r.get("gain"))
        is_settled_valid = is_settled and isinstance(gain_raw, (int, float))

        row_profit = round(float(gain_raw) * row_stake, 2) if is_settled_valid else None

        strat_entry = strat_stats.setdefault(strat, {"n": 0, "settled": 0, "staked": 0.0, "profit": 0.0})
        strat_entry["n"] = int(strat_entry["n"]) + 1

        if fenetre in win_stats:
            win_stats[fenetre]["n"] = int(win_stats[fenetre]["n"]) + 1

        if is_settled_valid and row_profit is not None:
            settled_cnt += 1
            staked_total += row_stake
            profit_total += row_profit
            if row_profit > 0:
                won_cnt += 1
            elif row_profit < 0:
                lost_cnt += 1

            strat_entry["settled"] = int(strat_entry["settled"]) + 1
            strat_entry["staked"] = float(strat_entry["staked"]) + row_stake
            strat_entry["profit"] = float(strat_entry["profit"]) + row_profit

            if fenetre in win_stats:
                win_stats[fenetre]["settled"] = int(win_stats[fenetre]["settled"]) + 1
                win_stats[fenetre]["staked"] = float(win_stats[fenetre]["staked"]) + row_stake
                win_stats[fenetre]["profit"] = float(win_stats[fenetre]["profit"]) + row_profit

            settled_rows.append(
                {
                    "date": str(_clean_json_val(r.get("date")) or ""),
                    "ts": float(_clean_json_val(r.get("ts")) or 0),
                    "profit_eur": row_profit,
                }
            )
        else:
            pending_cnt += 1

        normalized_rows.append(
            {
                "date": _clean_json_val(r.get("date")),
                "course_id": _clean_json_val(r.get("course_id")),
                "fenetre": fenetre,
                "strategie": strat,
                "pari": _clean_json_val(r.get("pari")),
                "num": _clean_json_val(r.get("num")),
                "nom": _clean_json_val(r.get("nom")),
                "cote_vue": _clean_json_val(r.get("cote_vue")),
                "ev": _clean_json_val(r.get("ev")),
                "mise_eur": round(row_stake, 2),
                "regle": is_settled_valid,
                "gain": round(float(gain_raw), 4) if is_settled_valid else None,
                "profit_eur": row_profit,
                "mode": _clean_json_val(r.get("mode")) or turf_mode,
                "recorded_at": _clean_json_val(r.get("recorded_at")),
            }
        )

    def _fmt_win(w: dict[str, float | int]) -> dict[str, Any]:
        st = float(w["staked"])
        pr = float(w["profit"])
        return {
            "n": int(w["n"]),
            "settled": int(w["settled"]),
            "roi_pct": round((pr / st) * 100.0, 2) if st > 0 else 0.0,
            "profit_eur": round(pr, 2),
        }

    t1_out = _fmt_win(win_stats["T-1"])
    t2_out = _fmt_win(win_stats["T-2"])

    by_strategy = sorted(
        [
            {
                "strategie": k,
                "n": int(v["n"]),
                "settled": int(v["settled"]),
                "roi_pct": round((float(v["profit"]) / float(v["staked"])) * 100.0, 2)
                if float(v["staked"]) > 0
                else 0.0,
                "profit_eur": round(float(v["profit"]), 2),
            }
            for k, v in strat_stats.items()
        ],
        key=lambda x: (-x["settled"], -x["n"], x["strategie"]),
    )

    settled_rows.sort(key=lambda x: (x["date"], x["ts"]))
    curve: list[dict[str, Any]] = []
    cum = 0.0
    for idx, sr in enumerate(settled_rows, 1):
        cum += float(sr["profit_eur"])
        curve.append({"idx": idx, "date": sr["date"], "profit_eur": round(cum, 2)})
    if len(curve) > 120:
        curve = curve[-120:]

    return {
        "turf_mode": turf_mode,
        "stake_eur": stake_eur,
        "max_bets_day": max_bets_day,
        "history_days": history_days,
        "total_signals": total_signals,
        "settled": settled_cnt,
        "pending": pending_cnt,
        "won": won_cnt,
        "lost": lost_cnt,
        "staked_eur": round(staked_total, 2),
        "profit_eur": round(profit_total, 2),
        "roi_pct": round((profit_total / staked_total) * 100.0, 2) if staked_total > 0 else 0.0,
        "t1": t1_out,
        "t2": t2_out,
        "gate1": {
            "target_settled": 100,
            "target_roi_pct": 5.0,
            "current_settled": t1_out["settled"],
            "current_roi_t1_pct": t1_out["roi_pct"],
            "passed": bool(t1_out["settled"] >= 100 and t1_out["roi_pct"] >= 5.0),
        },
        "by_strategy": by_strategy,
        "curve": curve,
        "recent_bets": list(reversed(normalized_rows[-50:])),
    }


def build_live_payload(
    data_dir: Path,
    db: Database,
    env: dict[str, str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Assemble un instantané complet Contabo + Ledger Sports/Turf/Réel (zéro secret)."""
    ref_now = now or datetime.now(UTC)
    sports_hb = _read_heartbeat(data_dir / "heartbeat_sports.json")
    turf_hb = _read_heartbeat(data_dir / "heartbeat_turf.json")
    turf_mode = get_turf_mode(env)
    stake_eur = get_turf_stake_eur(env)
    max_bets_day = get_turf_max_bets_day(env)

    with db.connect() as conn:
        cycles_done = int(conn.execute("SELECT COUNT(*) FROM cycles WHERE status='done'").fetchone()[0])
        last_cycle_rows = conn.execute(
            """
            SELECT id, mode, finished_at, duration_s, sharp_quotes, book_quotes,
                   matched_matches, opportunities_count, sniper_refreshed
            FROM cycles
            WHERE status='done'
            ORDER BY id DESC
            LIMIT 10
            """
        ).fetchall()
        last_cycles = [dict(r) for r in last_cycle_rows]

        opp_rows = conn.execute("SELECT payload_json FROM current_opportunities").fetchall()
        sent_72h = int(conn.execute("SELECT COUNT(*) FROM alert_log").fetchone()[0])
        pending_recap = int(conn.execute("SELECT COUNT(*) FROM pending_recap").fetchone()[0])
        recent_alerts = [
            dict(r)
            for r in conn.execute("SELECT dedup_key, sent_at FROM alert_log ORDER BY sent_at DESC LIMIT 20").fetchall()
        ]

    raw_opps: list[dict[str, Any]] = []
    for row in opp_rows:
        try:
            obj = json.loads(row["payload_json"])
            if isinstance(obj, dict):
                raw_opps.append(obj)
        except Exception:
            continue
    raw_opps.sort(key=lambda o: (o.get("verdict") != "JOUER", -float(o.get("raw_edge") or 0.0)))
    current_opportunities = [{k: o.get(k) for k in _TRIM_OPP_FIELDS} for o in raw_opps[:60]]

    sources = [
        {
            "source_name": s["source_name"],
            "display_name": s["display_name"],
            "role": s["role"],
            "ok": bool(s["ok"]),
            "quotes_count": int(s.get("quotes_count") or 0),
            "matches_count": int(s.get("matches_count") or 0),
            "latency_ms": int(s.get("latency_ms") or 0),
            "age_median_s": s.get("age_median_s"),
            "last_ok_at": s.get("last_ok_at"),
            "last_error": s.get("last_error"),
            "updated_at": s.get("updated_at"),
        }
        for s in db.list_source_health()
    ]

    ledger = LedgerService(db)
    all_summary = ledger.get_paper_ledger_summary()
    jouer_summary = ledger.get_paper_ledger_summary(verdict_filter="JOUER")
    trimmed_bets = [{k: b.get(k) for k in _TRIM_BET_FIELDS} for b in all_summary["bets"][:100]]
    all_summary["bets"] = trimmed_bets

    user_bets = ledger.list_user_bets()
    anj_limitations = [db.check_anj_limitation(bk, now=ref_now) for bk in ANJ_BOOKMAKERS]
    turf_ledger = _compute_turf_ledger(data_dir, turf_mode, stake_eur, max_bets_day)

    is_live = bool(cycles_done > 0 or sports_hb is not None or turf_hb is not None)
    return {
        "schema_version": 1,
        "status": "live" if is_live else "awaiting_sync",
        "updated_at": ref_now.isoformat(),
        "server": {
            "bankroll_eur": get_bankroll(env),
            "periode_s": get_periode_s(env),
            "publication_s": get_publication_s(env),
            "turf_mode": turf_mode,
            "cycles_done": cycles_done,
            "last_cycles": last_cycles,
            "sports_heartbeat": sports_hb,
            "turf_heartbeat": turf_hb,
        },
        "sources": sources,
        "current_opportunities": current_opportunities,
        "sports_ledger": {
            "all": all_summary,
            "jouer_kpis": jouer_summary["kpis"],
        },
        "user_bets": user_bets,
        "anj_limitations": anj_limitations,
        "turf_ledger": turf_ledger,
        "alerts": {
            "sent_72h": sent_72h,
            "pending_recap": pending_recap,
            "recent": recent_alerts,
        },
    }


def write_live_snapshot(data_dir: Path, payload: dict[str, Any]) -> Path:
    """Écrit `live_bilan.json` de façon atomique dans `data_dir`."""
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "live_bilan.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(target)
    return target


def publish_to_github(
    payload: dict[str, Any],
    env: dict[str, str] | None = None,
    http_request: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Publie `live_bilan.json` sur la branche GitHub `donnees` via l'API Contents (GET SHA + PUT)."""
    token = env_str(env, "EDGE_GITHUB_TOKEN", "GITHUB_TOKEN")
    if not token:
        return {"published": False, "skipped": True, "reason": "EDGE_GITHUB_TOKEN absent"}

    repo = env_str(env, "EDGE_GITHUB_REPO", default="Matttgic/edge-ultime")
    branch = env_str(env, "EDGE_GITHUB_BRANCH", default="donnees")
    path = env_str(env, "EDGE_GITHUB_PATH", default="live_bilan.json").lstrip("/")

    api_url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "edge-ultime-publisher/1.0",
    }

    def _call(method: str, url: str, **kwargs: Any) -> Any:
        if http_request is not None:
            return http_request(method, url, headers=headers, **kwargs)
        with httpx.Client(timeout=12.0) as client:
            return client.request(method, url, headers=headers, **kwargs)

    sha: str | None = None
    try:
        r_get = _call("GET", api_url, params={"ref": branch})
        if r_get.status_code == 200:
            doc = r_get.json()
            if isinstance(doc, dict) and doc.get("sha"):
                sha = str(doc["sha"])
        elif r_get.status_code not in (404,):
            return {"published": False, "skipped": False, "reason": f"GET HTTP {r_get.status_code}"}
    except Exception as exc:
        return {"published": False, "skipped": False, "reason": f"GET {type(exc).__name__}"}

    content_bytes = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    body: dict[str, Any] = {
        "message": "chore(live): synchro bilan Contabo",
        "content": base64.b64encode(content_bytes).decode("ascii"),
        "branch": branch,
    }
    if sha:
        body["sha"] = sha

    try:
        r_put = _call("PUT", api_url, json=body)
        if 200 <= r_put.status_code < 300:
            return {"published": True, "skipped": False, "branch": branch, "repo": repo, "path": path}
        return {"published": False, "skipped": False, "reason": f"PUT HTTP {r_put.status_code}"}
    except Exception as exc:
        return {"published": False, "skipped": False, "reason": f"PUT {type(exc).__name__}"}


def export_and_publish(
    data_dir: Path,
    db: Database,
    env: dict[str, str] | None = None,
    http_request: Callable[..., Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Construit le snapshot live, l'écrit localement et tente la publication GitHub."""
    payload = build_live_payload(data_dir, db, env=env, now=now)
    local_path = write_live_snapshot(data_dir, payload)
    gh_res = publish_to_github(payload, env=env, http_request=http_request)
    return {
        "local_path": str(local_path),
        "status": payload["status"],
        "published": bool(gh_res.get("published")),
        "detail": gh_res,
    }
