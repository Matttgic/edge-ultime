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
    nojekyll = SITE_DIR / ".nojekyll"

    shutil.copy2(src_json, dst_json)
    shutil.copy2(src_prompt, dst_prompt)
    nojekyll.write_text("", encoding="utf-8")

    return {
        "json": dst_json,
        "prompt": dst_prompt,
        "nojekyll": nojekyll,
    }


def main() -> None:
    out = build_site()
    print(f"Site assets prêts dans {SITE_DIR}:")
    for k, p in out.items():
        print(f"  - {k}: {p.relative_to(ROOT)} ({p.stat().st_size} octets)")


if __name__ == "__main__":
    main()
