"""Collecte d'une journée PMU (programme, partants, pools, rapports) et rattrapage historique."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pandas as pd

from . import couples as cp
from . import normalize as nz
from .pmu import PmuClient
from .store import Store

log = logging.getLogger("turf.collect")


def _collect_course(client: PmuClient, d: date, row: dict, avec_rapports: bool) -> tuple[list[dict], dict, list[dict]]:
    r, c = row["reunion"], row["course"]
    part = client.participants(d, r, c)
    combi = client.combinaisons(d, r, c)
    rapports = client.rapports_definitifs(d, r, c) if avec_rapports else None
    runners, resume = nz.partants(part, d, r, c, combi, rapports)
    return runners, resume, cp.lignes(combi, rapports, row["course_id"])


def collect_day(client: PmuClient, store: Store, d: date, workers: int = 4) -> dict:
    """Collecte complète d'une date. Réécrit les fichiers courses/partants du jour."""
    prog = client.programme(d)
    courses = nz.courses_du_programme(prog or {}, d)
    if not courses:
        log.info("%s : aucun programme", d)
        return {"date": d.isoformat(), "courses": 0, "partants": 0}

    def job(row):
        try:
            return _collect_course(client, d, row, nz.course_terminee(row))
        except Exception as exc:  # une course en échec ne bloque pas la journée
            log.warning("%s : échec %s (%s)", d, row["course_id"], exc)
            return [], {"erreur": str(exc)[:200]}, []

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(job, courses))

    all_runners: list[dict] = []
    all_couples: list[dict] = []
    for row, (runners, resume, couples) in zip(courses, results):
        row.update(resume)
        all_runners.extend(runners)
        all_couples.extend(couples)

    store.write("courses", d, pd.DataFrame(courses))
    store.write("partants", d, pd.DataFrame(all_runners))
    store.write("couples", d, pd.DataFrame(all_couples, columns=cp.COLONNES))
    n_res = sum(1 for r in courses if r.get("resultats"))
    log.info("%s : %d courses (%d avec rapports), %d partants", d, len(courses), n_res, len(all_runners))
    return {"date": d.isoformat(), "courses": len(courses), "avec_rapports": n_res, "partants": len(all_runners)}


def backfill(
    client: PmuClient,
    store: Store,
    start: date,
    end: date,
    force: bool = False,
    workers: int = 4,
    budget_s: float | None = None,
) -> list[dict]:
    """Collecte chaque date de [start, end] (du plus récent au plus ancien). S'arrête si le budget temps est écoulé."""
    t0 = time.monotonic()
    out = []
    d = end
    while d >= start:
        if budget_s and time.monotonic() - t0 > budget_s:
            log.info("Budget temps atteint, arrêt avant %s", d)
            break
        if force or not store.exists("partants", d):
            out.append(collect_day(client, store, d, workers=workers))
        d -= timedelta(days=1)
    return out
