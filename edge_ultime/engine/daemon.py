"""Daemon continu Sports + Euria + EP+2 + Arbitrage pour Contabo (systemd `edge-ultime.service`)."""
from __future__ import annotations

import json
import logging
import signal
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from edge_ultime.alertes.pushover import PushoverRouter
from edge_ultime.config import env_str, get_data_dir, get_periode_s, get_publication_s, get_turf_mode
from edge_ultime.db import Database
from edge_ultime.engine.scanner import EdgeScanner
from edge_ultime.models import ScanSummary
from edge_ultime.publisher import export_and_publish

log = logging.getLogger("edge_ultime.daemon")


def _write_heartbeat(data_dir: Path, summary: ScanSummary, env: dict[str, str] | None = None) -> None:
    hb = {
        "service": "edge-ultime-sports",
        "updated_at": datetime.now(UTC).isoformat(),
        "cycle_id": summary.cycle_id,
        "mode": summary.mode,
        "duration_s": summary.duration_s,
        "sharp_quotes": summary.sharp_quotes,
        "book_quotes": summary.book_quotes,
        "matched_matches": summary.matched_matches,
        "opportunities_jouer": summary.opportunities_jouer,
        "opportunities_surveiller": summary.opportunities_surveiller,
        "opportunities_piege": summary.opportunities_piege,
        "middles_count": summary.middles_count,
        "surebets_count": summary.surebets_count,
        "ep2_count": summary.ep2_count,
        "sniper_refreshed": summary.sniper_refreshed,
        "pushover_sent": summary.pushover_sent,
        "pushover_queued": summary.pushover_queued,
        "turf_mode": get_turf_mode(env),
    }
    if summary.extra.get("pinnfeed"):
        hb["pinnfeed"] = summary.extra["pinnfeed"]
    p = data_dir / "heartbeat_sports.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(hb, indent=2), encoding="utf-8")
    tmp.replace(p)


def _ping_healthcheck(env: dict[str, str] | None = None) -> None:
    url = env_str(env, "HC_PING_URL", "EDGE_HC_PING_URL")
    if not url:
        return
    try:
        httpx.get(url, timeout=5.0)
    except Exception:
        pass


def run_sports_daemon(
    data_dir: Path | None = None,
    once: bool = False,
    mode_override: str | None = None,
    env: dict[str, str] | None = None,
) -> ScanSummary | None:
    """Boucle principale 2 cadences (`PERIODE_S` fast / `PUBLICATION_S` complete)."""
    ddir = data_dir or get_data_dir(env)
    ddir.mkdir(parents=True, exist_ok=True)
    db = Database(ddir / "edge_ultime.db")
    pushover = PushoverRouter(db, env=env)
    scanner = EdgeScanner(db, pushover=pushover, env=env)

    periode_s = get_periode_s(env)
    pub_s = get_publication_s(env)
    last_complete_t = 0.0
    last_summary: ScanSummary | None = None

    stop = threading.Event()

    def _on_sig(_signum: int, _frame: object) -> None:
        log.info("Arrêt propre demandé (SIGTERM/SIGINT)")
        stop.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _on_sig)
        signal.signal(signal.SIGINT, _on_sig)

    while not stop.is_set():
        now_m = time.monotonic()
        mode = mode_override or ("complete" if (last_complete_t == 0.0 or (now_m - last_complete_t) >= pub_s) else "fast")
        if mode == "complete":
            last_complete_t = now_m

        try:
            summary = scanner.run_cycle(mode=mode, now=datetime.now(UTC))
            last_summary = summary
            pushover.send_morning_recap(now=datetime.now(UTC))
            _write_heartbeat(ddir, summary, env=env)
            _ping_healthcheck(env)
            if mode == "complete":
                try:
                    pub = export_and_publish(ddir, db, env=env)
                    log.info("Synchro live_bilan.json : published=%s (%s)", pub.get("published"), pub.get("detail", {}).get("reason", "ok"))
                except Exception as exc:
                    log.warning("Synchro live_bilan.json échouée : %s", exc)
            log.info(
                "Cycle #%s [%s] en %.1fs | sharps=%d books=%d matchs=%d JOUER=%d SURV=%d MID=%d EP2=%d push=%d(+%d récap)",
                summary.cycle_id,
                summary.mode,
                summary.duration_s,
                summary.sharp_quotes,
                summary.book_quotes,
                summary.matched_matches,
                summary.opportunities_jouer,
                summary.opportunities_surveiller,
                summary.middles_count,
                summary.ep2_count,
                summary.pushover_sent,
                summary.pushover_queued,
            )
        except Exception as exc:
            log.exception("Erreur cycle Sports [%s] : %s", mode, exc)

        if once:
            break
        elapsed = time.monotonic() - now_m
        wait_s = max(5.0, float(periode_s) - elapsed)
        stop.wait(wait_s)

    return last_summary
