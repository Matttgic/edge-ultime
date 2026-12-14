"""Stratégies de sélection : chacune renvoie un masque booléen sur les partants.

Les colonnes utilisées sont calculées par `esperances()` (backtest et live partagent le même code).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from . import probas


def esperances(
    df: pd.DataFrame,
    p_col: str,
    suffixe: str,
    trj_g: float,
    trj_p: float,
    mise: float = 0.0,
    place: bool = True,
) -> pd.DataFrame:
    """Ajoute ev_g_<suffixe> (simple gagnant), ev_p_<suffixe> et pp_<suffixe> (probabilité de place)."""
    df = df.copy()
    ev_g = np.full(len(df), np.nan)
    ev_p = np.full(len(df), np.nan)
    pp = np.full(len(df), np.nan)
    pos = {ix: i for i, ix in enumerate(df.index)}
    for _, r in df.groupby("course_id", sort=False):
        idx = [pos[i] for i in r.index]
        p = r[p_col].to_numpy(float)
        p = p / p.sum()
        e, _ = probas.esperance_gagnant(p, r["mise_g_c"].to_numpy(float), float(r["pool_g"].iloc[0]), mise, trj_g)
        ev_g[idx] = e
        k = int(r["k_places"].iloc[0])
        if place and k > 0 and np.isfinite(r["pool_p"].iloc[0]):
            e2, p2 = probas.esperance_place(
                p, r["mise_p_c"].to_numpy(float), float(r["pool_p"].iloc[0]), k, mise, trj_p
            )
            ev_p[idx] = e2
            pp[idx] = p2
    df[f"ev_g_{suffixe}"] = ev_g
    if place:
        df[f"ev_p_{suffixe}"] = ev_p
        df[f"pp_{suffixe}"] = pp
    return df


@dataclass(frozen=True)
class Strategie:
    nom: str
    pari: str  # "G" (simple gagnant) ou "P" (simple placé)
    description: str
    selection: Callable[[pd.DataFrame], pd.Series]
    ev: str | None = None  # colonne d'espérance estimée
    optimiste: bool = False  # décide sur les pools finaux (en réel, à T-4, l'avantage peut fondre)


def _col(df: pd.DataFrame, c: str) -> pd.Series:
    return df[c] if c in df.columns else pd.Series(np.nan, index=df.index)


def _seuil(col: str, s: float, extra: Callable[[pd.DataFrame], pd.Series] | None = None):
    def f(df: pd.DataFrame) -> pd.Series:
        m = _col(df, col) >= s
        return m & extra(df) if extra else m

    return f


STRATEGIES: list[Strategie] = [
    Strategie("tous_G", "G", "Témoin : 1 € gagnant sur chaque partant (mesure le prélèvement).", lambda d: d["p_mkt"] > 0),
    Strategie("tous_P", "P", "Témoin : 1 € placé sur chaque partant.", lambda d: (d["p_mkt"] > 0) & (d["k_places"] > 0)),
    Strategie("favori_G", "G", "Favori du pool gagnant, simple gagnant.", lambda d: d["rang_mkt"] == 1),
    Strategie("favori_P", "P", "Favori du pool gagnant, simple placé.", lambda d: (d["rang_mkt"] == 1) & (d["k_places"] > 0)),
    Strategie(
        "biais_G_1.00",
        "G",
        "Marché calibré (biais favori-outsider corrigé) : EV gagnant ≥ 1,00.",
        _seuil("ev_g_cal", 1.00),
        "ev_g_cal",
    ),
    Strategie(
        "drz_P_1.05",
        "P",
        "« Dr Z » : probas du pool gagnant (calibrées, Harville escompté) vs pool placé, EV placé ≥ 1,05.",
        _seuil("ev_p_cal", 1.05),
        "ev_p_cal",
    ),
    Strategie("drz_P_1.10", "P", "Dr Z, EV placé ≥ 1,10.", _seuil("ev_p_cal", 1.10), "ev_p_cal"),
    Strategie("drz_P_1.20", "P", "Dr Z, EV placé ≥ 1,20.", _seuil("ev_p_cal", 1.20), "ev_p_cal"),
    Strategie(
        "drz_P_fav",
        "P",
        "Dr Z restreint aux favoris (recommandation de Ziemba) : EV placé ≥ 1,05 et cote ≤ 5.",
        _seuil("ev_p_cal", 1.05, lambda d: d["cote"] <= 5),
        "ev_p_cal",
    ),
    Strategie("modele_G_1.05", "G", "Modèle (marché + forme), EV gagnant ≥ 1,05.", _seuil("ev_g_mod", 1.05), "ev_g_mod"),
    Strategie("modele_G_1.15", "G", "Modèle, EV gagnant ≥ 1,15.", _seuil("ev_g_mod", 1.15), "ev_g_mod"),
    Strategie("modele_G_1.30", "G", "Modèle, EV gagnant ≥ 1,30.", _seuil("ev_g_mod", 1.30), "ev_g_mod"),
    Strategie(
        "modele_P_1.10",
        "P",
        "Modèle gagnant + Harville vs pool placé (ignore l'information du pool placé), EV ≥ 1,10.",
        _seuil("ev_p_mod", 1.10),
        "ev_p_mod",
    ),
    Strategie(
        "placemod_P_1.05",
        "P",
        "Modèle de place (pools gagnant + placé + régularité), EV placé ≥ 1,05.",
        _seuil("ev_p_pm", 1.05),
        "ev_p_pm",
    ),
    Strategie("placemod_P_1.10", "P", "Modèle de place, EV placé ≥ 1,10.", _seuil("ev_p_pm", 1.10), "ev_p_pm"),
    Strategie("placemod_P_1.20", "P", "Modèle de place, EV placé ≥ 1,20.", _seuil("ev_p_pm", 1.20), "ev_p_pm"),
    Strategie(
        "placemod_P_fav",
        "P",
        "Modèle de place restreint aux chevaux de cote ≤ 6 : EV placé ≥ 1,05.",
        _seuil("ev_p_pm", 1.05, lambda d: d["cote"] <= 6),
        "ev_p_pm",
        optimiste=True,
    ),
    Strategie(
        "placemod_P_trot",
        "P",
        "placemod_P_fav limité au trot (attelé, monté) : là où le pool placé juge mal le risque de faute.",
        _seuil("ev_p_pm", 1.05, lambda d: (d["cote"] <= 6) & d["discipline"].isin(["ATTELE", "MONTE"])),
        "ev_p_pm",
        optimiste=True,
    ),
    Strategie(
        "sp_G_1.10",
        "G",
        "Courses étrangères : cote PMU ≥ 1,10 × juste prix déduit de la cote britannique (SP final en backtest, cote en direct à T-4 en live).",
        _seuil("ev_g_sp", 1.10),
        "ev_g_sp",
        optimiste=True,
    ),
    Strategie(
        "sp_P_1.05",
        "P",
        "Courses étrangères : probabilités de la cote britannique (Harville) contre le pool placé PMU, EV ≥ 1,05.",
        _seuil("ev_p_sp", 1.05),
        "ev_p_sp",
        optimiste=True,
    ),
    Strategie(
        "matin_G_1.15",
        "G",
        "Modèle n'utilisant que la cote de référence du matin ; EV estimée sur cette cote ≥ 1,15.",
        _seuil("ev_g_matin", 1.15),
        "ev_g_matin",
    ),
    Strategie(
        "steam_G",
        "G",
        "Argent tardif : cote finale ≤ 2/3 de la cote du matin et ≤ 15.",
        lambda d: (d["cote_ref"] / d["cote"] >= 1.5) & (d["cote"] <= 15),
        optimiste=True,
    ),
]

PAR_NOM = {s.nom: s for s in STRATEGIES}
