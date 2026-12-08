"""Fonctions mathématiques et statistiques sans dépendance externe pour le backtest multi-piliers."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Iterable


def parse_iso(s: str | None) -> datetime | None:
    """Parse une date ISO-8601 avec fuseau horaire (Z -> +00:00)."""
    if not s or not isinstance(s, str):
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else None


def is_finite_num(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def power_devig(odds: list[float], complete: bool = True) -> list[float] | None:
    """Retrait de marge par méthode Power (Newton-Raphson sur sum((1/o_i)^k) = 1, k in [0.2, 5.0])."""
    if not odds or len(odds) < 2:
        return None
    for o in odds:
        if not is_finite_num(o) or o <= 1.0:
            return None
    inv = [1.0 / float(o) for o in odds]
    s = sum(inv)
    if s <= 0.0:
        return None
    if abs(s - 1.0) < 1e-12:
        return inv
    if s < 1.0 and not complete:
        return inv
    if s < 1.0 and complete:
        return [x / s for x in inv]

    logs = [math.log(x) for x in inv]
    k = 1.0
    for _ in range(100):
        vals = [math.exp(k * lx) for lx in logs]
        f = sum(vals) - 1.0
        if abs(f) < 1e-12:
            break
        df = sum(v * lx for v, lx in zip(vals, logs))
        if abs(df) < 1e-15:
            break
        k_next = max(0.2, min(5.0, k - f / df))
        if abs(k_next - k) < 1e-12:
            k = k_next
            break
        k = k_next

    probs = [math.exp(k * lx) for lx in logs]
    tot = sum(probs)
    return [p / tot for p in probs] if tot > 0 else None


def shin_devig(odds: list[float]) -> list[float] | None:
    """Retrait de marge par modèle de Shin (bisection sur z in [0, 0.5])."""
    if not odds or len(odds) < 2:
        return None
    for o in odds:
        if not is_finite_num(o) or o <= 1.0:
            return None
    inv = [1.0 / float(o) for o in odds]
    s = sum(inv)
    if s <= 1.0:
        return [x / s for x in inv]

    def shin_probs(z: float) -> list[float]:
        out = []
        for q in inv:
            disc = max(0.0, z * z + 4.0 * (1.0 - z) * (q * q / s))
            out.append((math.sqrt(disc) - z) / (2.0 * (1.0 - z)))
        return out

    lo, hi = 0.0, 0.4999
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if sum(shin_probs(mid)) > 1.0:
            lo = mid
        else:
            hi = mid
    probs = shin_probs(0.5 * (lo + hi))
    tot = sum(probs)
    return [p / tot for p in probs] if tot > 0 else None


AVANTAGE_COMPTE_POINTS: tuple[tuple[float, float], ...] = (
    (3.0, 0.0018),
    (4.0, 0.0101),
    (5.0, 0.0219),
    (7.0, 0.0464),
    (10.0, 0.0815),
)


def avantage_compte(ecart: float) -> float:
    """Avantage empirique compté (fraction) selon l'écart annoncé (fraction) — barème cotes-value."""
    if not is_finite_num(ecart):
        return 0.0
    e_pct = float(ecart) * 100.0
    pts = AVANTAGE_COMPTE_POINTS
    if e_pct < pts[0][0]:
        return 0.0
    if e_pct >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= e_pct < x1:
            return y0 + (y1 - y0) * (e_pct - x0) / (x1 - x0)
    return 0.0


def kelly_sports_stake(
    bankroll: float,
    cote: float,
    ecart: float,
    n_sources: int = 1,
    fraction: float = 0.125,
    cap_pct: float = 0.05,
    min_stake_pct: float = 0.004,
) -> float:
    """Mise Kelly fractionné corrigée × sources (plafonnée et filtrée au plancher relatif)."""
    if not (is_finite_num(bankroll) and is_finite_num(cote) and is_finite_num(ecart)):
        return 0.0
    if bankroll <= 0 or cote <= 1.0:
        return 0.0
    adv = avantage_compte(float(ecart))
    if adv <= 0.0:
        return 0.0
    mult = max(1, min(3, int(n_sources or 1)))
    raw = float(bankroll) * float(fraction) * (adv / (float(cote) - 1.0)) * mult
    capped = min(raw, float(bankroll) * float(cap_pct))
    if min_stake_pct > 0 and capped < float(bankroll) * float(min_stake_pct) - 1e-9:
        return 0.0
    return round(capped, 2)


def kelly_middle_stake(
    bankroll: float,
    ev_100: float,
    milieu_100: float,
    hors_100: float,
    fraction: float = 0.25,
    max_stake_pct: float = 0.10,
    max_risk_pct: float = 0.015,
) -> float:
    """Mise Kelly binaire pour milieux (Euria Phase A : ¼ Kelly plafonné à 10 % BR et 1,5 % risque hors milieu)."""
    if not all(is_finite_num(x) for x in (bankroll, ev_100, milieu_100, hors_100)):
        return 0.0
    if bankroll <= 0:
        return 0.0
    ev = float(ev_100) / 100.0
    g = float(milieu_100) / 100.0
    perte = -float(hors_100) / 100.0
    if perte <= 0.0:
        if ev <= 0.0 and g <= 0.0:
            return 0.0
        frac = float(max_stake_pct)
    elif ev <= 0.0 or g <= 0.0:
        return 0.0
    else:
        kelly = float(fraction) * ev / (g * perte)
        frac = min(kelly, float(max_stake_pct), float(max_risk_pct) / perte)
    return round(float(bankroll) * frac, 2)


