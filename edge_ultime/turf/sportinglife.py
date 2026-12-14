"""Cotes de départ (SP) britanniques via Sporting Life, pour les courses étrangères jouables au PMU.

Le SP britannique (marché des bookmakers sur l'hippodrome, aligné sur Betfair) est
un marché « sharp » : il sert de référence pour juger les cotes PMU sur les mêmes
courses (Royaume-Uni, Irlande, États-Unis, Hong Kong…), où le pool PMU est petit.

Pages publiques (Next.js, données dans __NEXT_DATA__) :
- /racing/results/AAAA-MM-JJ : réunions et courses du jour ;
- /racing/results/AAAA-MM-JJ/<hippodrome>/<id>/x : partants, SP, arrivée.

Table `sl` : course_id, num, nom_sl, sp (décimale), sp_ouv (cote d'ouverture), sp_hist (prix successifs, « | »), sl_pos.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests

from .store import Store

log = logging.getLogger("turf.sportinglife")

BASE = "https://www.sportinglife.com/racing/results"
PAYS = ("GBR", "IRL", "USA", "HKG", "ARE", "AUS", "ZAF", "CAN")  # pays couverts par Sporting Life
_NEXT = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)


def cote_decimale(s: str | None) -> float | None:
    if not s:
        return None
    s = s.strip().upper().rstrip("FJC").strip()
    if s in ("EVS", "EVENS"):
        return 2.0
    m = re.fullmatch(r"(\d+)/(\d+)", s)
    if m:
        return 1.0 + int(m.group(1)) / int(m.group(2))
    try:
        v = float(s)
        return v if v > 1 else None
    except ValueError:
        return None


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()
    s = re.sub(r"\(.*?\)", "", s)
    return re.sub(r"[^A-Z0-9]", "", s)


class SportingLife:
    def __init__(self, min_interval: float = 0.5, timeout: float = 45.0) -> None:
        self.min_interval, self.timeout, self._last = min_interval, timeout, 0.0
        self._lock, self._local = threading.Lock(), threading.local()

    def _session(self) -> requests.Session:
        s = getattr(self._local, "s", None)
        if s is None:
            s = self._local.s = requests.Session()
            s.headers.update({"User-Agent": "Mozilla/5.0 (turf-collecteur)"})
        return s

    def _get(self, url: str) -> dict | None:
        for i in range(3):
            with self._lock:
                wait = self._last + self.min_interval - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            try:
                r = self._session().get(url, timeout=self.timeout)
            except requests.RequestException:
                time.sleep(2 * (i + 1))
                continue
            if r.status_code == 404:
                return None
            if r.status_code == 200:
                m = _NEXT.search(r.text)
                return json.loads(m.group(1))["props"]["pageProps"] if m else None
            time.sleep(2 * (i + 1))
        return None

    def courses(self, d: date, live: bool = False) -> list[dict]:
        url = f"https://www.sportinglife.com/racing/racecards/{d.isoformat()}" if live else f"{BASE}/{d.isoformat()}"
        pp = self._get(url) or {}
        out = []
        for m in pp.get("meetings") or []:
            ms = m.get("meeting_summary") or {}
            nom = (ms.get("course") or {}).get("name", "")
            for r in m.get("races") or []:
                t = r.get("time") or ""
                if not re.fullmatch(r"\d{1,2}:\d{2}", t):
                    continue
                hh, mm = map(int, t.split(":"))
                ts = datetime(d.year, d.month, d.day, hh, mm, tzinfo=timezone.utc)  # heures affichées en GMT toute l'année
                out.append({"hippodrome": nom, "cle": norm(nom), "race_id": r["race_summary_reference"]["id"],
                            "ts": ts.timestamp(), "slug": re.sub(r"[^a-z0-9]+", "-", nom.lower()).strip("-")})
        return out

    def partants(self, d: date, slug: str, race_id: int) -> list[dict]:
        pp = self._get(f"{BASE}/{d.isoformat()}/{slug}/{race_id}/x") or {}
        out = []
        for r in (pp.get("race") or {}).get("rides") or []:
            if r.get("ride_status") != "RUNNER":
                continue
            out.append({"num": r.get("cloth_number"), "nom_sl": (r.get("horse") or {}).get("name"),
                        **_mouvements(r), "sl_pos": r.get("finish_position")})
        return out


def _mouvements(r: dict) -> dict:
    """SP, cote d'ouverture et historique des prix sur l'hippodrome (du plus ancien au SP)."""
    b = r.get("betting") or {}
    hist = [x for x in (cote_decimale(h) for h in b.get("historical_odds") or []) if x]
    m = re.search(r"\bop ([0-9/]+|evs)", str(r.get("bet_movements") or ""), re.I)
    ouv = cote_decimale(m.group(1)) if m else (hist[0] if hist else None)
    return {"sp": cote_decimale(b.get("current_odds")), "sp_ouv": ouv,
            "sp_hist": "|".join(f"{x:.3g}" for x in hist) or None}


COLONNES = ["course_id", "num", "nom_sl", "sp", "sp_ouv", "sp_hist", "sl_pos"]


def apparier(pmu: pd.DataFrame, sl: list[dict], tol_s: int = 600) -> list[tuple[str, dict]]:
    """Associe chaque course PMU (hippodrome + heure) à une course Sporting Life."""
    out = []
    for row in pmu.itertuples(index=False):
        cle = norm(row.hippodrome)
        ts = pd.Timestamp(row.depart).timestamp()
        cands = [c for c in sl if (c["cle"].startswith(cle[:6]) or cle.startswith(c["cle"][:6])) and abs(c["ts"] - ts) <= tol_s]
        if cands:
            out.append((row.course_id, min(cands, key=lambda c: abs(c["ts"] - ts))))
    return out


def collecter_jour(client: SportingLife, store: Store, d: date, workers: int = 4) -> int:
    courses = store.read("courses", d)
    if courses is None or courses.empty:
        return 0
    cibles = courses[courses["pays"].isin(PAYS)]
    rows: list[dict] = []
    if not cibles.empty:
        paires = apparier(cibles, client.courses(d))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            res = ex.map(lambda pc: (pc[0], client.partants(d, pc[1]["slug"], pc[1]["race_id"])), paires)
            for cid, parts in res:
                rows.extend({"course_id": cid, **p} for p in parts)
    store.write("sl", d, pd.DataFrame(rows, columns=COLONNES))
    return len(rows)


def rattrapage(client: SportingLife, store: Store, start: date, end: date, budget_s: float | None = None) -> int:
    t0, d, n = time.monotonic(), end, 0
    while d >= start:
        if budget_s and time.monotonic() - t0 > budget_s:
            break
        if store.exists("courses", d) and not store.exists("sl", d):
            k = collecter_jour(client, store, d)
            log.info("%s : %d partants appariés", d, k)
            n += 1
        d -= timedelta(days=1)
    return n


# --------------------------------------------------------------------------- valeur

ALPHA_SP = 1.03  # biais favori-outsider résiduel du SP (mesuré sur 2026)


def ajouter_sp(df: pd.DataFrame, sl: pd.DataFrame, trj_g: float, trj_p: float, mise: float = 0.0,
               alpha: float = ALPHA_SP) -> pd.DataFrame:
    """Ajoute sp, p_sp, ev_g_sp, ev_p_sp aux courses dont tous les partants ont un SP et dont les noms concordent."""
    from . import probas
    from .strategies import esperances

    df = df.drop(columns=[c for c in ("sp", "nom_sl", "p_sp", "ev_g_sp", "ev_p_sp", "pp_sp") if c in df.columns])
    if sl is None or sl.empty:
        return df
    m = df.merge(sl[["course_id", "num", "nom_sl", "sp"]], on=["course_id", "num"], how="left")
    m["_ok"] = m["nom"].fillna("").map(norm) == m["nom_sl"].fillna("").map(norm)
    g = m.groupby("course_id")
    valides = g["_ok"].transform("mean").gt(0.8) & g["sp"].transform(lambda s: s.notna().all())
    sub = m[valides].copy()
    m = m.drop(columns="_ok")
    if sub.empty:
        return m
    q = (1.0 / sub["sp"]) ** alpha
    sub["p_sp"] = q / q.groupby(sub["course_id"]).transform("sum")
    sub = esperances(sub.drop(columns="_ok"), "p_sp", "sp", trj_g, trj_p, mise)
    for c in ("p_sp", "ev_g_sp", "ev_p_sp", "pp_sp"):
        m.loc[sub.index, c] = sub[c]
    return m


def prix_live(r: dict) -> tuple[float | None, str]:
    """Prix du marché en direct d'un partant sur la carte de course.

    Avant le départ, `current_odds` est la cote PRÉVISIONNELLE (presse du matin), pas le marché :
    on prend la dernière cote de l'hippodrome (`historical_odds`, ordre chronologique),
    sinon le prix Betfair Sportsbook (`bookmakerOdds`), sinon la prévision.
    """
    hist = [x for x in (cote_decimale(h) for h in (r.get("betting") or {}).get("historical_odds") or []) if x]
    if hist:
        return hist[-1], "hippodrome"
    for bo in r.get("bookmakerOdds") or []:
        v = bo.get("decimalOdds")
        if isinstance(v, (int, float)) and v > 1:
            return float(v), "bookmaker"
    return cote_decimale((r.get("betting") or {}).get("current_odds")), "prevision"


def cotes_live(client: SportingLife, d: date, courses_sl: list[dict], course: dict) -> pd.DataFrame:
    """Cotes britanniques en direct (carte de course) pour une course PMU, ou vide."""
    pmu = pd.DataFrame([{"course_id": course["course_id"], "hippodrome": course.get("hippodrome", ""),
                         "depart": course.get("depart")}])
    paires = apparier(pmu, courses_sl)
    if not paires:
        return pd.DataFrame(columns=COLONNES[:-1])
    _, c = paires[0]
    pp = client._get(f"https://www.sportinglife.com/racing/racecards/{d.isoformat()}/{c['slug']}/racecard/{c['race_id']}/x") or {}
    rows = []
    for r in (pp.get("race") or {}).get("rides") or []:
        if r.get("ride_status") != "RUNNER":
            continue
        sp, src = prix_live(r)
        rows.append({"course_id": course["course_id"], "num": r.get("cloth_number"),
                     "nom_sl": (r.get("horse") or {}).get("name"), **_mouvements(r), "sp": sp, "source_sp": src})
    df = pd.DataFrame(rows, columns=COLONNES[:-1] + ["source_sp"])
    if not df.empty and df["source_sp"].eq("prevision").any():  # marché pas encore ouvert pour certains partants
        log.warning("%s : cote prévisionnelle pour %d partants, course écartée", course["course_id"],
                    int(df["source_sp"].eq("prevision").sum()))
        df["sp"] = np.nan
    return df
