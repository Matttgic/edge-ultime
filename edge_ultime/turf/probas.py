"""Probabilités issues des pools PMU et espérance des paris simples.

Notations (par course) :
- s_i  : mises sur le cheval i dans le pool (gagnant ou placé), en €
- T    : total du pool
- trj  : taux de retour aux joueurs (part redistribuée du pool)
- p_i  : probabilité de victoire

Simple gagnant : rapport_i ≈ trj · T / s_i.
Simple placé (k = 3 places payées si ≥ 8 partants, sinon 2) : pour un ensemble S de
chevaux placés, bénéfice B = trj·T − Σ_{j∈S} s_j, partagé en k parts égales :
rapport_i = 1 + B / (k · s_i), arrondi aux 10 centimes inférieurs, minimum 1,05.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TRJ_GAGNANT = 0.873  # médiane observée (rapports définitifs / pools internet)
TRJ_PLACE = 0.895  # estimation (rapports arrondis à 0,10 € inférieurs)
RAPPORT_MIN = 1.05
LAMBDA2 = 0.76  # Harville « escompté » (Lo & Bacon-Shone) pour la 2e place
LAMBDA3 = 0.62  # ... et pour la 3e


def places_payees(nb_partants: int) -> int:
    if nb_partants >= 8:
        return 3
    if nb_partants >= 4:
        return 2
    return 0


# --------------------------------------------------------------------------
# Mises et probabilités de marché
# --------------------------------------------------------------------------
def completer_mises(df: pd.DataFrame) -> pd.DataFrame:
    """Le PMU ne publie que les 12 plus grosses mises par pool.

    Le reliquat (total − somme publiée) est réparti entre les chevaux absents
    au prorata de 1/cote. Ajoute mise_g_c, mise_p_c (complétées) et p_mkt.
    Attend les colonnes : course_id, statut, cote, mise_g, mise_p, pool_g, pool_p.
    """
    df = df.copy()
    partant = df["statut"].eq("PARTANT")
    inv = np.where(partant, 1.0 / df["cote"].where(df["cote"] > 1, np.nan), 0.0)
    inv = pd.Series(inv, index=df.index).fillna(0.0)
    inv = inv.where(~(partant & inv.eq(0)), 1.0 / 100)  # cote absente : petit poids
    g = df["course_id"]
    for col, pool in (("mise_g", "pool_g"), ("mise_p", "pool_p")):
        known = df[col].where(partant)
        missing = partant & known.isna()
        sum_known = known.fillna(0).groupby(g).transform("sum")
        reste = (df[pool] - sum_known).clip(lower=0)
        w = inv.where(missing, 0.0)
        wsum = w.groupby(g).transform("sum").replace(0, np.nan)
        fill = (reste * w / wsum).fillna(0.0)
        # plancher : 1 € (le reliquat peut être nul à cause des arrondis)
        fill = fill.where(~missing, np.maximum(fill, 1.0))
        df[col + "_c"] = known.where(~missing, fill).where(partant)
    tot = df["mise_g_c"].groupby(g).transform("sum")
    df["p_mkt"] = df["mise_g_c"] / tot
    # repli sur les cotes si le pool est absent
    no_pool = df["p_mkt"].isna() & partant
    if no_pool.any():
        p_cote = inv.where(partant) / inv.where(partant).groupby(g).transform("sum")
        df.loc[no_pool, "p_mkt"] = p_cote[no_pool]
    return df


def puissance(p: pd.Series, groups: pd.Series, alpha: float) -> pd.Series:
    """Calibration « favori-outsider » : p_i^α normalisé dans la course."""
    q = p.clip(lower=1e-6) ** alpha
    return q / q.groupby(groups).transform("sum")


def ajuster_alpha(p: pd.Series, gagnant: pd.Series, groups: pd.Series) -> float:
    """α maximisant la vraisemblance des vainqueurs (recherche par section dorée)."""
    lp = np.log(p.clip(lower=1e-6).to_numpy())
    y = gagnant.to_numpy().astype(bool)
    codes, _ = pd.factorize(groups)

    def nll(a: float) -> float:
        u = a * lp
        m = np.zeros(codes.max() + 1)
        np.maximum.at(m, codes, u)
        e = np.exp(u - m[codes])
        s = np.bincount(codes, weights=e)
        return -(u[y] - m[codes[y]] - np.log(s[codes[y]])).sum()

    lo, hi = 0.5, 2.0
    phi = (np.sqrt(5) - 1) / 2
    for _ in range(60):
        a, b = hi - phi * (hi - lo), lo + phi * (hi - lo)
        if nll(a) < nll(b):
            hi = b
        else:
            lo = a
    return (lo + hi) / 2


# --------------------------------------------------------------------------
# Harville escompté : probabilités d'arrivée dans les k premiers (vectorisé)
# --------------------------------------------------------------------------
def _norm(p) -> np.ndarray:
    p = np.clip(np.asarray(p, float), 1e-9, None)
    return p / p.sum()


def probas_ensembles(p, k: int, l2: float = LAMBDA2, l3: float = LAMBDA3) -> np.ndarray:
    """Probabilité que l'ensemble non ordonné {i, j(, l)} occupe les k premières places.

    k=2 : matrice n×n symétrique ; k=3 : tenseur n×n×n symétrique (indices distincts).
    """
    p = _norm(p)
    n = len(p)
    w2 = p**l2
    W2 = w2.sum()
    eye = np.eye(n, dtype=bool)
    a = p[:, None] * w2[None, :] / (W2 - w2[:, None])  # P(i 1er, j 2e)
    a[eye] = 0.0
    if k == 2:
        return a + a.T
    w3 = p**l3
    W3 = w3.sum()
    denom = W3 - w3[:, None, None] - w3[None, :, None]
    t = a[:, :, None] * w3[None, None, :] / np.where(denom > 0, denom, np.inf)
    ii, jj, ll = np.indices((n, n, n))
    t[(ii == jj) | (ii == ll) | (jj == ll)] = 0.0
    return (
        t
        + t.transpose(0, 2, 1)
        + t.transpose(1, 0, 2)
        + t.transpose(1, 2, 0)
        + t.transpose(2, 0, 1)
        + t.transpose(2, 1, 0)
    )


def proba_place(p, k: int, l2: float = LAMBDA2, l3: float = LAMBDA3) -> np.ndarray:
    n = len(p)
    if k <= 0 or n < 2:
        return np.zeros(n)
    k = min(k, n)
    e = probas_ensembles(p, k, l2, l3)
    return e.sum(axis=1) if k == 2 else e.sum(axis=(1, 2)) / 2


def _arrondi(r: np.ndarray) -> np.ndarray:
    return np.maximum(RAPPORT_MIN, np.floor(r * 10 + 1e-9) / 10)


def esperance_place(
    p,
    mises_p,
    total_p: float,
    k: int,
    mise: float = 0.0,
    trj: float = TRJ_PLACE,
    l2: float = LAMBDA2,
    l3: float = LAMBDA3,
) -> tuple[np.ndarray, np.ndarray]:
    """Espérance (pour 1 €) d'un simple placé sur chaque cheval, et sa probabilité de place.

    `mise` = montant que l'on ajouterait sur le cheval évalué (impact sur le pool).
    """
    n = len(p)
    if k <= 0 or n < 2:
        return np.zeros(n), np.zeros(n)
    k = min(k, n)
    s = np.clip(np.asarray(mises_p, float), 0.5, None)
    e = probas_ensembles(p, k, l2, l3)
    net = trj * (total_p + mise)
    if k == 2:
        somme = s[:, None] + s[None, :] + mise
        r = _arrondi(1 + (net - somme) / (k * (s[:, None] + mise)))
        return (e * r).sum(axis=1), e.sum(axis=1)
    somme = s[:, None, None] + s[None, :, None] + s[None, None, :] + mise
    r = _arrondi(1 + (net - somme) / (k * (s[:, None, None] + mise)))
    return (e * r).sum(axis=(1, 2)) / 2, e.sum(axis=(1, 2)) / 2


def esperance_gagnant(p: np.ndarray, mises_g: np.ndarray, total_g: float, mise: float = 0.0, trj: float = TRJ_GAGNANT):
    s = np.clip(np.asarray(mises_g, float), 0.5, None)
    rapport = np.maximum(RAPPORT_MIN, trj * (total_g + mise) / (s + mise))
    return np.asarray(p) * rapport, rapport
