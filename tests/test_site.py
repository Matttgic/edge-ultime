"""Tests d'intégrité du site GitHub Pages (`site/`), des infobulles « i » et de la doc Contabo/Pushover."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from scripts.build_site import build_site

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "site"


def _extract_explication_keys() -> set[str]:
    text = (SITE_DIR / "explications.js").read_text(encoding="utf-8")
    # Clés de premier niveau dans EXPLICATIONS = { ... } : indentation exacte de 2 espaces
    return set(re.findall(r"^  ([a-zA-Z0-9_]+):\s*\{", text, flags=re.MULTILINE))


def _extract_html_info_keys() -> set[str]:
    html = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    return set(re.findall(r'data-info="([a-zA-Z0-9_]+)"', html))


def _extract_js_info_keys() -> set[str]:
    js = (SITE_DIR / "app.js").read_text(encoding="utf-8")
    keys: set[str] = set()
    # Littéraux directs data-info="clé"
    keys.update(re.findall(r'data-info="([a-zA-Z0-9_]+)"', js))
    # Champs infoKey: "clé" ou info: "clé" ou key: "piege_XX"
    keys.update(re.findall(r'\b(?:infoKey|info):\s*"([a-zA-Z0-9_]+)"', js))
    keys.update(re.findall(r'\bkey:\s*"(piege_\d{2})"', js))
    return keys


def test_build_site_synchronise_fichiers() -> None:
    out = build_site()
    assert out["json"].exists()
    assert out["prompt"].exists()
    assert out["nojekyll"].exists()

    src_data = json.loads((ROOT / "results" / "backtest_1000eur.json").read_text(encoding="utf-8"))
    dst_data = json.loads(out["json"].read_text(encoding="utf-8"))
    assert dst_data["genere_le"] == src_data["genere_le"]
    assert dst_data["n_simulations"] == 10000

    src_prompt = (ROOT / "PROMPT_ULTIME.md").read_text(encoding="utf-8")
    assert out["prompt"].read_text(encoding="utf-8") == src_prompt


def test_tous_les_boutons_info_ont_une_explication() -> None:
    defined = _extract_explication_keys()
    assert len(defined) >= 55, f"Trop peu de clés dans explications.js : {len(defined)}"

    html_keys = _extract_html_info_keys()
    js_keys = _extract_js_info_keys()
    used = html_keys | js_keys
    assert len(used) >= 50

    missing = used - defined
    assert not missing, f"Clés data-info manquantes dans site/explications.js : {sorted(missing)}"


def test_22_pieges_complets_et_alignes() -> None:
    defined = _extract_explication_keys()
    expected_pieges = {f"piege_{i:02d}" for i in range(1, 23)}
    assert expected_pieges.issubset(defined), f"Pièges manquants dans explications.js : {sorted(expected_pieges - defined)}"

    js_text = (SITE_DIR / "app.js").read_text(encoding="utf-8")
    js_pieges = set(re.findall(r'\bkey:\s*"(piege_\d{2})"', js_text))
    assert js_pieges == expected_pieges


def test_conformite_modern_web_guidance() -> None:
    html = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    css = (SITE_DIR / "style.css").read_text(encoding="utf-8")

    # Color-scheme dynamique + script anti-FOUC + popover natif + scroll-progress
    assert '<meta name="color-scheme" content="light dark"' in html
    assert 'id="info-popover" popover="auto"' in html
    assert 'id="scroll-progress"' in html
    assert 'role="region"' in html
    assert 'class="table-wrapper"' in html

    # Aucun anti-pattern sur triggers de popover
    for btn_tag in re.findall(r'<button[^>]*class="info-btn"[^>]*>', html):
        assert 'role="menu"' not in btn_tag
        assert "aria-haspopup" not in btn_tag

    # CSS : theme dynamic meta :has(), container query table & scroll-timeline
    assert 'meta[name="color-scheme"][content="dark"]' in css
    assert "@container (width < 640px)" in css
    assert "@supports (animation-timeline: scroll())" in css
    assert ":is(:popover-open, .\\:popover-open)" in css


def test_doc_contabo_et_pushover_complete() -> None:
    doc = (ROOT / "docs" / "CONTABO_ET_PUSHOVER.md").read_text(encoding="utf-8")
    prompt = (ROOT / "PROMPT_ULTIME.md").read_text(encoding="utf-8")

    for required in ("edge-ultime.service", "edge-ultime-turf.service", "verif_unibet.py", "priority = 1", "priority = -1"):
        assert required in doc, f"Élément manquant dans CONTABO_ET_PUSHOVER.md : {required}"

    for required in ("edge-ultime.service", "edge-ultime-turf.service", "verif_unibet.py", "priority=1", "priority=-1"):
        assert required in prompt, f"Élément manquant dans PROMPT_ULTIME.md : {required}"


def test_js_modules_syntaxe_valide(tmp_path: Path) -> None:
    for fname in ("app.js", "explications.js"):
        tmp_mjs = tmp_path / fname.replace(".js", ".mjs")
        shutil.copy2(SITE_DIR / fname, tmp_mjs)
        proc = subprocess.run(["node", "--check", str(tmp_mjs)], capture_output=True, text=True)
        assert proc.returncode == 0, f"Erreur syntaxe ESM dans {fname} :\n{proc.stderr}"


def test_multipage_views_et_live_bilan_fallback() -> None:
    out = build_site()
    assert out["live"].exists()
    live_doc = json.loads(out["live"].read_text(encoding="utf-8"))
    assert "schema_version" in live_doc
    assert "sports_ledger" in live_doc
    assert "turf_ledger" in live_doc

    html = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    expected_pages = ("bilan", "sante", "accueil", "simulateur", "piliers", "contabo", "audit", "plan")
    for p in expected_pages:
        assert f'data-page="{p}"' in html, f"Page manquante : {p}"
        assert f'data-page-tab="{p}"' in html, f"Onglet manquant : {p}"
    assert 'id="page-bilan" class="page-view active"' in html


