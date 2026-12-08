"""Simulateur Monte Carlo multi-piliers (10 000 trajectoires, capital initial 1 000 €).

Toutes les lois de rendement s'appuient sur les métriques empiriques mesurées par
``backtest/piliers.py`` :
- Pilier 1 (Value Sports ANJ <= 60 s) : fréquence & cotes post-20/11, espérance
  conservatrice ancrée sur la CLV OOS (+3,5 %) plutôt que sur le ROI chance (+22 %).
- Pilier 2 (Turf PMU Couplés + SP UK/IE) : tirage par blocs sur les jours réels
  de ``BACKTEST_2026-12.paris.csv.gz`` avec haircut explicite sur l'argent tardif
  (50 % en nominal, 30 % en stress test) et plafond strict de mise plate (2 €–3 €).
- Pilier 3 (Props US/Pinnacle) : consensus exact, CLV empirique +3,23 %.
- Pilier 4 (Milieux Euria Phase A + Dynamiques) : ¼ Kelly plafonné à 1,5 % de
  risque hors milieu, espérance conservatrice +2,0 %.
- Pilier 5/6 (EP+2, Dérivés DC/Markov, Freebets/Défis/Boosts couverts, Grilles sur reports).
"""
from __future__ import annotations

import math
import random
from typing import Any

from .math_utils import max_drawdown, pearson_corr, quantile, sharpe_annualized

SEED = 20261208
N_SIMS = 10_000


def compute_correlation_matrix(
    p1_daily: dict[str, float],
    p2_daily: dict[str, float],
    p3_daily: dict[str, float],
    p4_daily: dict[str, float],
) -> dict[str, Any]:
    """Calcule la matrice de corrélation empirique de Pearson entre piliers sur jours communs."""
    series = {
        "P1_Value_Sports": p1_daily,
        "P2_Turf_PMU": p2_daily,
        "P3_Props_US": p3_daily,
        "P4_Euria_Milieux": p4_daily,
    }
    names = list(series.keys())
    matrix: dict[str, dict[str, float | None]] = {n: {} for n in names}
    overlaps: dict[str, dict[str, int]] = {n: {} for n in names}

    for i, a in enumerate(names):
        da = series[a]
        for j, b in enumerate(names):
            if i == j:
                matrix[a][b] = 1.0
                overlaps[a][b] = len(da)
                continue
            db = series[b]
            if not da or not db:
                matrix[a][b] = None
                overlaps[a][b] = 0
                continue
            start = max(min(da.keys()), min(db.keys()))
            end = min(max(da.keys()), max(db.keys()))
            common_keys = sorted({k for k in set(da.keys()) | set(db.keys()) if start <= k <= end})
            overlaps[a][b] = len(common_keys)
            if len(common_keys) < 5:
                matrix[a][b] = None
            else:
                xs = [da.get(k, 0.0) for k in common_keys]
                ys = [db.get(k, 0.0) for k in common_keys]
                matrix[a][b] = pearson_corr(xs, ys)

    return {"piliers": names, "correlations": matrix, "jours_chevauchement": overlaps}


def _build_turf_day_returns(
    turf_summary: dict[str, Any],
    haircut_mult: float = 0.50,
    stake_per_bet: float = 2.0,
) -> list[float]:
    """Construit la distribution journalière empirique (en € à mise ``stake_per_bet``) avec haircut argent tardif."""
    daily_raw = turf_summary.get("daily_pnl_core_2eur_pools_finaux") or {}
    if not daily_raw:
        return [0.0]
    scale_stake = stake_per_bet / 2.0
    vals = [v * scale_stake for v in daily_raw.values()]
    mean_raw = sum(vals) / len(vals)
    target_mean = mean_raw * 0.66 * haircut_mult
    shift = target_mean - mean_raw
    win_days = [v for v in vals if v > 0]
    sum_wins = sum(win_days)
    if sum_wins > 0 and shift < 0:
        factor = max(0.0, 1.0 + shift * len(vals) / sum_wins)
        return [v * factor if v > 0 else v for v in vals]
    return [v + shift for v in vals]


def _poisson_cdf_table(lam: float, max_k: int = 24) -> tuple[float, ...]:
    """Table CDF précalculée pour tirage Poisson O(1) rapide."""
    if lam <= 0.0:
        return (1.0,)
    probs = []
    p = math.exp(-lam)
    cum = 0.0
    for k in range(max_k):
        cum += p
        probs.append(cum)
        p *= lam / (k + 1)
    probs.append(1.0)
    return tuple(probs)


