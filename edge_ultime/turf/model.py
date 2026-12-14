"""Logit conditionnel (modèle « Benter ») : P(i gagne) = exp(x_i·β) / Σ_j exp(x_j·β) dans chaque course.

Avec la seule variable log(p_marché), il se réduit à la calibration « puissance » du marché.
Avec les variables de forme, il mesure ce que le marché sous-estime ou surestime.
Optimisation par Newton avec pénalité L2, en numpy pur.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


L2_DEFAUT = 20.0  # pénalité sur variables standardisées : limite le surapprentissage


def _segments(codes: np.ndarray) -> np.ndarray:
    """Indices de début de chaque course (lignes triées par course)."""
    return np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]])


def _softmax_par_course(u: np.ndarray, starts: np.ndarray, sizes: np.ndarray) -> np.ndarray:
    m = np.maximum.reduceat(u, starts)
    e = np.exp(u - np.repeat(m, sizes))
    s = np.add.reduceat(e, starts)
    return e / np.repeat(s, sizes)


@dataclass
class LogitConditionnel:
    features: list[str]
    l2: float = L2_DEFAUT
    beta: np.ndarray | None = None
    mu: np.ndarray | None = None
    sd: np.ndarray | None = None
    historique: list[float] = field(default_factory=list)

    def _x(self, df: pd.DataFrame) -> np.ndarray:
        x = df[self.features].to_numpy(dtype=float)
        x = np.nan_to_num(x, nan=0.0)
        return (x - self.mu) / self.sd

    def fit(self, df: pd.DataFrame, cible: str = "gagnant", iters: int = 25) -> "LogitConditionnel":
        df = df.sort_values("course_id", kind="stable")
        # garder les courses avec exactement un gagnant identifié
        nwin = df.groupby("course_id")[cible].transform("sum")
        df = df[nwin == 1]
        raw = np.nan_to_num(df[self.features].to_numpy(dtype=float), nan=0.0)
        self.mu = raw.mean(axis=0)
        self.sd = raw.std(axis=0)
        self.sd[self.sd < 1e-9] = 1.0
        x = (raw - self.mu) / self.sd
        y = df[cible].to_numpy(dtype=float)
        codes = pd.factorize(df["course_id"])[0]
        starts = _segments(codes)
        sizes = np.diff(np.r_[starts, len(codes)])
        nf = x.shape[1]
        beta = np.zeros(nf)
        if "lp_mkt" in self.features:
            beta[self.features.index("lp_mkt")] = 1.0 * self.sd[self.features.index("lp_mkt")]
        n_races = len(starts)
        self.historique = []
        for _ in range(iters):
            u = x @ beta
            p = _softmax_par_course(u, starts, sizes)
            ll = (np.log(np.clip(p[y == 1], 1e-300, None))).sum() - 0.5 * self.l2 * beta @ beta
            self.historique.append(ll / n_races)
            grad = x.T @ (y - p) - self.l2 * beta
            m = np.add.reduceat(x * p[:, None], starts)
            hess = (x * p[:, None]).T @ x - m.T @ m + self.l2 * np.eye(nf)
            step = np.linalg.solve(hess, grad)
            # recherche linéaire simple
            t = 1.0
            for _ in range(10):
                nb = beta + t * step
                pn = _softmax_par_course(x @ nb, starts, sizes)
                lln = (np.log(np.clip(pn[y == 1], 1e-300, None))).sum() - 0.5 * self.l2 * nb @ nb
                if lln >= ll - 1e-9:
                    break
                t /= 2
            beta = nb
            if np.abs(t * step).max() < 1e-6:
                break
        self.beta = beta
        return self

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """Probabilité de victoire par partant (normalisée dans chaque course)."""
        u = self._x(df) @ self.beta
        u = pd.Series(u, index=df.index)
        m = u.groupby(df["course_id"]).transform("max")
        e = np.exp(u - m)
        return e / e.groupby(df["course_id"]).transform("sum")

    def coefficients(self) -> pd.Series:
        """Coefficients sur l'échelle d'origine des variables."""
        return pd.Series(self.beta / self.sd, index=self.features)


def log_vraisemblance(p: pd.Series, gagnant: pd.Series) -> float:
    """Log-vraisemblance moyenne par course des vainqueurs."""
    return float(np.log(p[gagnant.astype(bool)].clip(lower=1e-12)).mean())


@dataclass
class LogitBinaire:
    """Régression logistique (Newton + L2) : probabilité d'être placé."""

    features: list[str]
    l2: float = L2_DEFAUT
    beta: np.ndarray | None = None
    mu: np.ndarray | None = None
    sd: np.ndarray | None = None

    def _x(self, df: pd.DataFrame) -> np.ndarray:
        x = np.nan_to_num(df[self.features].to_numpy(dtype=float), nan=0.0)
        return np.c_[np.ones(len(x)), (x - self.mu) / self.sd]

    def fit(self, df: pd.DataFrame, cible: str = "place", iters: int = 30) -> "LogitBinaire":
        raw = np.nan_to_num(df[self.features].to_numpy(dtype=float), nan=0.0)
        self.mu, self.sd = raw.mean(axis=0), raw.std(axis=0)
        self.sd[self.sd < 1e-9] = 1.0
        x = self._x(df)
        y = df[cible].to_numpy(dtype=float)
        beta = np.zeros(x.shape[1])
        reg = self.l2 * np.eye(x.shape[1])
        reg[0, 0] = 0.0
        for _ in range(iters):
            p = 1 / (1 + np.exp(-(x @ beta)))
            grad = x.T @ (y - p) - reg @ beta
            hess = (x * (p * (1 - p))[:, None]).T @ x + reg
            step = np.linalg.solve(hess, grad)
            beta = beta + step
            if np.abs(step).max() < 1e-7:
                break
        self.beta = beta
        return self

    def predict(self, df: pd.DataFrame) -> pd.Series:
        return pd.Series(1 / (1 + np.exp(-(self._x(df) @ self.beta))), index=df.index)

    def coefficients(self) -> pd.Series:
        return pd.Series(np.r_[self.beta[0], self.beta[1:] / self.sd], index=["constante"] + self.features)
