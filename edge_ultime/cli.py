"""Interface CLI unifiée Edge Ultime : doctor, test-pushover, scan-once, run-sports, run-turf, status."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from edge_ultime.alertes.pushover import PushoverRouter
from edge_ultime.config import (
    env_str,
    get_bankroll,
    get_data_dir,
    get_periode_s,
    get_publication_s,
    get_pushover_creds,
    get_turf_max_bets_day,
    get_turf_mode,
    get_turf_stake_eur,
)
from edge_ultime.db import Database
from edge_ultime.engine.daemon import run_sports_daemon
from edge_ultime.engine.ledger import LedgerService
from edge_ultime.engine.scanner import EdgeScanner
from edge_ultime.engine.turf_daemon import run_turf_daemon
from edge_ultime.models import UserBetCreate
from edge_ultime.publisher import build_live_payload, export_and_publish


def _mask(val: str) -> str:
    if not val:
        return "ABSENT"
    if len(val) <= 6:
        return "SET(***)"
    return f"SET({val[:3]}...{val[-3:]})"


def cmd_doctor(data_dir: Path) -> int:
    token, user = get_pushover_creds()
    pinnfeed = env_str(None, "PINNFEED_KEY", "PINNFEED_API_KEY")
    unibet_relay = env_str(None, "UNIBET_RELAIS_URL")
    betfair_relay = env_str(None, "BETFAIR_RELAIS_URL")
    hc = env_str(None, "HC_PING_URL", "EDGE_HC_PING_URL")
    gh_pub_token = env_str(None, "EDGE_GITHUB_TOKEN", "GITHUB_TOKEN")
    gh_pub_repo = env_str(None, "EDGE_GITHUB_REPO", default="Matttgic/edge-ultime")

    db = Database(data_dir / "edge_ultime.db")
    diag = {
        "data_dir": str(data_dir),
        "db_ok": (data_dir / "edge_ultime.db").exists(),
        "bankroll_eur": get_bankroll(),
        "periode_s": get_periode_s(),
        "publication_s": get_publication_s(),
        "turf_mode": get_turf_mode(),
        "turf_stake_eur": get_turf_stake_eur(),
        "turf_max_bets_day": get_turf_max_bets_day(),
        "pushover_token": _mask(token),
        "pushover_user": _mask(user),
        "pinnfeed_key": _mask(pinnfeed),
        "unibet_relay_url": "SET" if unibet_relay else "ABSENT",
        "betfair_relay_url": "SET" if betfair_relay else "ABSENT",
        "hc_ping_url": "SET" if hc else "ABSENT",
        "github_publish_token": _mask(gh_pub_token),
        "github_publish_repo": gh_pub_repo,
        "sources_recorded": len(db.list_source_health()),
    }
    print(json.dumps(diag, indent=2, ensure_ascii=False))
    return 0 if (diag["db_ok"] and token and user) else (0 if diag["db_ok"] else 1)


def cmd_test_pushover(data_dir: Path) -> int:
    db = Database(data_dir / "edge_ultime.db")
    router = PushoverRouter(db)
    ok, msg = router.send_test()
    print(json.dumps({"ok": ok, "detail": msg}, ensure_ascii=False))
    return 0 if ok else 1


def cmd_scan_once(data_dir: Path, mode: str) -> int:
    db = Database(data_dir / "edge_ultime.db")
    router = PushoverRouter(db)
    scanner = EdgeScanner(db, pushover=router)
    summary = scanner.run_cycle(mode=mode)
    print(json.dumps(summary.model_dump(mode="json"), indent=2, ensure_ascii=False))
    return 0


def cmd_status(data_dir: Path) -> int:
    db = Database(data_dir / "edge_ultime.db")
    out: dict[str, object] = {"data_dir": str(data_dir), "turf_mode": get_turf_mode()}
    for name, fname in (("sports_heartbeat", "heartbeat_sports.json"), ("turf_heartbeat", "heartbeat_turf.json")):
        p = data_dir / fname
        if p.exists():
            try:
                out[name] = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                out[name] = {"error": "json invalide"}
        else:
            out[name] = None
    with db.connect() as conn:
        cycles = conn.execute("SELECT COUNT(*) FROM cycles WHERE status='done'").fetchone()[0]
        bets = conn.execute("SELECT COUNT(*) FROM paper_bets").fetchone()[0]
    out["cycles_done"] = cycles
    out["paper_bets"] = bets
    out["sources"] = [
        {
            "name": s["source_name"],
            "ok": bool(s["ok"]),
            "quotes": s["quotes_count"],
            "age_s": s["age_median_s"],
            **({"error": s["last_error"]} if s.get("last_error") else {}),
        }
        for s in db.list_source_health()
    ]
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def cmd_publish(data_dir: Path) -> int:
    db = Database(data_dir / "edge_ultime.db")
    res = export_and_publish(data_dir, db)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


def cmd_bilan(data_dir: Path) -> int:
    db = Database(data_dir / "edge_ultime.db")
    payload = build_live_payload(data_dir, db)
    summary = {
        "status": payload["status"],
        "updated_at": payload["updated_at"],
        "server": {
            "bankroll_eur": payload["server"]["bankroll_eur"],
            "cycles_done": payload["server"]["cycles_done"],
            "turf_mode": payload["server"]["turf_mode"],
        },
        "active_opportunities": len(payload["current_opportunities"]),
        "sports_kpis": payload["sports_ledger"]["all"]["kpis"],
        "user_bets_kpis": payload["user_bets"]["kpis"],
        "turf_gate1": payload["turf_ledger"]["gate1"],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_add_bet(data_dir: Path, args: argparse.Namespace) -> int:
    db = Database(data_dir / "edge_ultime.db")
    ledger = LedgerService(db)
    bet = ledger.create_user_bet(
        UserBetCreate(
            sport=args.sport,
            match_label=args.match,
            bookmaker=args.bookmaker,
            selection=args.selection,
            odds=args.odds,
            stake_eur=args.stake,
            notes=args.notes,
            url=args.url,
        )
    )
    pub = export_and_publish(data_dir, db)
    print(json.dumps({"bet": bet, "publish": pub}, indent=2, ensure_ascii=False))
    return 0


def cmd_settle(data_dir: Path, days_back: int = 4, publish: bool = True) -> int:
    db = Database(data_dir / "edge_ultime.db")
    ledger = LedgerService(db)
    settled = ledger.settle_pending_automatic(days_back=days_back)
    summary = ledger.get_paper_ledger_summary()
    pub = export_and_publish(data_dir, db) if publish else {"published": False, "detail": {"skipped": True}}
    print(json.dumps({"settled": settled, "kpis": summary["kpis"], "published": pub}, indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="edge-ultime", description="Bot de production Edge Ultime (Sports + Euria + EP+2 + Turf).")
    ap.add_argument("--data-dir", default=None, help="Dossier SQLite & heartbeats (défaut : $EDGE_DATA_DIR ou ./data)")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="Vérifie configuration, SQLite, clés masquées et verrou Turf")
    sub.add_parser("test-pushover", help="Envoie une notification Pushover de test sur ton téléphone")

    p_scan = sub.add_parser("scan-once", help="Lance un seul cycle Sports complet ou rapide puis quitte")
    p_scan.add_argument("--mode", choices=["fast", "complete"], default="complete")

    p_sp = sub.add_parser("run-sports", help="Lance le daemon continu Sports + Euria + EP+2")
    p_sp.add_argument("--once", action="store_true")

    p_tf = sub.add_parser("run-turf", help="Lance le daemon continu PMU Turf")
    p_tf.add_argument("--once", action="store_true")

    sub.add_parser("status", help="Affiche l'état complet (heartbeats, cycles, sources, paper bets)")
    sub.add_parser("publish", help="Exporte live_bilan.json et pousse sur la branche GitHub donnees")
    sub.add_parser("bilan", help="Affiche le bilan consolidé Sports, Turf Porte 1 et Paris réels")

    p_settle = sub.add_parser("settle", help="Règle automatiquement les paris Sports terminés et synchronise le bilan")
    p_settle.add_argument("--days-back", type=int, default=4)
    p_settle.add_argument("--no-publish", action="store_true")

    p_bet = sub.add_parser("add-bet", help="Ajoute un pari réel dans user_bets et synchronise le site")
    p_bet.add_argument("--sport", required=True)
    p_bet.add_argument("--match", required=True)
    p_bet.add_argument("--bookmaker", required=True)
    p_bet.add_argument("--selection", required=True)
    p_bet.add_argument("--odds", required=True, type=float)
    p_bet.add_argument("--stake", required=True, type=float)
    p_bet.add_argument("--notes", default="")
    p_bet.add_argument("--url", default="")

    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    ddir = Path(args.data_dir) if args.data_dir else get_data_dir()
    os.environ.setdefault("EDGE_DATA_DIR", str(ddir))

    if args.cmd == "doctor":
        return cmd_doctor(ddir)
    if args.cmd == "test-pushover":
        return cmd_test_pushover(ddir)
    if args.cmd == "scan-once":
        return cmd_scan_once(ddir, mode=args.mode)
    if args.cmd == "run-sports":
        run_sports_daemon(data_dir=ddir, once=args.once)
        return 0
    if args.cmd == "run-turf":
        run_turf_daemon(data_dir=ddir, once=args.once)
        return 0
    if args.cmd == "status":
        return cmd_status(ddir)
    if args.cmd == "publish":
        return cmd_publish(ddir)
    if args.cmd == "bilan":
        return cmd_bilan(ddir)
    if args.cmd == "settle":
        return cmd_settle(ddir, days_back=args.days_back, publish=not args.no_publish)
    if args.cmd == "add-bet":
        return cmd_add_bet(ddir, args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
