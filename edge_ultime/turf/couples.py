"""Couplé gagnant / couplé placé (collectés avec chaque journée ; ce module sert aussi au rattrapage) : mises des 12 combinaisons les plus jouées et rapports.

Le PMU publie, par pool, les 12 combinaisons les plus jouées avec leur mise totale.
Pour ces combinaisons (les « favoris » du couplé), le rapport est connu à l'avance
au prélèvement près : rapport ≈ TRJ × pool / mise sur la combinaison. On peut donc
comparer à la probabilité de la paire issue du pool simple gagnant (Harville).

Table `couples` : course_id, pari (CG, CP), combi (« a-b », a < b), mise (€), total (€), div (€ pour 1 €, 0 si perdante).
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .pmu import PmuClient
from .store import Store

log = logging.getLogger("turf.couples")

PARIS = {"E_COUPLE_GAGNANT": "CG", "E_COUPLE_PLACE": "CP"}
COLONNES = ["course_id", "pari", "combi", "mise", "total", "div"]


def _cle(nums) -> str:
    a = sorted(int(x) for x in nums)
    return f"{a[0]}-{a[1]}"


def lignes(combi: dict | None, rapports: list | None, course_id: str) -> list[dict]:
    if not combi:
        return []
    divs: dict[tuple[str, str], float] = {}
    for it in rapports or []:
        code = PARIS.get(it.get("typePari"))
        if not code:
            continue
        for r in it.get("rapports") or []:
            nums = str(r.get("combinaison", "")).split("-")
            if len(nums) == 2 and all(n.isdigit() for n in nums):
                divs[(code, _cle(nums))] = (r.get("dividendePourUnEuro") or 0) / 100.0
    out = []
    for it in combi.get("combinaisons") or []:
        code = PARIS.get(it.get("pariType"))
        if not code:
            continue
        total = (it.get("totalEnjeu") or 0) / 100.0
        for c in it.get("listeCombinaisons") or []:
            nums = c.get("combinaison") or []
            if len(nums) != 2:
                continue
            k = _cle(nums)
            out.append({"course_id": course_id, "pari": code, "combi": k, "mise": (c.get("totalEnjeu") or 0) / 100.0,
                        "total": total, "div": divs.get((code, k), 0.0)})
    # combinés gagnants hors des 12 publiés (mise inconnue = 0) : nécessaires au règlement
    vus = {(r["pari"], r["combi"]) for r in out}
    totaux = {r["pari"]: r["total"] for r in out}
    for (code, k), dv in divs.items():
        if (code, k) not in vus and dv > 0:
            out.append({"course_id": course_id, "pari": code, "combi": k, "mise": 0.0,
                        "total": totaux.get(code, 0.0), "div": dv})
    return out


def collecter_jour(client: PmuClient, store: Store, d: date, workers: int = 4) -> int:
    courses = store.read("courses", d)
    if courses is None or courses.empty:
        return 0
    courses = courses[courses["resultats"].fillna(False).astype(bool)] if "resultats" in courses else courses

    def job(t):
        try:
            r, c = int(t.reunion), int(t.course)
            return lignes(client.combinaisons(d, r, c), client.rapports_definitifs(d, r, c), t.course_id)
        except Exception as exc:
            log.warning("%s : %s", t.course_id, exc)
            return []

    with ThreadPoolExecutor(max_workers=workers) as ex:
        rows = [x for res in ex.map(job, courses[["course_id", "reunion", "course"]].itertuples(index=False)) for x in res]
    store.write("couples", d, pd.DataFrame(rows, columns=COLONNES))
    return len(rows)


def rattrapage(client: PmuClient, store: Store, start: date, end: date, budget_s: float | None = None) -> int:
    t0, d, n = time.monotonic(), end, 0
    while d >= start:
        if budget_s and time.monotonic() - t0 > budget_s:
            break
        if store.exists("courses", d) and not store.exists("couples", d):
            log.info("%s : %d combinaisons", d, collecter_jour(client, store, d))
            n += 1
        d -= timedelta(days=1)
    return n


# --------------------------------------------------------------------------- valeur

TRJ_DEFAUT = {"CG": 0.79, "CP": 0.776}  # mesurés (pools internet, 2026)
PARTS = {"CG": 1, "CP": 3}
# Couplé placé (règle PMU) : rapport = 1 + (TRJ × pool − S) / (3 × mise sur la combinaison),
# S = mises des 3 combinaisons gagnantes. Le rapport dépend donc du 3e cheval.
SEUILS = {"couple_CG_1.30": ("CG", 1.30), "couple_CP_1.30": ("CP", 1.30)}
MATRICE = {"matrice_CG_1.30": (1.30, 100.0)}  # (seuil d'EV, rapport probable maximal) ; hors des 12 publiées
DESCRIPTIONS = {
    "matrice_CG_1.30": "Couplé gagnant hors des 12 combinaisons publiées (matrice des rapports probables, rapport ≤ 100) : EV ≥ 1,30.",
    "couple_CG_1.30": "Couplé gagnant, 12 combinaisons publiées : P(paire) du modèle × rapport attendu ≥ 1,30.",
    "couple_CP_1.30": "Couplé placé, 12 combinaisons publiées : P(paire dans les 3) du modèle × rapport attendu ≥ 1,30.",
}


def estimer_trj(c: pd.DataFrame) -> dict[str, float]:
    """TRJ effectif sur les combinaisons gagnantes publiées.

    CG : rapport × mise / pool. CP : (3 s (rapport − 1) + S) / pool, sur les courses dont
    les 3 combinaisons gagnantes sont publiées.
    """
    out = dict(TRJ_DEFAUT)
    w = c[(c["div"] > 0) & (c["total"] > 0) & (c["mise"] > 0)]
    x = w[w["pari"] == "CG"]
    if len(x) >= 200:
        out["CG"] = float((x["div"] * x["mise"] / x["total"]).median())
    x = w[w["pari"] == "CP"]
    x = x[x.groupby("course_id")["combi"].transform("size") == 3]
    if len(x) >= 600:
        S = x.groupby("course_id")["mise"].transform("sum")
        out["CP"] = float(((3 * x["mise"] * (x["div"] - 1) + S) / x["total"]).median())
    return out


def retour(pari: str, div: float, s: float, total: float, mise: float, trj: float) -> float:
    """Retour pour 1 € d'un combiné, impact de sa propre mise inclus ; 0 si perdant.

    s = mise publiée sur la combinaison (0 si inconnue : CG → déduite du rapport, CP → impact ignoré).
    """
    if not div or div <= 0:
        return 0.0
    if mise <= 0 or total <= 0:
        return float(div)
    if pari == "CG":
        s = s if s > 0 else trj * total / div
        return max(div * s / (s + mise) * (total + mise) / total, RAPPORT_MIN)
    if s <= 0:
        return float(div)
    return max(1 + (3 * s * (div - 1) - (1 - trj) * mise) / (3 * (s + mise)), RAPPORT_MIN)


RAPPORT_MIN = 1.05


def _mises_cp(cc: pd.DataFrame, idx: dict[int, int], q: np.ndarray) -> np.ndarray:
    """Matrice des mises couplé placé : publiées, sinon reste du pool réparti ∝ q_i q_j."""
    n = len(q)
    s = np.zeros((n, n))
    connu = np.zeros((n, n), dtype=bool)
    total = 0.0
    for r in cc.itertuples(index=False):
        a, b = (int(x) for x in r.combi.split("-"))
        if a in idx and b in idx and r.mise > 0:
            i, j = idx[a], idx[b]
            s[i, j] = s[j, i] = r.mise
            connu[i, j] = connu[j, i] = True
        total = r.total
    poids = np.outer(q, q)
    np.fill_diagonal(poids, 0.0)
    poids[connu] = 0.0
    reste = max(total - s[np.triu_indices(n, 1)].sum(), 0.0)
    tot_p = poids[np.triu_indices(n, 1)].sum()
    if tot_p > 0:
        s += poids / tot_p * reste
    return s


def esperances(pred: pd.DataFrame, c: pd.DataFrame, p_col: str = "p_mod", mise: float = 0.0,
               trj: dict[str, float] | None = None) -> pd.DataFrame:
    """EV de chaque combinaison publiée : P(paire) (Harville escompté) × rapport attendu.

    CG : rapport attendu = TRJ × (pool + mise) / (mise sur la combinaison + mise).
    CP : règle PMU, moyennée sur le 3e cheval (mises non publiées estimées).
    `retour` (si `div` connu) = rapport réel corrigé de l'impact de sa propre mise.
    """
    from . import probas

    trj = trj or TRJ_DEFAUT
    c = c[c["course_id"].isin(pred["course_id"].unique())]
    par_course = {cid: g for cid, g in c.groupby("course_id")}
    rows = []
    for cid, g in pred.groupby("course_id", sort=False):
        cc = par_course.get(cid)
        if cc is None or len(g) < 4:
            continue
        p = g[p_col].fillna(0).to_numpy(float)
        if p.sum() <= 0:
            continue
        idx = {int(n): i for i, n in enumerate(g["num"])}
        p2 = probas.probas_ensembles(p, 2)
        t3 = probas.probas_ensembles(p, 3) if int(g["k_places"].iloc[0]) == 3 else None
        p3 = t3.sum(axis=2) if t3 is not None else None
        if t3 is not None:
            q = g["p_mkt"].fillna(0).to_numpy(float) if "p_mkt" in g else p
            s_cp = _mises_cp(cc[cc["pari"] == "CP"], idx, q / q.sum() if q.sum() > 0 else p / p.sum())
        for r in cc.itertuples(index=False):
            a, b = (int(x) for x in r.combi.split("-"))
            if a not in idx or b not in idx or r.mise <= 0:
                continue
            if r.pari == "CG":
                pr = p2[idx[a], idx[b]]
            elif p3 is not None:
                pr = p3[idx[a], idx[b]]
            else:
                continue
            if r.pari == "CG":
                rap = max(trj["CG"] * (r.total + mise) / (r.mise + mise), 1.05)
                ret = retour("CG", r.div, r.mise, r.total, mise, trj["CG"])
            else:  # rapport attendu sachant la paire placée : moyenne sur le 3e cheval
                i, j = idx[a], idx[b]
                w3 = t3[i, j]
                S = s_cp[i, j] + mise + s_cp[i] + s_cp[j]  # S pour chaque 3e cheval possible
                r3 = np.maximum(1 + (trj["CP"] * (r.total + mise) - S) / (3 * (s_cp[i, j] + mise)), 1.05)
                rap = float((w3 * r3).sum() / w3.sum()) if w3.sum() > 0 else 1.05
                ret = retour("CP", r.div, r.mise, r.total, mise, trj["CP"])
            rows.append({"course_id": cid, "pari": r.pari, "combi": r.combi, "proba": pr, "rapport_estime": rap,
                         "ev": pr * rap, "retour": ret})
    return pd.DataFrame(rows, columns=["course_id", "pari", "combi", "proba", "rapport_estime", "ev", "retour"])


def esperances_glissantes(pred: pd.DataFrame, c: pd.DataFrame, p_col: str = "p_mod", mise: float = 0.0,
                          jours: int = 90) -> pd.DataFrame:
    """`esperances` mois par mois, avec le TRJ mesuré sur les `jours` précédents (il change d'une année à l'autre)."""
    jour = pd.to_datetime(c["course_id"].str[:10])
    mois = pd.to_datetime(pred["date"]).dt.to_period("M")
    out = []
    for m, g in pred.groupby(mois):
        debut = m.start_time
        passe = c[(jour < debut) & (jour >= debut - pd.Timedelta(days=jours))]
        trj = estimer_trj(passe) if len(passe) else dict(TRJ_DEFAUT)
        out.append(esperances(g, c, p_col, mise, trj))
    return pd.concat(out, ignore_index=True) if out else esperances(pred.iloc[:0], c, p_col, mise)


def esperances_matrice(pred: pd.DataFrame, m: pd.DataFrame, p_col: str = "p_mod", mise: float = 0.0,
                       trj: float = TRJ_DEFAUT["CG"], exclure: pd.DataFrame | None = None) -> pd.DataFrame:
    """EV couplé gagnant de toutes les paires, d'après la matrice des rapports probables (table `matrice_cg`).

    Mise implicite sur la paire = TRJ × pool / rapport probable ; `exclure` : combinaisons déjà publiées (top 12).
    """
    from . import probas

    deja = set() if exclure is None else set(zip(exclure["course_id"], exclure["combi"]))
    rows = []
    for cid, g in pred.groupby("course_id", sort=False):
        mm = m[m["course_id"] == cid]
        if mm.empty or len(g) < 4:
            continue
        p = g[p_col].fillna(0).to_numpy(float)
        if p.sum() <= 0:
            continue
        idx = {int(n): i for i, n in enumerate(g["num"])}
        p2 = probas.probas_ensembles(p, 2)
        for r in mm.itertuples(index=False):
            a, b = (int(x) for x in r.combi.split("-"))
            rp = pd.to_numeric(r.rapport, errors="coerce")
            if a not in idx or b not in idx or not rp or rp <= 1 or rp >= 999 or (cid, r.combi) in deja or r.total <= 0:
                continue
            s = trj * r.total / rp
            rap = max(trj * (r.total + mise) / (s + mise), RAPPORT_MIN)
            pr = p2[idx[a], idx[b]]
            rows.append({"course_id": cid, "pari": "CG", "combi": r.combi, "proba": pr, "rapport_estime": rap,
                         "rapport_probable": rp, "ev": pr * rap})
    return pd.DataFrame(rows, columns=["course_id", "pari", "combi", "proba", "rapport_estime", "rapport_probable", "ev"])


def paris(ev: pd.DataFrame, pred: pd.DataFrame) -> pd.DataFrame:
    """Paris des stratégies couplés, au format de backtest.executer."""
    info = pred.drop_duplicates("course_id").set_index("course_id")[["date", "mois", "discipline"]]
    out = []
    for nom, (pari, seuil) in SEUILS.items():
        sel = ev[(ev["pari"] == pari) & (ev["ev"] >= seuil)].join(info, on="course_id")
        if sel.empty:
            continue
        out.append(pd.DataFrame({"strategie": nom, "pari": pari, "date": sel["date"], "mois": sel["mois"],
                                 "course_id": sel["course_id"], "num": np.nan, "nom": sel["combi"],
                                 "discipline": sel["discipline"], "cote": sel["rapport_estime"], "ev": sel["ev"],
                                 "retour": sel["retour"]}))
    if not out:
        return pd.DataFrame()
    b = pd.concat(out, ignore_index=True)
    b["gain"] = b["retour"] - 1.0
    return b
