"""Assemble les données statiques pour le site GitHub Pages (`site/`)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "site"
DATA_DIR = SITE_DIR / "data"


def build_site() -> dict[str, Path]:
    """Copie `results/backtest_1000eur.json` et `PROMPT_ULTIME.md` vers `site/data/` et crée `.nojekyll`."""
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    src_json = ROOT / "results" / "backtest_1000eur.json"
    src_prompt = ROOT / "PROMPT_ULTIME.md"
    if not src_json.exists():
        raise FileNotFoundError(f"Fichier manquant : {src_json}")
    if not src_prompt.exists():
        raise FileNotFoundError(f"Fichier manquant : {src_prompt}")

    # Vérifier la validité JSON avant publication
    json.loads(src_json.read_text(encoding="utf-8"))

    dst_json = DATA_DIR / "backtest_1000eur.json"
    dst_prompt = DATA_DIR / "PROMPT_ULTIME.md"
    dst_live = DATA_DIR / "live_bilan.json"
    nojekyll = SITE_DIR / ".nojekyll"

    shutil.copy2(src_json, dst_json)
    shutil.copy2(src_prompt, dst_prompt)
    if not dst_live.exists():
        default_live = {
            "schema_version": 1,
            "status": "awaiting_sync",
            "updated_at": None,
            "server": {
                "bankroll_eur": 1000.0,
                "periode_s": 60,
                "publication_s": 300,
                "turf_mode": "paper",
                "cycles_done": 0,
                "last_cycles": [],
                "sports_heartbeat": None,
                "turf_heartbeat": None,
            },
            "sources": [],
            "current_opportunities": [],
            "sports_ledger": {
                "all": {
                    "bets": [],
                    "kpis": {
                        "total": 0,
                        "won": 0,
                        "lost": 0,
                        "void": 0,
                        "pending": 0,
                        "staked_u": 0.0,
                        "profit_u": 0.0,
                        "expected_u": 0.0,
                        "roi_pct": 0.0,
                        "avg_clv_pct": None,
                        "avg_playable_clv_pct": None,
                        "clv_samples": 0,
                        "clv_beat_rate_pct": None,
                    },
                    "by_freshness": [],
                    "by_bookmaker": [],
                    "by_sport": [],
                    "curve": [],
                },
                "jouer_kpis": {
                    "total": 0,
                    "won": 0,
                    "lost": 0,
                    "void": 0,
                    "pending": 0,
                    "staked_u": 0.0,
                    "profit_u": 0.0,
                    "expected_u": 0.0,
                    "roi_pct": 0.0,
                    "avg_clv_pct": None,
                    "avg_playable_clv_pct": None,
                    "clv_samples": 0,
                    "clv_beat_rate_pct": None,
                },
            },
            "user_bets": {
                "bets": [],
                "kpis": {
                    "total": 0,
                    "pending": 0,
                    "won": 0,
                    "lost": 0,
                    "staked_eur": 0.0,
                    "profit_eur": 0.0,
                    "roi_pct": 0.0,
                },
            },
            "anj_limitations": [],
            "turf_ledger": {
                "turf_mode": "paper",
                "stake_eur": 2.0,
                "max_bets_day": 22,
                "history_days": 0,
                "total_signals": 0,
                "settled": 0,
                "pending": 0,
                "won": 0,
                "lost": 0,
                "staked_eur": 0.0,
                "profit_eur": 0.0,
                "roi_pct": 0.0,
                "t1": {"n": 0, "settled": 0, "roi_pct": 0.0, "profit_eur": 0.0},
                "t2": {"n": 0, "settled": 0, "roi_pct": 0.0, "profit_eur": 0.0},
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
            },
            "alerts": {"sent_72h": 0, "pending_recap": 0, "recent": []},
        }
        dst_live.write_text(json.dumps(default_live, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    nojekyll.write_text("", encoding="utf-8")

    return {
        "json": dst_json,
        "prompt": dst_prompt,
        "live": dst_live,
        "nojekyll": nojekyll,
    }


def main() -> None:
    out = build_site()
    print(f"Site assets prêts dans {SITE_DIR}:")
    for k, p in out.items():
        print(f"  - {k}: {p.relative_to(ROOT)} ({p.stat().st_size} octets)")


if __name__ == "__main__":
    main()
