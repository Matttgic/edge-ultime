"""Chargeurs des jeux de données historiques réels issus des 7 dépôts GitHub.

Stratégie de chargement :
1. Cache local dans ``.cache_donnees/`` (exclu de Git).
2. Dépôts locaux frères sous ``/home/antigravity/Matttgic/`` si présents.
3. Fallback ``gh api`` sur ``Matttgic/<repo>`` (branches ``main`` ou ``donnees``).
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import subprocess
from pathlib import Path
from typing import Any

RACINE = Path(__file__).resolve().parent.parent
CACHE_DIR = RACINE / ".cache_donnees"
SIBLING_ROOT = RACINE.parent

# Référence gelée hors échantillon 2024-01 -> 2025-11 (31 000 courses, 344 000 partants,
# mise 5 € incluse), extraite textuellement de turf/docs/RESULTATS.md.
TURF_HOLDOUT_2024_2025: dict[str, dict[str, Any]] = {
    "couple_CG_1.30": {"roi": 0.15, "z": 3.7, "mois_positifs": 16, "mois_total": 20, "verdict": "Solide (pools finaux)"},
    "couple_CP_1.30": {"roi": 0.10, "z": 3.2, "mois_positifs": 15, "mois_total": 20, "verdict": "Solide (pools finaux)"},
    "sp_P_1.05": {"roi": 0.11, "z": 2.4, "mois_positifs": 14, "mois_total": 20, "verdict": "Tient"},
    "sp_G_1.10": {"roi": 0.21, "z": 1.9, "mois_positifs": 12, "mois_total": 20, "verdict": "Plausible, très dispersé"},
    "drz_P_fav": {"roi": 0.027, "z": 2.7, "mois_positifs": 17, "mois_total": 20, "verdict": "Faible mais stable"},
    "placemod_P_trot": {"roi": 0.006, "z": 0.5, "mois_positifs": None, "mois_total": 20, "verdict": "Échoue : surajusté"},
    "placemod_P_fav": {"roi": 0.013, "z": 1.4, "mois_positifs": None, "mois_total": 20, "verdict": "Faible"},
}


def _gh_fetch_bytes(repo: str, path: str, ref: str) -> bytes:
    """Télécharge un fichier brut via ``gh api``."""
    cmd = [
        "gh", "api",
        "-H", "Accept: application/vnd.github.raw",
        f"repos/Matttgic/{repo}/contents/{path}?ref={ref}",
    ]
    res = subprocess.run(cmd, capture_output=True, check=False)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Échec gh api pour Matttgic/{repo}/{path}@{ref}: {err[:300]}")
    return res.stdout


def _fetch_cached_bytes(repo: str, path: str, ref: str, local_fallback: Path | None = None) -> bytes:
    """Lit depuis fichier local frère, sinon cache ``.cache_donnees/``, sinon ``gh api``."""
    if local_fallback is not None and local_fallback.is_file():
        return local_fallback.read_bytes()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_key = f"{repo}__{ref}__{path.replace('/', '__')}"
    cached = CACHE_DIR / cache_key
    if cached.is_file() and cached.stat().st_size > 0:
        return cached.read_bytes()

    raw = _gh_fetch_bytes(repo, path, ref)
    cached.write_bytes(raw)
    return raw


def _fetch_json(repo: str, path: str, ref: str, local_fallback: Path | None = None) -> Any:
    raw = _fetch_cached_bytes(repo, path, ref, local_fallback=local_fallback)
    if path.endswith(".gz"):
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def load_cotes_value_paris() -> list[dict[str, Any]]:
    """Charge et déduplique par ``id`` tous les paris de ``cotes-value@donnees`` (archives + paris.json)."""
    files = [
        "archives/paris-2026-10.json.gz",
        "archives/paris-2026-11.json.gz",
        "paris.json",
    ]
    by_id: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for f in files:
        rows = _fetch_json("cotes-value", f, "donnees")
        if not isinstance(rows, list):
            continue
        for r in rows:
            if not isinstance(r, dict):
                continue
            pid = str(r.get("id") or "")
            if not pid:
                ordered.append(r)
                continue
            if pid in by_id:
                by_id[pid] = r
            else:
                by_id[pid] = r
                ordered.append(r)
    # Reconstruire en gardant la version la plus récente pour chaque id
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for r in ordered:
        pid = str(r.get("id") or "")
        if not pid:
            out.append(r)
        elif pid not in seen:
            seen.add(pid)
            out.append(by_id[pid])
    return out


def load_turf_backtest_rows(strategies: set[str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Streame ``turf/docs/BACKTEST_2026-12.paris.csv.gz`` (509 321 lignes) en mémoire compacte."""
    local_path = SIBLING_ROOT / "turf" / "docs" / "BACKTEST_2026-12.paris.csv.gz"
    raw = _fetch_cached_bytes("turf", "docs/BACKTEST_2026-12.paris.csv.gz", "main", local_fallback=local_path)
    grouped: dict[str, list[dict[str, Any]]] = {}
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            strat = row.get("strategie") or ""
            if strategies is not None and strat not in strategies:
                continue
            grouped.setdefault(strat, []).append({
                "strategie": strat,
                "pari": row.get("pari") or "",
                "date": row.get("date") or "",
                "mois": row.get("mois") or "",
                "course_id": row.get("course_id") or "",
                "discipline": row.get("discipline") or "",
                "cote": float(row["cote"]) if row.get("cote") else None,
                "ev": float(row["ev"]) if row.get("ev") else None,
                "retour": float(row["retour"]) if row.get("retour") else 0.0,
                "gain": float(row["gain"]) if row.get("gain") else 0.0,
            })
    return grouped


