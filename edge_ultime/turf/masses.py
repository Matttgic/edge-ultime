"""Masses complémentaires du PMU : points de vente (OFFLINE) et matrice complète du couplé gagnant.

- Table `offline` : course_id, num, cote_off (cote finale des points de vente), pool_g_off, pool_p_off.
  La masse des points de vente est séparée de la masse internet, ≈ 6 fois plus grosse, jouée par
  une autre clientèle : une seconde référence pour juger les cotes internet.
- Table `matrice_cg` : course_id, combi (« a-b »), rapport (rapport probable final pour 1 €, entier,
  plafonné à 999), tendance, grosse_prise, total (pool couplé gagnant internet, €).
  Toutes les paires, et non seulement les 12 plus jouées.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pandas as pd

from .pmu import PmuClient
from .store import Store

log = logging.getLogger("turf.masses")

COLS_OFF = ["course_id", "num", "cote_off", "pool_g_off", "pool_p_off"]
COLS_CG = ["course_id", "combi", "rapport", "tendance", "grosse_prise", "total"]


def lignes_offline(part: dict | None, combi: dict | None, course_id: str) -> list[dict]:
    if not part:
        return []
    pools = {c.get("pariType"): (c.get("totalEnjeu") or 0) / 100.0 for c in (combi or {}).get("combinaisons") or []}
    out = []
    for p in part.get("participants") or []:
        if p.get("statut") not in (None, "PARTANT"):
            continue
        r = (p.get("dernierRapportDirect") or {}).get("rapport")
        out.append({"course_id": course_id, "num": p.get("numPmu"), "cote_off": r if r and r > 1 else None,
                    "pool_g_off": pools.get("SIMPLE_GAGNANT"), "pool_p_off": pools.get("SIMPLE_PLACE")})
    return out


def lignes_matrice(js: dict | None, course_id: str) -> list[dict]:
    if not js:
        return []
    total = (js.get("totalEnjeu") or 0) / 100.0
    out = []
    for r in js.get("rapportsParticipant") or []:
        n = r.get("numerosParticipant") or []
        if len(n) != 2:
            continue
        a, b = sorted(int(x) for x in n)
        out.append({"course_id": course_id, "combi": f"{a}-{b}", "rapport": r.get("rapportDirect"),
                    "tendance": r.get("tendance"), "grosse_prise": bool(r.get("grossePrise")), "total": total})
    return out


def collecter_jour(client: PmuClient, store: Store, d: date, workers: int = 3) -> int:
    courses = store.read("courses", d)
    if courses is None or courses.empty:
        return 0

    def job(t):
        r, c = int(t.reunion), int(t.course)
        off = lignes_offline(client.participants_offline(d, r, c), client.combinaisons_offline(d, r, c), t.course_id)
        return off, lignes_matrice(client.rapports_probables(d, r, c), t.course_id)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        res = list(ex.map(job, courses[["course_id", "reunion", "course"]].itertuples(index=False)))
    store.write("offline", d, pd.DataFrame([x for o, _ in res for x in o], columns=COLS_OFF))
    store.write("matrice_cg", d, pd.DataFrame([x for _, m in res for x in m], columns=COLS_CG))
    return sum(len(o) for o, _ in res)


def rattrapage(client: PmuClient, store: Store, start: date, end: date, budget_s: float | None = None) -> int:
    t0, d, n = time.monotonic(), end, 0
    while d >= start:
        if budget_s and time.monotonic() - t0 > budget_s:
            break
        if store.exists("courses", d) and not store.exists("matrice_cg", d):
            log.info("%s : %d partants (points de vente)", d, collecter_jour(client, store, d))
            n += 1
        d -= timedelta(days=1)
    return n