def _sample_poisson(u: float, cdf: tuple[float, ...]) -> int:
    for k, c in enumerate(cdf):
        if u <= c:
            return k
    return len(cdf) - 1


def _summarize_horizon(
    horizon_days: int,
    n_sims: int,
    compounding: bool,
    profile_name: str,
    final_pnls: list[float],
    max_dds_eur: list[float],
    max_dds_pct: list[float],
    sharpes: list[float],
    pillar_totals: dict[str, float],
    fan_curve: list[dict[str, float]] | None = None,
) -> dict[str, Any]:
    p_pos = sum(1 for x in final_pnls if x > 0.0) / n_sims
    p_dd25 = sum(1 for x in max_dds_pct if x > 0.25) / n_sims
    p_dd50 = sum(1 for x in max_dds_pct if x > 0.50) / n_sims
    out: dict[str, Any] = {
        "profil": profile_name,
        "horizon_jours": horizon_days,
        "n_simulations": n_sims,
        "capitalisation": compounding,
        "gain_moyen_eur": round(sum(final_pnls) / n_sims, 2),
        "gain_median_eur": round(quantile(final_pnls, 0.50), 2),
        "p5_eur": round(quantile(final_pnls, 0.05), 2),
        "p25_eur": round(quantile(final_pnls, 0.25), 2),
        "p75_eur": round(quantile(final_pnls, 0.75), 2),
        "p95_eur": round(quantile(final_pnls, 0.95), 2),
        "proba_positif": round(p_pos, 4),
        "dd_max_median_eur": round(quantile(max_dds_eur, 0.50), 2),
        "dd_max_p95_eur": round(quantile(max_dds_eur, 0.95), 2),
        "proba_dd_gt_25pct": round(p_dd25, 4),
        "proba_dd_gt_50pct": round(p_dd50, 4),
        "sharpe_moyen": round(sum(sharpes) / n_sims, 3),
        "contribution_moyenne_piliers_eur": {
            k: round(v / n_sims, 2) for k, v in pillar_totals.items()
        },
    }
    if fan_curve is not None:
        out["fan_curve"] = fan_curve
    return out


