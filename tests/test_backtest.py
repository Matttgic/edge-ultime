"""Suite de tests unitaires et d'intégrité pour le moteur de backtest edge-ultime."""
from __future__ import annotations

import json
import math
from pathlib import Path

from backtest.math_utils import (
    avantage_compte,
    cluster_ci95,
    harville_place_probs,
    is_cloture_figee,
    kelly_middle_stake,
    kelly_sports_stake,
    max_drawdown,
    power_devig,
    shin_devig,
)

RESULTS_PATH = Path(__file__).resolve().parent.parent / "results" / "backtest_1000eur.json"


def test_power_and_shin_devig_sum_and_flb() -> None:
    # Favori 1.35 vs outsider 3.50 (overround ~1.026)
    odds = [1.35, 3.50]
    p_pow = power_devig(odds)
    p_shin = shin_devig(odds)
    assert p_pow is not None and p_shin is not None
    assert abs(sum(p_pow) - 1.0) < 1e-9
    assert abs(sum(p_shin) - 1.0) < 1e-9
    # Power et Shin corrigent le biais favori-outsider par rapport au multiplicatif naïf
    inv_sum = sum(1.0 / o for o in odds)
    p_mult_fav = (1.0 / odds[0]) / inv_sum
    assert p_pow[0] > p_mult_fav
    assert p_shin[0] > p_mult_fav

    # 3 issues 1N2
    p_3 = power_devig([1.95, 3.40, 4.20])
    assert p_3 is not None
    assert abs(sum(p_3) - 1.0) < 1e-9


def test_avantage_compte_interpolation_and_bounds() -> None:
    assert avantage_compte(0.029) == 0.0
    assert abs(avantage_compte(0.03) - 0.0018) < 1e-9
    assert abs(avantage_compte(0.04) - 0.0101) < 1e-9
    assert abs(avantage_compte(0.06) - 0.03415) < 1e-9  # milieu entre 5% (0.0219) et 7% (0.0464)
    assert abs(avantage_compte(0.10) - 0.0815) < 1e-9
    assert abs(avantage_compte(0.25) - 0.0815) < 1e-9


def test_kelly_sports_stake_caps_and_floor() -> None:
    # Sous le plancher de 4 € pour 1 000 € (ex: écart 4%, cote 2.0 -> 1000 * 0.125 * 0.0101 / 1.0 = 1.26 €)
    assert kelly_sports_stake(1000.0, 2.0, 0.04, n_sources=1) == 0.0
    # À 3 sources : 1.26 * 3 = 3.79 € < 4.00 € -> toujours filtré
    assert kelly_sports_stake(1000.0, 2.0, 0.04, n_sources=3) == 0.0
    # Écart 7%, cote 2.0 -> 1000 * 0.125 * 0.0464 = 5.80 €
    assert abs(kelly_sports_stake(1000.0, 2.0, 0.07, n_sources=1) - 5.80) < 1e-9
    # Multiplicateur sources plafonné à 3 (n_sources=5 == n_sources=3)
    assert (
        kelly_sports_stake(1000.0, 2.0, 0.07, n_sources=5)
        == kelly_sports_stake(1000.0, 2.0, 0.07, n_sources=3)
        == 17.40
    )
    # Plafond strict de 5 % de la bankroll (50 € pour 1 000 €)
    assert kelly_sports_stake(1000.0, 1.10, 0.15, n_sources=3) == 50.0


def test_kelly_middle_stake_dual_cap_and_freeroll() -> None:
    # EV négative ou nulle -> 0
    assert kelly_middle_stake(1000.0, -0.5, 50.0, -10.0) == 0.0
    # Milieu garanti (freeroll, hors_100 >= 0) -> plafond 10 % = 100 €
    assert kelly_middle_stake(1000.0, 3.0, 40.0, 0.5) == 100.0
    # Plafond risque hors milieu à 1,5 % (= 15 € sur 1 000 €) : perte = 15 %, donc mise <= 100 € ;
    # si perte = 20 %, mise max par risque = 15 / 0.20 = 75 €
    st = kelly_middle_stake(1000.0, 8.0, 60.0, -20.0)
    assert st <= 75.0 + 1e-9
    assert st * 0.20 <= 15.0 + 1e-6


