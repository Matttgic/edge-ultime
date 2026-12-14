"""Backtest « walk-forward » : chaque mois est prédit avec un modèle entraîné sur les mois précédents.

Règlement aux rapports définitifs réels (pari mutuel : on est payé à la cote finale).
Option `mise` (en €) : simule l'effet de notre propre mise sur le rapport.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import features as ft
from . import probas
from .dataset import estimer_trj
from .model import L2_DEFAUT, LogitBinaire, LogitConditionnel, log_vraisemblance
from .strategies import STRATEGIES, Strategie, esperances

log = logging.getLogger("turf.backtest")


def _logloss(p: pd.Series, y: pd.Series) -> float:
    p = p.clip(1e-4, 1 - 1e-4)
    return float((y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def preparer_variables(df: pd.DataFrame, mise: float = 0.0) -> pd.DataFrame:
    """Espérances « brutes » (pools non calibrés, Harville escompté) puis variables du modèle."""
    df = esperances(df, "p_mkt", "brut", probas.TRJ_GAGNANT, probas.TRJ_PLACE, mise)
    return ft.construire(df)


def ev_place_modele(df: pd.DataFrame, pp: pd.Series) -> pd.Series:
    """EV placé = P(placé) du modèle × rapport moyen attendu si placé (structure des pools)."""
    cond = df["ev_p_brut"] / df["pp_brut"].where(df["pp_brut"] > 0)
    return (pp * cond).where(df["k_places"] > 0)


@dataclass
class ResultatWF:
    predictions: pd.DataFrame
    mois: list[str]
    params: dict = field(default_factory=dict)
    vraisemblance: pd.DataFrame | None = None
    coefficients: pd.Series | None = None
    coefficients_place: pd.Series | None = None


def walk_forward(df: pd.DataFrame, warmup: int = 3, mise: float = 0.0, l2: float = L2_DEFAUT) -> ResultatWF:
    df = preparer_variables(df, mise)
    months = sorted(df["mois"].unique())
    parts, ll_rows = [], []
    params: dict = {}
    mod = mod_p = None
    for i, m in enumerate(months):
        if i < warmup:
            continue
        train = df[df["mois"] < m]
        test = df[df["mois"] == m].copy()
        trj_g, trj_p = estimer_trj(train)
        alpha = probas.ajuster_alpha(train["p_mkt"], train["gagnant"], train["course_id"])
        test["p_cal"] = probas.puissance(test["p_mkt"], test["course_id"], alpha)
        mod = LogitConditionnel(ft.FEATURES, l2=l2).fit(train)
        test["p_mod"] = mod.predict(test)
        mod_m = LogitConditionnel(ft.FEATURES_MATIN, l2=l2).fit(train)
        test["p_matin"] = mod_m.predict(test)
        mod_p = LogitBinaire(ft.FEATURES_PLACE, l2=l2).fit(train[train["k_places"] > 0])
        test["pp_pm"] = mod_p.predict(test).where(test["k_places"] > 0)
        test["ev_p_pm"] = ev_place_modele(test, test["pp_pm"])
        test = esperances(test, "p_cal", "cal", trj_g, trj_p, mise)
        test = esperances(test, "p_mod", "mod", trj_g, trj_p, mise)
        test["ev_g_matin"] = test["p_matin"] * test["cote_ref"]
        parts.append(test)
        params[m] = {"alpha": round(alpha, 4), "trj_g": round(trj_g, 4), "trj_p": round(trj_p, 4), "n_train": len(train)}
        ll_rows.append(
            {
                "mois": m,
                "courses": test["course_id"].nunique(),
                "marche": log_vraisemblance(test["p_mkt"], test["gagnant"]),
                "marche_calibre": log_vraisemblance(test["p_cal"], test["gagnant"]),
                "modele": log_vraisemblance(test["p_mod"], test["gagnant"]),
                "cote_matin": log_vraisemblance(test["p_ref"], test["gagnant"]),
                "modele_matin": log_vraisemblance(test["p_matin"], test["gagnant"]),
                "place_harville": _logloss(test.loc[test["k_places"] > 0, "pp_brut"], test.loc[test["k_places"] > 0, "place"]),
                "place_pool": _logloss(
                    (np.exp(test.loc[test["k_places"] > 0, "lq_place"])), test.loc[test["k_places"] > 0, "place"]
                ),
                "place_modele": _logloss(test.loc[test["k_places"] > 0, "pp_pm"], test.loc[test["k_places"] > 0, "place"]),
            }
        )
        log.info("%s : α=%.3f trj_g=%.3f trj_p=%.3f (%d partants test)", m, alpha, trj_g, trj_p, len(test))
    if not parts:
        raise ValueError(f"Pas assez de mois ({len(months)}) pour un warm-up de {warmup}.")
    return ResultatWF(
        predictions=pd.concat(parts, ignore_index=True),
        mois=months[warmup:],
        params=params,
        vraisemblance=pd.DataFrame(ll_rows),
        coefficients=mod.coefficients() if mod is not None else None,
        coefficients_place=mod_p.coefficients() if mod_p is not None else None,
    )


def regler(df: pd.DataFrame, pari: str, mise: float = 0.0, trj_p: float = probas.TRJ_PLACE) -> pd.Series:
    """Retour pour 1 € misé, avec l'effet (approximatif) de notre mise sur le rapport."""
    if pari == "G":
        div = df["div_g"].fillna(0.0)
        if mise <= 0:
            return div
        s = df["mise_g_c"]
        adj = div * (df["pool_g"] + mise) / df["pool_g"] * s / (s + mise)
        return adj.where(div > 0, 0.0).clip(lower=0)
    div = df["div_p"].fillna(0.0)
    if mise <= 0:
        return div
    s = df["mise_p_c"]
    placed_sum = df["_somme_places"]
    num = trj_p * (df["pool_p"] + mise) - placed_sum - mise
    den = (trj_p * df["pool_p"] - placed_sum).where(lambda x: x > 0)
    adj = 1 + (div - 1) * (num / den) * s / (s + mise)
    adj = adj.fillna(div).clip(lower=probas.RAPPORT_MIN)
    return adj.where(div > 0, 0.0)