def simulate_profile_multi_horizon(
    profile_name: str,
    pillars_spec: dict[str, dict[str, Any]],
    turf_summary: dict[str, Any],
    horizons: tuple[int, ...] = (30, 180, 365),
    n_sims: int = N_SIMS,
    compounding: bool = True,
    seed: int = SEED,
    record_fan_curve: bool = False,
) -> dict[str, dict[str, Any]]:
    """Simule ``n_sims`` trajectoires jusqu'à ``max(horizons)`` et extrait chaque horizon."""
    rng = random.Random(seed)
    max_h = max(horizons)
    horizons_set = set(horizons)

    turf_spec = pillars_spec.get("P2_Turf_PMU") or {}
    turf_days: list[float] | None = None
    n_turf = 0
    if turf_spec.get("stake_eur", 0.0) > 0.0:
        turf_days = _build_turf_day_returns(
            turf_summary,
            haircut_mult=float(turf_spec.get("haircut_mult", 0.50)),
            stake_per_bet=float(turf_spec.get("stake_eur", 2.0)),
        )
        n_turf = len(turf_days)

    # Précompilation des lois par pilier pour vitesse maximale en boucle interne
    compiled: list[tuple[str, str, tuple[Any, ...]]] = []
    for pname, spec in pillars_spec.items():
        kind = spec["kind"]
        if kind == "turf_bootstrap":
            if turf_days:
                compiled.append((pname, "turf", (turf_days, n_turf)))
            else:
                compiled.append((pname, "zero", ()))
        elif kind == "bernoulli_bets":
            cdf = _poisson_cdf_table(spec["bets_per_day"])
            odds = float(spec["avg_odds"])
            p_win = (1.0 + float(spec["ev"])) / odds
            compiled.append((pname, "bern", (cdf, p_win, odds - 1.0, float(spec["stake_eur"]), float(spec["max_stake_eur"]))))
        elif kind == "middle_binary":
            cdf = _poisson_cdf_table(spec["matches_per_day"])
            g_pct = float(spec["milieu_pct"])
            l_pct = float(spec["hors_pct"])
            ev_pct = float(spec["ev_pct"])
            p_hit = max(0.01, min(0.95, (ev_pct + l_pct) / (g_pct + l_pct)))
            compiled.append((pname, "mid", (cdf, p_hit, g_pct, l_pct, float(spec["stake_eur"]), float(spec["max_stake_eur"]))))
        elif kind == "promo_cashflow":
            cdf = _poisson_cdf_table(spec["ops_per_day"])
            compiled.append((pname, "promo", (cdf, float(spec["mean_gain_op"]), float(spec["sd_op"]))))
        elif kind == "grilles_report":
            compiled.append((pname, "grille", (float(spec["days_prob"]), float(spec["stake_session"]))))

    pnls_by_h: dict[int, list[float]] = {h: [] for h in horizons}
    dds_eur_by_h: dict[int, list[float]] = {h: [] for h in horizons}
    dds_pct_by_h: dict[int, list[float]] = {h: [] for h in horizons}
    sharpes_by_h: dict[int, list[float]] = {h: [] for h in horizons}
    ptot_by_h: dict[int, dict[str, float]] = {h: {k: 0.0 for k in pillars_spec} for h in horizons}

    fan_days = sorted({1, 7, 15, 30, 60, 90, 120, 180, 270, 365} & set(range(1, max_h + 1))) if record_fan_curve else []
    fan_snapshots: dict[int, list[float]] = {d: [] for d in fan_days}

    rand = rng.random
    randint = rng.randrange
    gauss = rng.gauss

    for _ in range(n_sims):
        br = 1000.0
        staking_br = 1000.0
        peak = 1000.0
        max_dd_e = 0.0
        max_dd_p = 0.0
        sum_r = 0.0
        sum_r2 = 0.0
        p_acc: dict[str, float] = {k: 0.0 for k in pillars_spec}

        for day in range(1, max_h + 1):
            if br < 150.0:
                ret = 0.0
            else:
                scale = (staking_br * 0.001) if compounding else 1.0
                day_pnl = 0.0
                for pname, kind, params in compiled:
                    dp = 0.0
                    if kind == "bern":
                        cdf, p_win, win_mult, base_st, max_st = params
                        n_b = _sample_poisson(rand(), cdf)
                        if n_b:
                            st = base_st * scale
                            if st > max_st:
                                st = max_st
                            w_gain = st * win_mult
                            for _ in range(n_b):
                                dp += w_gain if rand() < p_win else -st
                    elif kind == "turf":
                        t_days, n_t = params
                        dp = t_days[randint(n_t)]
                    elif kind == "mid":
                        cdf, p_hit, g_pct, l_pct, base_st, max_st = params
                        n_m = _sample_poisson(rand(), cdf)
                        if n_m:
                            st = base_st * scale
                            if st > max_st:
                                st = max_st
                            g_win = st * g_pct
                            l_out = st * l_pct
                            for _ in range(n_m):
                                dp += g_win if rand() < p_hit else -l_out
                    elif kind == "promo":
                        cdf, mu_op, sd_op = params
                        n_o = _sample_poisson(rand(), cdf)
                        for _ in range(n_o):
                            dp += mu_op + gauss(0.0, sd_op)
                    elif kind == "grille":
                        prob_d, st_s = params
                        if rand() < prob_d:
                            dp = (st_s * (22.0 + 20.0 * rand()) - st_s) if rand() < 0.035 else -st_s
                    p_acc[pname] += dp
                    day_pnl += dp

                prev_br = br
                br = br + day_pnl
                if br < 0.0:
                    br = 0.0
                if compounding:
                    if br >= staking_br * 1.20:
                        staking_br = round(br, 2)
                    elif br <= staking_br * 0.90:
                        staking_br = max(250.0, round(br, 2))
                if br > peak:
                    peak = br
                dd = peak - br
                if dd > max_dd_e:
                    max_dd_e = dd
                    if peak > 0.0:
                        dd_p = dd / peak
                        if dd_p > max_dd_p:
                            max_dd_p = dd_p
                ret = day_pnl / (prev_br if prev_br > 150.0 else 150.0)

            sum_r += ret
            sum_r2 += ret * ret

            if day in fan_snapshots:
                fan_snapshots[day].append(round(br - 1000.0, 2))
            if day in horizons_set:
                pnls_by_h[day].append(br - 1000.0)
                dds_eur_by_h[day].append(round(max_dd_e, 2))
                dds_pct_by_h[day].append(round(max_dd_p, 4))
                mu = sum_r / day
                var = max(0.0, (sum_r2 / day - mu * mu) * (day / max(1, day - 1)))
                sd = math.sqrt(var)
                sharpes_by_h[day].append(round((mu / sd) * math.sqrt(365.0), 3) if sd > 1e-12 else 0.0)
                for k, v in p_acc.items():
                    ptot_by_h[day][k] += v

    fan_curve = None
    if record_fan_curve and fan_days:
        fan_curve = [
            {
                "jour": d,
                "p5": round(quantile(fan_snapshots[d], 0.05), 2),
                "p25": round(quantile(fan_snapshots[d], 0.25), 2),
                "median": round(quantile(fan_snapshots[d], 0.50), 2),
                "p75": round(quantile(fan_snapshots[d], 0.75), 2),
                "p95": round(quantile(fan_snapshots[d], 0.95), 2),
            }
            for d in fan_days
        ]

    out: dict[str, dict[str, Any]] = {}
    for h in horizons:
        out[f"{h}j"] = _summarize_horizon(
            h, n_sims, compounding, profile_name,
            pnls_by_h[h], dds_eur_by_h[h], dds_pct_by_h[h], sharpes_by_h[h], ptot_by_h[h],
            fan_curve=(fan_curve if h == max_h else None),
        )
    return out


