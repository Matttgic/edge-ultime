"""Cotes ZEturf : un second pari mutuel (masse séparée du PMU) pour les mêmes courses.

Endpoint public de la page course : /fr/course-du-jour/AAAA-MM-JJ/R{r}C{c}-x/api/cotes
(le slug est libre). Les numéros R/C sont ceux du PMU pour les courses françaises ;
la correspondance est vérifiée a posteriori (corrélation des cotes).

Champs par cheval :
- zt_ref  : cote de référence ZEturf (matin) ;
- zt_sg   : cote simple gagnant ZEturf (finale une fois la course courue) ;
- zt_spmin / zt_spmax : fourchette de la cote simple placé ZEturf ;
- zt_zs / zt_zc : paris maison ZEturf (ZE Show, ZE Couillon).
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pandas as pd
import requests

from .store import Store

log = logging.getLogger("turf.zeturf")

BASE = "https://www.zeturf.fr/fr/course-du-jour"
CHAMPS = {"reference": "zt_ref", "SG": "zt_sg", "SPMin": "zt_spmin", "SPMax": "zt_spmax", "ZS": "zt_zs", "ZC": "zt_zc"}


class ZeturfClient:
    def __init__(self, timeout: float = 20.0, min_interval: float = 0.25, retries: int = 3) -> None:
        self.timeout = timeout
        self.min_interval = min_interval
        self.retries = retries
        self._local = threading.local()
        self._lock = threading.Lock()
        self._last = 0.0

    def _session(self) -> requests.Session:
        s = getattr(self._local, "s", None)
        if s is None:
            s = requests.Session()
            s.headers.update({"User-Agent": "turf-collecteur/0.1", "X-Requested-With": "XMLHttpRequest",
                              "Accept": "application/json"})
            self._local.s = s
        return s

    def _throttle(self) -> None:
        with self._lock:
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()

    def cotes(self, d: date, r: int, c: int) -> dict | None:
        url = f"{BASE}/{d.isoformat()}/R{r}C{c}-x/api/cotes"
        for i in range(self.retries):
            self._throttle()
            try:
                resp = self._session().get(url, timeout=self.timeout)
            except requests.RequestException:
                time.sleep(1.5 * (i + 1))
                continue
            if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("application/json"):
                return resp.json()
            if resp.status_code in (404, 400, 410):
                return None
            time.sleep(1.5 * (i + 1))
        raise RuntimeError(f"ZEturf indisponible ({url})")  # la journée n'est pas écrite : elle sera retentée


def lignes(js: dict | None, course_id: str) -> list[dict]:
    if not js:
        return []
    out = []
    for k, v in js.items():
        if not k.isdigit() or not isinstance(v, dict):
            continue
        odds = v.get("odds") or {}
        row = {"course_id": course_id, "num": int(k)}
        for src, dst in CHAMPS.items():
            val = odds.get(src)
            row[dst] = float(val) if isinstance(val, (int, float)) and val > 0 else None
        out.append(row)
    return out


def collecter_jour(client: ZeturfClient, store: Store, d: date, workers: int = 3, pays: str | None = None) -> int:
    courses = store.read("courses", d)
    if courses is None or courses.empty:
        return 0
    if pays:
        courses = courses[courses["pays"] == pays]
    jobs = list(courses[["course_id", "reunion", "course"]].itertuples(index=False))

    def job(t):
        return lignes(client.cotes(d, int(t.reunion), int(t.course)), t.course_id)

    with ThreadPoolExecutor(max_workers=workers) as ex:  # une erreur réseau persistante interrompt la journée
        rows = [r for res in ex.map(job, jobs) for r in res]
    store.write("zeturf", d, pd.DataFrame(rows, columns=["course_id", "num", *CHAMPS.values()]))
    return len(rows)


def rattrapage(client: ZeturfClient, store: Store, start: date, end: date, force: bool = False,
               budget_s: float | None = None, workers: int = 3) -> int:
    t0, d, n = time.monotonic(), end, 0
    while d >= start:
        if budget_s and time.monotonic() - t0 > budget_s:
            break
        if store.exists("courses", d) and (force or not store.exists("zeturf", d)):
            k = collecter_jour(client, store, d, workers=workers)
            log.info("%s : %d lignes ZEturf", d, k)
            n += 1
        d -= timedelta(days=1)
    return n