def test_harville_place_probs_fixes_first_place_bias() -> None:
    win_probs = [0.45, 0.25, 0.15, 0.10, 0.05]
    place3 = harville_place_probs(win_probs, places=3, lambda2=0.76, lambda3=0.62)
    place2 = harville_place_probs(win_probs, places=2, lambda2=0.76, lambda3=0.62)
    place1 = harville_place_probs(win_probs, places=1)
    assert len(place3) == len(win_probs)
    # Somme exacte égale au nombre de places payées
    assert abs(sum(place3) - 3.0) < 1e-9
    assert abs(sum(place2) - 2.0) < 1e-9
    assert abs(sum(place1) - 1.0) < 1e-9
    # Aucune distorsion sur la 1re place !
    for a, b in zip(place1, win_probs):
        assert abs(a - b) < 1e-9
    # Monotonicité stricte et bornes [0, 1]
    assert all(0.0 < p < 1.0 for p in place3)
    assert place3 == sorted(place3, reverse=True)


def test_cloture_figee_boundaries() -> None:
    t0 = "2026-12-07T10:00:00+00:00"
    t_5min = "2026-12-07T10:05:00+00:00"
    t_25min = "2026-12-07T10:25:00+00:00"
    # Même prix < 20 min -> figée
    assert is_cloture_figee(t0, 2.000, t_5min, 2.001) is True
    # Prix changé >= 0.1% < 20 min -> valide (non figée)
    assert is_cloture_figee(t0, 2.000, t_5min, 1.980) is False
    # Même prix >= 20 min -> valide (marché réellement stable)
    assert is_cloture_figee(t0, 2.000, t_25min, 2.000) is False


def test_max_drawdown_and_cluster_ci95() -> None:
    dd_eur, dd_pct = max_drawdown([1000.0, 1200.0, 900.0, 1100.0, 960.0])
    assert dd_eur == 300.0
    assert abs(dd_pct - 0.25) < 1e-9

    mean, half, n = cluster_ci95({"m1": [0.04, 0.06], "m2": [0.01], "m3": [0.04]})
    # Grappe m1 moyenne 0.05, m2 0.01, m3 0.04 -> moyenne globale (0.05+0.01+0.04)/3 = 0.03333
    assert n == 3
    assert mean is not None and abs(mean - (0.10 / 3.0)) < 1e-9
    assert half is not None and half > 0.0


def test_backtest_1000eur_json_integrity() -> None:
    assert RESULTS_PATH.is_file(), "results/backtest_1000eur.json manquant : lancer python3 -m backtest.rapport"
    doc = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))

    # Vérifier absence de NaN/Inf dans tout le JSON et présence des piliers réels
    def walk_numbers(obj):
        if isinstance(obj, float):
            assert math.isfinite(obj), f"Nombre non fini détecté: {obj}"
        elif isinstance(obj, dict):
            for v in obj.values():
                walk_numbers(v)
        elif isinstance(obj, list):
            for v in obj:
                walk_numbers(v)

    walk_numbers(doc)
    assert doc["capital_initial_eur"] == 1000.0
    p1 = doc["piliers"]["P1_value_sports"]
    assert p1["nb_brut_total"] >= 8000
    assert p1["jouee_60s_kelly_1_8"]["oos_post_20_11"]["n"] > 0
    assert doc["piliers"]["P2_turf_pmu"]["strategies"]["couple_CG_1.30"]["n_paris_2026"] > 5000
    assert doc["piliers"]["P3_props_us"]["cotes_value_props_papier"]["n_regles"] > 100
    assert doc["piliers"]["P4_euria_milieux"]["pinnacle_exact_ev_pos_upm"]["n_matchs"] >= 10

    sims = doc["portefeuille_1000eur"]["simulations_1000eur"]
    for pname, pdata in sims.items():
        for hkey, h in pdata["horizons"].items():
            assert h["p5_eur"] <= h["p25_eur"] <= h["gain_median_eur"] <= h["p75_eur"] <= h["p95_eur"], f"Quantiles incohérents pour {pname}/{hkey}"
            assert 0.0 <= h["proba_positif"] <= 1.0
            assert h["dd_max_median_eur"] <= h["dd_max_p95_eur"]