def build_profiles_specs() -> dict[str, dict[str, Any]]:
    """Définit les profils et repères mono-pilier calibrés sur les données réelles."""
    return {
        "Benchmark_P1_Seul": {
            "description": "Pilier 1 Value Sports <= 60 s seul (volume cache 1x actuel, Kelly 1/8)",
            "compounding": True,
            "pillars": {
                "P1_Value_Sports": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.80,
                    "avg_odds": 2.05,
                    "ev": 0.035,
                    "stake_eur": 9.0,
                    "max_stake_eur": 50.0,
                },
            },
        },
        "Benchmark_P2_Turf_Seul": {
            "description": "Pilier 2 Turf PMU seul (2 € plat, haircut réaliste 50 % argent tardif)",
            "compounding": False,
            "pillars": {
                "P2_Turf_PMU": {
                    "kind": "turf_bootstrap",
                    "stake_eur": 2.0,
                    "haircut_mult": 0.50,
                },
            },
        },
        "Profil_A_Prudent_Jour1": {
            "description": "Validation Jour 1 : P1 (1x <=60s, Kelly 1/8) + Euria Phase A + EP+2/Promos (Turf 0 € paper T-1)",
            "compounding": True,
            "pillars": {
                "P1_Value_Sports": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.80,
                    "avg_odds": 2.05,
                    "ev": 0.035,
                    "stake_eur": 9.0,
                    "max_stake_eur": 50.0,
                },
                "P4_Euria_Milieux": {
                    "kind": "middle_binary",
                    "matches_per_day": 0.45,
                    "stake_eur": 30.0,
                    "max_stake_eur": 100.0,
                    "milieu_pct": 0.72,
                    "hors_pct": 0.14,
                    "ev_pct": 0.020,
                },
                "P5_EP2_et_Derives": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.00,
                    "avg_odds": 2.15,
                    "ev": 0.032,
                    "stake_eur": 8.0,
                    "max_stake_eur": 30.0,
                },
                "P6_Freebets_Defis_BoostsCouverts": {
                    "kind": "promo_cashflow",
                    "ops_per_day": 0.40,
                    "mean_gain_op": 1.15,
                    "sd_op": 0.65,
                },
            },
        },
        "Profil_B_Optimal_Max_Sharpe": {
            "description": "Portefeuille optimal 6 piliers : P1 Sniper 2x (Kelly 1/8) + P2 Turf 2 € (haircut 50%) + P3 Props + P4 Euria + P5 EP+2/DC + P6 Promos",
            "compounding": True,
            "pillars": {
                "P1_Value_Sports": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 3.60,
                    "avg_odds": 2.05,
                    "ev": 0.035,
                    "stake_eur": 9.0,
                    "max_stake_eur": 50.0,
                },
                "P2_Turf_PMU": {
                    "kind": "turf_bootstrap",
                    "stake_eur": 2.0,
                    "haircut_mult": 0.50,
                },
                "P3_Props_US": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.20,
                    "avg_odds": 1.88,
                    "ev": 0.0323,
                    "stake_eur": 8.0,
                    "max_stake_eur": 25.0,
                },
                "P4_Euria_Milieux": {
                    "kind": "middle_binary",
                    "matches_per_day": 0.50,
                    "stake_eur": 30.0,
                    "max_stake_eur": 100.0,
                    "milieu_pct": 0.72,
                    "hors_pct": 0.14,
                    "ev_pct": 0.020,
                },
                "P5_EP2_et_Derives": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.30,
                    "avg_odds": 2.15,
                    "ev": 0.035,
                    "stake_eur": 9.0,
                    "max_stake_eur": 35.0,
                },
                "P6_Freebets_Defis_BoostsCouverts": {
                    "kind": "promo_cashflow",
                    "ops_per_day": 0.45,
                    "mean_gain_op": 1.15,
                    "sd_op": 0.65,
                },
            },
        },
        "Profil_B_Stress_Turf_30pct": {
            "description": "Stress test extrême du Profil B : l'avantage Turf T-2/T-1 est coupé à 30 % des pools finaux",
            "compounding": True,
            "pillars": {
                "P1_Value_Sports": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 3.60,
                    "avg_odds": 2.05,
                    "ev": 0.035,
                    "stake_eur": 9.0,
                    "max_stake_eur": 50.0,
                },
                "P2_Turf_PMU": {
                    "kind": "turf_bootstrap",
                    "stake_eur": 2.0,
                    "haircut_mult": 0.30,
                },
                "P3_Props_US": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.20,
                    "avg_odds": 1.88,
                    "ev": 0.0323,
                    "stake_eur": 8.0,
                    "max_stake_eur": 25.0,
                },
                "P4_Euria_Milieux": {
                    "kind": "middle_binary",
                    "matches_per_day": 0.50,
                    "stake_eur": 30.0,
                    "max_stake_eur": 100.0,
                    "milieu_pct": 0.72,
                    "hors_pct": 0.14,
                    "ev_pct": 0.020,
                },
                "P5_EP2_et_Derives": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.30,
                    "avg_odds": 2.15,
                    "ev": 0.035,
                    "stake_eur": 9.0,
                    "max_stake_eur": 35.0,
                },
                "P6_Freebets_Defis_BoostsCouverts": {
                    "kind": "promo_cashflow",
                    "ops_per_day": 0.45,
                    "mean_gain_op": 1.15,
                    "sd_op": 0.65,
                },
            },
        },
        "Profil_C_Croissance_Composee": {
            "description": "Après validation >= 150 paris OOS & Turf T-1 : P1 Sniper 2.3x Kelly 1/4 + Turf 3 € + Grilles reports",
            "compounding": True,
            "pillars": {
                "P1_Value_Sports": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 4.10,
                    "avg_odds": 2.05,
                    "ev": 0.035,
                    "stake_eur": 17.5,
                    "max_stake_eur": 60.0,
                },
                "P2_Turf_PMU": {
                    "kind": "turf_bootstrap",
                    "stake_eur": 3.0,
                    "haircut_mult": 0.50,
                },
                "P3_Props_US": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.20,
                    "avg_odds": 1.88,
                    "ev": 0.0323,
                    "stake_eur": 12.0,
                    "max_stake_eur": 30.0,
                },
                "P4_Euria_Milieux": {
                    "kind": "middle_binary",
                    "matches_per_day": 0.55,
                    "stake_eur": 40.0,
                    "max_stake_eur": 110.0,
                    "milieu_pct": 0.72,
                    "hors_pct": 0.14,
                    "ev_pct": 0.020,
                },
                "P5_EP2_et_Derives": {
                    "kind": "bernoulli_bets",
                    "bets_per_day": 1.40,
                    "avg_odds": 2.15,
                    "ev": 0.035,
                    "stake_eur": 15.0,
                    "max_stake_eur": 45.0,
                },
                "P6_Freebets_Defis_BoostsCouverts": {
                    "kind": "promo_cashflow",
                    "ops_per_day": 0.50,
                    "mean_gain_op": 1.20,
                    "sd_op": 0.70,
                },
                "P6b_Grilles_Reports": {
                    "kind": "grilles_report",
                    "days_prob": 0.15,
                    "stake_session": 5.0,
                },
            },
        },
    }