def load_euria_episodes() -> list[dict[str, Any]]:
    """Charge tous les milieux réglés ``cotes-value@donnees/euria_regles/2026-11.json`` & ``2026-12.json``."""
    episodes: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for month in ("2026-11", "2026-12"):
        doc = _fetch_json("cotes-value", f"euria_regles/{month}.json", "donnees")
        items = doc.get("episodes", []) if isinstance(doc, dict) else (doc if isinstance(doc, list) else [])
        for ep in items:
            if not isinstance(ep, dict):
                continue
            eid = str(ep.get("id") or ep.get("cle") or len(episodes))
            if eid in seen_ids:
                continue
            seen_ids.add(eid)
            episodes.append(ep)
    return episodes


def load_props_papier() -> dict[str, Any]:
    """Charge ``cotes-value@donnees/props_papier.json`` (148 paris props réglés vs Pinnacle)."""
    doc = _fetch_json("cotes-value", "props_papier.json", "donnees")
    return doc if isinstance(doc, dict) else {}


def load_boosts_datasets() -> dict[str, Any]:
    """Charge ``cotes-boostees/analyses/conseil-initial.json`` (979 réglés) + ``cotes-value@donnees/boosts_resultats.json``."""
    local_conseil = SIBLING_ROOT / "cotes-boostees" / "analyses" / "conseil-initial.json"
    conseil = _fetch_json("cotes-boostees", "analyses/conseil-initial.json", "main", local_fallback=local_conseil)
    boosts_res = _fetch_json("cotes-value", "boosts_resultats.json", "donnees")
    boosts_live = _fetch_json("cotes-value", "boosts.json", "donnees")
    return {
        "conseil_initial": conseil if isinstance(conseil, dict) else {},
        "boosts_resultats": boosts_res if isinstance(boosts_res, dict) else {},
        "boosts_live": boosts_live if isinstance(boosts_live, dict) else {},
    }


def load_cotes_lab_data() -> dict[str, Any]:
    """Charge ``cotes-lab@donnees/paris_papier.json`` (561 paris) et ``bilan.json``."""
    paris = _fetch_json("cotes-lab", "paris_papier.json", "donnees")
    bilan = _fetch_json("cotes-lab", "bilan.json", "donnees")
    return {
        "paris_papier": paris if isinstance(paris, list) else [],
        "bilan": bilan if isinstance(bilan, dict) else {},
    }


def load_valuebet_fr_turf() -> dict[str, Any]:
    """Charge ``valuebet-fr/valuebet/turf/backtest_result.json`` (719 paris SG OFFLINE)."""
    local_path = SIBLING_ROOT / "valuebet-fr" / "valuebet" / "turf" / "backtest_result.json"
    doc = _fetch_json("valuebet-fr", "valuebet/turf/backtest_result.json", "main", local_fallback=local_path)
    return doc if isinstance(doc, dict) else {}