def executer(pred: pd.DataFrame, strategies: list[Strategie] | None = None, mise: float = 0.0) -> pd.DataFrame:
    strategies = strategies or STRATEGIES
    pred = pred.copy()
    pred["_somme_places"] = pred["mise_p_c"].where(pred["div_p"] > 0, 0.0).groupby(pred["course_id"]).transform("sum")
    out = []
    for s in strategies:
        try:
            m = s.selection(pred).fillna(False).astype(bool)
        except KeyError:
            continue
        if s.pari == "P":
            m &= pred["k_places"] > 0
        sel = pred[m]
        if sel.empty:
            continue
        retour = regler(sel, s.pari, mise)
        out.append(
            pd.DataFrame(
                {
                    "strategie": s.nom,
                    "pari": s.pari,
                    "date": sel["date"].to_numpy(),
                    "mois": sel["mois"].to_numpy(),
                    "course_id": sel["course_id"].to_numpy(),
                    "num": sel["num"].to_numpy(),
                    "nom": sel["nom"].to_numpy(),
                    "discipline": sel["discipline"].to_numpy(),
                    "cote": sel["cote"].to_numpy(),
                    "ev": sel[s.ev].to_numpy() if s.ev else np.nan,
                    "retour": retour.to_numpy(),
                }
            )
        )
    if not out:
        return pd.DataFrame()
    bets = pd.concat(out, ignore_index=True)
    bets["gain"] = bets["retour"] - 1.0
    return bets


def _drawdown(gains: pd.Series) -> float:
    cum = gains.cumsum()
    return float((cum.cummax() - cum).max()) if len(cum) else 0.0


def bilan(bets: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for nom, b in bets.groupby("strategie", sort=False):
        b = b.sort_values(["date", "course_id"])
        n = len(b)
        g = b["gain"]
        half = b["date"].iloc[n // 2] if n else None
        first, second = b[b["date"] < half], b[b["date"] >= half]
        par_mois = b.groupby("mois")["gain"].sum()
        se = g.std(ddof=1) / np.sqrt(n) if n > 1 else np.nan
        rows.append(
            {
                "strategie": nom,
                "pari": b["pari"].iloc[0],
                "paris": n,
                "paris_par_jour": round(n / max(b["date"].nunique(), 1), 1),
                "reussite": round(float((b["retour"] > 0).mean()), 3),
                "rapport_moyen": round(float(b.loc[b["retour"] > 0, "retour"].mean()), 2) if (b["retour"] > 0).any() else np.nan,
                "profit": round(float(g.sum()), 1),
                "roi": round(float(g.mean()), 4),
                "ic95": round(float(1.96 * se), 4) if np.isfinite(se) else np.nan,
                "z": round(float(g.mean() / se), 2) if se and np.isfinite(se) and se > 0 else np.nan,
                "roi_1re_moitie": round(float(first["gain"].mean()), 4) if len(first) else np.nan,
                "roi_2e_moitie": round(float(second["gain"].mean()), 4) if len(second) else np.nan,
                "mois_positifs": f"{int((par_mois > 0).sum())}/{len(par_mois)}",
                "drawdown_max": round(_drawdown(g), 1),
                "ev_moyenne": round(float(b["ev"].mean()), 3) if b["ev"].notna().any() else np.nan,
            }
        )
    return pd.DataFrame(rows)


TRANCHES = [1, 2, 3, 4, 6, 8, 11, 16, 21, 31, 51, 1000]


def roi_par_cote(df: pd.DataFrame) -> pd.DataFrame:
    """ROI en misant 1 € sur tous les partants d'une tranche de cote finale (biais favori-outsider)."""
    d = df[df["cote"].notna()].copy()
    d["tranche"] = pd.cut(d["cote"], TRANCHES, right=False)
    d["k_ok"] = d["k_places"] > 0
    g = d.groupby("tranche", observed=True)
    out = pd.DataFrame(
        {
            "partants": g.size(),
            "p_marche_moy": g["p_mkt"].mean().round(4),
            "victoires_obs": g["gagnant"].mean().round(4),
            "roi_gagnant": (g["div_g"].mean() - 1).round(4),
            "place_obs": g["place"].mean().round(4),
            "roi_place": d[d["k_ok"]].groupby("tranche", observed=True)["div_p"].mean().sub(1).round(4),
        }
    )
    out.index = out.index.astype(str)
    return out