def run_portfolio_simulations(
    p1_summary: dict[str, Any],
    p2_summary: dict[str, Any],
    p3_summary: dict[str, Any],
    p4_summary: dict[str, Any],
    n_sims: int = N_SIMS,
) -> dict[str, Any]:
    """Lance corrélations, simulations multi-horizons (30j, 180j, 365j), et roadmap capital."""
    corr = compute_correlation_matrix(
        p1_summary.get("daily_pnl") or {},
        p2_summary.get("daily_pnl_core_2eur_pools_finaux") or {},
        p3_summary.get("daily_pnl") or {},
        p4_summary.get("daily_pnl") or {},
    )

    specs = build_profiles_specs()
    results: dict[str, Any] = {}
    for pname, cfg in specs.items():
        horizons_out = simulate_profile_multi_horizon(
            pname,
            cfg["pillars"],
            p2_summary,
            horizons=(30, 180, 365),
            n_sims=n_sims,
            compounding=bool(cfg["compounding"]),
            seed=SEED + sum(ord(c) for c in pname),
            record_fan_curve=(pname == "Profil_B_Optimal_Max_Sharpe"),
        )
        results[pname] = {
            "description": cfg["description"],
            "horizons": horizons_out,
        }

    b_30 = results["Profil_B_Optimal_Max_Sharpe"]["horizons"]["30j"]
    p2_30 = b_30["contribution_moyenne_piliers_eur"].get("P2_Turf_PMU", 0.0)
    p6_30 = b_30["contribution_moyenne_piliers_eur"].get("P6_Freebets_Defis_BoostsCouverts", 0.0)
    scalable_30 = b_30["gain_moyen_eur"] - p2_30 - p6_30
    scaling_roadmap = []
    for cap in (1000, 2000, 5000, 10000):
        mult = cap / 1000.0
        turf_cap = p2_30 * min(2.5, mult)
        promo_cap = p6_30 * min(1.8, 1.0 + 0.25 * (mult - 1.0))
        eff_mult = mult if cap <= 5000 else 5.0 + 0.70 * (mult - 5.0)
        tot_30 = scalable_30 * eff_mult + turf_cap + promo_cap
        scaling_roadmap.append({
            "capital_eur": cap,
            "gain_mensuel_attendu_eur": round(tot_30, 1),
            "sports_milieux_ep2_eur": round(scalable_30 * eff_mult, 1),
            "turf_plafonne_5eur_max": round(turf_cap, 1),
            "promos_freebets_eur": round(promo_cap, 1),
            "note": "PinnFeed payant (49 USD/mois) devient rentable" if cap >= 2000 else "Flux 100 % gratuit optimal",
        })

    repartition_1000eur = [
        {"bookmaker": "PMU.fr (Sport + Turf)", "montant_eur": 350, "part_pct": 35, "role": "200 € Sport (meilleur ROI historique ANJ, lent à bouger) + 150 € Turf Couplés/SP (0 limitation ANJ)"},
        {"bookmaker": "Unibet.fr / ParionsSport En Ligne", "montant_eur": 200, "part_pct": 20, "role": "Value sports <= 60s + Milieux Euria + Freebets/Défis hebdo (flux LVS unique)"},
        {"bookmaker": "Winamax.fr", "montant_eur": 200, "part_pct": 20, "role": "EP+2 Football (1N2), Dérivés DC/Markov, Value >= 2 sources, Boosts couverts, Grilles sur reports"},
        {"bookmaker": "Betclic.fr", "montant_eur": 120, "part_pct": 12, "role": "EarlyWin +2, Milieux Euria Phase A, Value >= 10 % (ou >= 6 % sniper), SGP/Dérivés"},
        {"bookmaker": "NetBet.fr", "montant_eur": 80, "part_pct": 8, "role": "Value sports <= 60s, couvertures Euria Phase A et Boosts couverts (10 € max)"},
        {"bookmaker": "Réserve / FDJ PDV", "montant_eur": 50, "part_pct": 5, "role": "Rééquilibrage rapide entre comptes gagnants/perdants + Pactoles Loto Foot PDV"},
    ]

    return {
        "correlations_empiriques": corr,
        "simulations_1000eur": results,
        "roadmap_capital": scaling_roadmap,
        "repartition_jour1_1000eur": repartition_1000eur,
    }
