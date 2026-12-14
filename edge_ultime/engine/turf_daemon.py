"""Daemon dédié PMU Turf T-30 / T-10 / T-4 / T-2 / T-1 avec verrou Porte 1 (`TURF_MODE=paper`)."""
from __future__ import annotations

import json
import logging
import signal
import threading
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from edge_ultime.alertes.pushover import PushoverRouter
from edge_ultime.config import (
    env_int,
    get_data_dir,
    get_turf_max_bets_day,
    get_turf_mode,
    get_turf_stake_eur,
)
from edge_ultime.db import Database
from edge_ultime.turf import collect, live
from edge_ultime.turf import normalize as nz
from edge_ultime.turf.pmu import PmuClient
from edge_ultime.turf.store import Store

log = logging.getLogger("edge_ultime.turf_daemon")

# Stratégies priorisées en cas d'approche du plafond quotidien
_STRAT_PRIO: dict[str, int] = {
    "placemod_P_trot": 0,
    "drz_P_fav": 1,
    "placemod_P_fav": 2,
    "placemod_P_1.05": 3,
    "placemod_P_1.10": 4,
    "sp_P_1.05": 5,
    "sp_G_1.10": 6,
    "modele_G_1.15": 7,
    "modele_G_1.05": 8,
}


def _bootstrap_if_needed(client: PmuClient, store: Store, target_days: int = 14, budget_s: float = 120.0) -> int:
    """Remplit automatiquement l'historique PMU initial si le store a moins de 5 jours."""
    existing = store.days("partants")
    if len(existing) >= 5 or target_days <= 0:
        return 0
    end_d = live.aujourdhui() - timedelta(days=1)
    start_d = end_d - timedelta(days=max(1, target_days - 1))
    try:
        res = collect.backfill(client, store, start_d, end_d, force=False, budget_s=budget_s)
        log.info("Bootstrap Turf terminé : %d journées collectées (%d total)", len(res), len(store.days("partants")))
        return len(res)
    except Exception as exc:
        log.warning("Bootstrap Turf partiel/ignoré : %s", exc)
        return 0


def _active_window(mins_to_start: float) -> str | None:
    """Retourne le palier T-30/T-10/T-4/T-2/T-1 correspondant à la distance au départ."""
    for name, target_m in live.RELEVES.items():
        if (target_m - 0.85) <= mins_to_start <= (target_m + 1.15):
            return name
    return None


def _write_turf_heartbeat(
    data_dir: Path,
    stats: dict[str, Any],
    env: dict[str, str] | None = None,
) -> None:
    p = data_dir / "heartbeat_turf.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "service": "edge-ultime-turf",
        "updated_at": datetime.now(UTC).isoformat(),
        "turf_mode": get_turf_mode(env),
        "stake_eur": get_turf_stake_eur(env),
        "max_bets_day": get_turf_max_bets_day(env),
        **stats,
    }
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(p)