def harville_place_probs(
    win_probs: list[float],
    places: int = 3,
    lambda2: float = 0.76,
    lambda3: float = 0.62,
) -> list[float]:
    """Formule de Harville escomptée (Lo & Bacon-Shone) sans biais sur la 1ʳᵉ place.

    - 1ʳᵉ place : probabilités gagnantes exactes p_i (jamais re-exposées avant le 1ᵉʳ rang).
    - 2ᵉ place conditionnelle à i vainqueur : proportionnelle à p_j**lambda2.
    - 3ᵉ place conditionnelle à (i, j) : proportionnelle à p_k**lambda3.
    La somme des probabilités retournées vaut exactement min(places, len(win_probs)).
    """
    n = len(win_probs)
    if n == 0 or places <= 0:
        return []
    tot_p = sum(max(0.0, float(x)) for x in win_probs)
    if tot_p <= 0.0:
        return [0.0] * n
    p1 = [max(1e-12, float(x)) / tot_p for x in win_probs]
    if places == 1 or n == 1:
        return p1[:]

    w2 = [x ** lambda2 for x in p1]
    sum_w2 = sum(w2)
    out = p1[:]

    if places == 2 or n == 2:
        for i in range(n):
            denom2 = sum_w2 - w2[i]
            if denom2 <= 0:
                continue
            for j in range(n):
                if j == i:
                    continue
                out[j] += p1[i] * (w2[j] / denom2)
        return out

    w3 = [x ** lambda3 for x in p1]
    sum_w3 = sum(w3)
    for i in range(n):
        denom2 = sum_w2 - w2[i]
        if denom2 <= 0:
            continue
        for j in range(n):
            if j == i:
                continue
            p_ij = p1[i] * (w2[j] / denom2)
            out[j] += p_ij
            denom3 = sum_w3 - w3[i] - w3[j]
            if denom3 <= 0:
                continue
            for k in range(n):
                if k == i or k == j:
                    continue
                out[k] += p_ij * (w3[k] / denom3)
    return out


def is_cloture_figee(
    t_detect: str | None,
    fair_detect: float | None,
    t_close: str | None,
    fair_close: float | None,
    max_dt_s: float = 1200.0,
    tol: float = 1e-3,
) -> bool:
    """Détecte une clôture Pinnacle figée (même prix en cache Cloudflare lu < 20 min après détection)."""
    t0 = parse_iso(t_detect)
    t1 = parse_iso(t_close)
    if t0 is None or t1 is None:
        return False
    if not (is_finite_num(fair_detect) and is_finite_num(fair_close)):
        return False
    if float(fair_detect) <= 1.0 or float(fair_close) <= 1.0:
        return False
    return abs(float(fair_close) / float(fair_detect) - 1.0) < tol and (t1 - t0).total_seconds() < max_dt_s


def cluster_ci95(values_by_cluster: dict[str, list[float]]) -> tuple[float | None, float | None, int]:
    """Moyenne par grappe (match/jour) et demi-largeur de l'intervalle de confiance à 95 %."""
    means = [sum(vs) / len(vs) for vs in values_by_cluster.values() if vs]
    n = len(means)
    if n == 0:
        return None, None, 0
    avg = sum(means) / n
    if n == 1:
        return avg, None, 1
    var = sum((x - avg) ** 2 for x in means) / (n - 1)
    half = 1.96 * math.sqrt(var / n)
    return avg, half, n


def max_drawdown(equity_curve: Iterable[float]) -> tuple[float, float]:
    """Retourne (pire_baisse_eur, pire_baisse_pct) sur une courbe de capital ou PnL."""
    pts = list(equity_curve)
    if not pts:
        return 0.0, 0.0
    peak = pts[0]
    max_dd = 0.0
    max_dd_pct = 0.0
    for v in pts:
        if v > peak:
            peak = v
        dd = peak - v
        if dd > max_dd:
            max_dd = dd
            if peak > 0:
                max_dd_pct = max(max_dd_pct, dd / peak)
    return round(max_dd, 2), round(max_dd_pct, 4)


def sharpe_annualized(daily_returns: list[float], periods_per_year: float = 365.0) -> float:
    """Ratio de Sharpe annualisé sur rendements journaliers (taux sans risque = 0)."""
    n = len(daily_returns)
    if n < 2:
        return 0.0
    mu = sum(daily_returns) / n
    var = sum((r - mu) ** 2 for r in daily_returns) / (n - 1)
    sd = math.sqrt(var)
    if sd <= 1e-12:
        return 0.0
    return round((mu / sd) * math.sqrt(periods_per_year), 3)


def quantile(xs: list[float], q: float) -> float:
    """Quantile par interpolation linéaire (q in [0, 1])."""
    if not xs:
        return 0.0
    s = sorted(xs)
    if len(s) == 1:
        return float(s[0])
    pos = max(0.0, min(1.0, float(q))) * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(len(s) - 1, lo + 1)
    frac = pos - lo
    return float(s[lo] + (s[hi] - s[lo]) * frac)


def pearson_corr(xs: list[float], ys: list[float]) -> float | None:
    """Corrélation de Pearson entre deux séries de même longueur."""
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = sum((x - mx) ** 2 for x in xs)
    dy = sum((y - my) ** 2 for y in ys)
    denom = math.sqrt(dx * dy)
    if denom <= 1e-12:
        return 0.0
    return round(num / denom, 4)
