"""Chargement du jeu de données (courses + partants) prêt pour l'analyse."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from . import probas
from .store import Store

COLS_COURSE = [
    "course_id",
    "pays",
    "hippodrome",
    "discipline",
    "specialite",
    "categorie",
    "distance",
    "montant_prix",
    "quinte",
    "depart_ts",
    "nb_partants",
    "nb_declares",
    "pool_g",
    "pool_p",
    "nb_places_payees",
    "offre_sg",
    "offre_sp",
    "resultats",
]


NUMERIQUES = [
    "cote", "cote_ref", "mise_g", "mise_p", "pool_g", "pool_p", "div_g", "div_p", "arrivee",
    "nb_partants", "nb_courses", "nb_victoires", "nb_places", "gains_carriere", "gains_annee",
    "handicap_distance", "handicap_poids", "place_corde", "age", "depart_ts",
]


def preparer(courses: pd.DataFrame, partants: pd.DataFrame, resultats: bool = True) -> pd.DataFrame:
    """Fusionne, filtre les partants, complète les mises et calcule p_mkt.

    resultats=True : ne garde que les courses réglées (backtest).
    """
    c = courses[[k for k in COLS_COURSE if k in courses.columns]].copy()
    if resultats:
        c = c[c["resultats"].fillna(False).astype(bool)]
    df = partants.drop(columns=[k for k in ("pool_g", "pool_p") if k in partants.columns]).merge(
        c, on="course_id", how="inner"
    )
    df = df[df["statut"].eq("PARTANT")].copy()
    for col in NUMERIQUES:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
    df = probas.completer_mises(df)
    df = df[df["p_mkt"].notna()]
    # Le PMU fixe le nombre de places sur les partants DÉCLARÉS (≥ 8 → 3 places, même s'il ne reste que 5 à 7 partants)
    nb = df["nb_partants"].fillna(0).astype(int)
    decl = pd.to_numeric(df["nb_declares"], errors="coerce") if "nb_declares" in df.columns else nb
    k = np.maximum(decl.fillna(nb), nb).astype(int).map(probas.places_payees)
    df["k_places"] = np.minimum(k, np.maximum(nb - 1, 0))  # 3 partants sur 4+ déclarés : 2 places
    df["rang_mkt"] = df.groupby("course_id")["p_mkt"].rank(ascending=False, method="first")
    if resultats:
        df["gagnant"] = (df["div_g"].fillna(0) > 0).astype(int)
        df["place"] = (df["div_p"].fillna(0) > 0).astype(int)
    df["mois"] = df["date"].str[:7]
    # cote de référence (matin) → probabilité normalisée
    inv_ref = 1.0 / df["cote_ref"].where(df["cote_ref"] > 1)
    df["p_ref"] = inv_ref / inv_ref.groupby(df["course_id"]).transform("sum").replace(0, np.nan)
    df["p_ref"] = df["p_ref"].fillna(df["p_mkt"])
    return df.sort_values(["date", "course_id", "num"]).reset_index(drop=True)


def charger(store: Store, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    courses = store.read_range("courses", start, end)
    partants = store.read_range("partants", start, end)
    if courses.empty or partants.empty:
        return pd.DataFrame()
    return preparer(courses, partants, resultats=True)


def estimer_trj(df: pd.DataFrame) -> tuple[float, float]:
    """TRJ gagnant et placé estimés à partir des rapports définitifs."""
    w = df[(df["div_g"] > 0) & df["mise_g"].notna()]
    trj_g = float(np.median(w["div_g"] * w["mise_g"] / w["pool_g"])) if len(w) else probas.TRJ_GAGNANT
    pl = df[(df["div_p"] > 1.05) & df["mise_p"].notna()].copy()
    if pl.empty:
        return trj_g, probas.TRJ_PLACE
    # milieu de l'intervalle d'arrondi (rapports tronqués à 0,10 €)
    pl["benef"] = (pl["div_p"] + 0.05 - 1) * pl["k_places"] * pl["mise_p"]
    placed = df[(df["div_p"] > 0)].groupby("course_id")["mise_p_c"].sum()
    g = pl.groupby("course_id").agg(benef=("benef", "median"), pool=("pool_p", "first"))
    g["s"] = placed.reindex(g.index)
    trj_p = float(np.median((g["s"] + g["benef"]) / g["pool"]))
    return trj_g, trj_p