def process_turf_cycle(
    client: PmuClient,
    store: Store,
    db: Database,
    pushover: PushoverRouter,
    ctx: live.Contexte | None = None,
    env: dict[str, str] | None = None,
    now: datetime | None = None,
    today_override: date | None = None,
) -> dict[str, Any]:
    """Exécute un cycle complet de veille PMU (T-30..T-1, paper/live + règlement veille)."""
    ref_now = now or datetime.now(UTC)
    today = today_override or live.aujourdhui()
    today_str = today.isoformat()
    mode = get_turf_mode(env)
    stake_eur = get_turf_stake_eur(env)
    max_bets_day = get_turf_max_bets_day(env)

    # Règlement automatique d'hier une fois par jour
    yesterday = today - timedelta(days=1)
    y_key = f"turf_settled|{yesterday.isoformat()}"
    settled_yesterday = 0
    if db.get_meta(y_key) != "1":
        try:
            collect.collect_day(client, store, yesterday)
            settled_df = live.regler_paper(store, yesterday)
            if settled_df is not None and not settled_df.empty:
                settled_yesterday = int(settled_df["regle"].sum())
            db.set_meta(y_key, "1", now=ref_now)
        except Exception as exc:
            log.debug("Règlement Turf %s reporté : %s", yesterday, exc)

    if ctx is None:
        try:
            ctx = live.contexte(store, mise=stake_eur)
        except Exception:
            ctx = None

    count_key = f"turf_bets_count|{today_str}"
    daily_bets = int(db.get_meta(count_key, "0") or "0")

    prog = client.programme(today) or {}
    courses = [c for c in nz.courses_du_programme(prog, today) if c.get("offre_sg") and c.get("depart_ts")]
    now_ms_val = int(ref_now.timestamp() * 1000)

    snapshots_taken = 0
    signals_recorded = 0
    push_sent = 0
    paper_rows: list[dict[str, Any]] = []

    for c in courses:
        cid = str(c["course_id"])
        mins_left = (float(c["depart_ts"]) - now_ms_val) / 60000.0
        if mins_left <= 0.0 or mins_left > 32.0:
            continue

        fenetre = _active_window(mins_left)
        if not fenetre:
            continue

        snap_key = f"turf_snap|{today_str}|{cid}|{fenetre}"
        if db.get_meta(snap_key) == "1":
            continue

        raw, prep = live.releve_course(client, today, c)
        if raw is not None and not raw.empty:
            raw_copy = raw.copy()
            raw_copy["fenetre"] = fenetre
            raw_copy["releve"] = fenetre
            store.append("cotes", today, raw_copy)
        db.set_meta(snap_key, "1", now=ref_now)
        snapshots_taken += 1

        if fenetre not in live.DECISIONS or ctx is None or prep is None or prep.empty:
            continue

        sig_df = live.signaux_course(prep, ctx, stake_eur)
        if sig_df is None or sig_df.empty:
            continue

        # Tri par priorité de stratégie validée et EV décroissante
        sig_df = sig_df.copy()
        sig_df["_prio"] = sig_df["strategie"].map(lambda s: _STRAT_PRIO.get(str(s), 99))
        sig_df = sig_df.sort_values(["_prio", "ev"], ascending=[True, False])

        for _idx, row in sig_df.iterrows():
            if daily_bets >= max_bets_day:
                break
            strat = str(row["strategie"])
            pari = str(row["pari"])
            num = int(row["num"])
            bet_dedup_key = f"turf_bet|{today_str}|{cid}|{fenetre}|{strat}|{num}|{pari}"
            if db.get_meta(bet_dedup_key) == "1":
                continue

            rec = {
                "ts": now_ms_val,
                "minutes_avant": round(mins_left, 2),
                "date": today_str,
                "course_id": cid,
                "fenetre": fenetre,
                "releve": fenetre,
                "mode": mode,
                "strategie": strat,
                "pari": pari,
                "num": num,
                "nom": str(row.get("nom") or ""),
                "cote_vue": float(row.get("cote_vue") or 0.0),
                "p_mkt": float(row.get("p_mkt") or 0.0),
                "p_mod": float(row.get("p_mod") or 0.0) if pd.notna(row.get("p_mod")) else float("nan"),
                "ev": float(row.get("ev") or 0.0) if pd.notna(row.get("ev")) else float("nan"),
                "mise_ref": stake_eur,
                "mise_eur": stake_eur,
                "version": live.VERSION,
                "regle": False,
                "recorded_at": ref_now.isoformat(),
            }
            paper_rows.append(rec)
            db.set_meta(bet_dedup_key, "1", now=ref_now)
            daily_bets += 1
            signals_recorded += 1

            # En mode live uniquement, alerte Pushover à T-1 (ou T-2 si pas encore notifié)
            if fenetre == live.ALERTE and mode == "live":
                course_meta = {
                    **c,
                    "date_pmu": today.strftime("%d%m%Y"),
                }
                if pushover.send_turf_signal(rec, course_meta, now=ref_now):
                    push_sent += 1

    if paper_rows:
        store.append("paper", today, pd.DataFrame(paper_rows))
        db.set_meta(count_key, str(daily_bets), now=ref_now)

    return {
        "date": today_str,
        "daily_bets": daily_bets,
        "active_courses": len(courses),
        "snapshots_taken": snapshots_taken,
        "signals_recorded": signals_recorded,
        "push_sent": push_sent,
        "settled_yesterday": settled_yesterday,
        "history_days": len(store.days("partants")),
    }


def run_turf_daemon(
    data_dir: Path | None = None,
    once: bool = False,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Boucle continue PMU Turf (pause 20s) avec bootstrap initial 14 jours."""
    ddir = data_dir or get_data_dir(env)
    ddir.mkdir(parents=True, exist_ok=True)
    db = Database(ddir / "edge_ultime.db")
    store = Store(ddir / "turf")
    pushover = PushoverRouter(db, env=env)
    client = PmuClient()

    bootstrap_days = env_int(env, "TURF_BOOTSTRAP_DAYS", default=14)
    _write_turf_heartbeat(ddir, {"status": "bootstrapping", "history_days": len(store.days("partants"))}, env=env)
    _bootstrap_if_needed(client, store, target_days=bootstrap_days, budget_s=120.0)

    stop = threading.Event()

    def _on_sig(_signum: int, _frame: object) -> None:
        log.info("Arrêt Turf daemon demandé (SIGTERM/SIGINT)")
        stop.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _on_sig)
        signal.signal(signal.SIGINT, _on_sig)

    cached_day: date | None = None
    cached_ctx: live.Contexte | None = None
    last_stats: dict[str, Any] = {}

    while not stop.is_set():
        today = live.aujourdhui()
        if cached_ctx is None or cached_day != today:
            try:
                cached_ctx = live.contexte(store, mise=get_turf_stake_eur(env))
                cached_day = today
            except Exception as exc:
                log.warning("Contexte Turf indisponible : %s", exc)
                cached_ctx = None

        try:
            last_stats = process_turf_cycle(
                client=client,
                store=store,
                db=db,
                pushover=pushover,
                ctx=cached_ctx,
                env=env,
                now=datetime.now(UTC),
                today_override=today,
            )
            _write_turf_heartbeat(ddir, last_stats, env=env)
        except Exception as exc:
            log.exception("Erreur cycle Turf : %s", exc)

        if once:
            break
        stop.wait(20.0)

    return last_stats
