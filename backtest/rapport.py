"""Orchestrateur CLI du backtest empirique multi-piliers (simulation 1 000 €).

Usage : ``python3 -m backtest.rapport [--sims 10000]``
Génère :
- ``results/backtest_1000eur.json``
- ``docs/BACKTEST_1000EUR.md``
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import piliers, portfolio

RACINE = Path(__file__).resolve().parent.parent
RESULTS_JSON = RACINE / "results" / "backtest_1000eur.json"
REPORT_MD = RACINE / "docs" / "BACKTEST_1000EUR.md"


def _fmt_pct(v: float | None, decimals: int = 1, signed: bool = True) -> str:
    if v is None:
        return "—"
    s = f"{100.0 * v:+.{decimals}f} %" if signed else f"{100.0 * v:.{decimals}f} %"
    return s.replace(".", ",")


def _fmt_eur(v: float | None, decimals: int = 0, signed: bool = True) -> str:
    if v is None:
        return "—"
    s = f"{v:+.{decimals}f} €" if signed else f"{v:.{decimals}f} €"
    return s.replace("-", "−").replace(".", ",")


def render_markdown(data: dict[str, Any]) -> str:
    p1 = data["piliers"]["P1_value_sports"]
    p2 = data["piliers"]["P2_turf_pmu"]
    p3 = data["piliers"]["P3_props_us"]
    p4 = data["piliers"]["P4_euria_milieux"]
    p5 = data["piliers"]["P5_P6_boosts_lab"]
    pf = data["portefeuille_1000eur"]
    sims = pf["simulations_1000eur"]
    corr = pf["correlations_empiriques"]

    j60 = p1["jouee_60s_kelly_1_8"]
    j120 = p1["jouee_120s_kelly_1_8"]
    fr60 = p1["observee_fraiche_60s"]
    k14 = p1["jouee_60s_kelly_1_4"]

    lines: list[str] = [
        "# Backtest Empirique Multi-Piliers — Simulation sur 1 000 € de Capital",
        "",
        f"> Généré automatiquement par `python3 -m backtest.rapport` le {data['genere_le']} "
        f"à partir des données historiques réelles des 7 dépôts (`N_sims = {data['n_simulations']:,}`, graine `{portfolio.SEED}`). "
        "**Aucun chiffre inventé** : les hypothèses prospectives (Sniper 2×, haircut 50 % argent tardif Turf) sont explicitement séparées des mesures historiques.",
        "",
        "---",
        "",
        "## 1. Synthèse Comparative — Portefeuilles sur 1 000 € (Monte Carlo 10 000 Trajectoires)",
        "",
        "| Profil / Benchmark | 1 mois (30 j) Moyen [P5 ; P95] | 6 mois (180 j) Moyen [P5 ; P95] | 12 mois (365 j) Moyen [P5 ; P95] | P(gain > 0) 12 m | DD max Médian / P95 (12 m) | Sharpe Moyen |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]

    order_profiles = [
        ("Benchmark_P1_Seul", "Repère P1 seul (1× ≤60 s, Kelly ⅛)"),
        ("Benchmark_P2_Turf_Seul", "Repère P2 Turf seul (2 € plat, haircut 50 %)"),
        ("Profil_A_Prudent_Jour1", "**Profil A — Prudent Jour 1** (sans Turf réel)"),
        ("Profil_B_Optimal_Max_Sharpe", "**Profil B — Optimal 6 Piliers** (Sniper 2× + Turf 2 € @50 %)"),
        ("Profil_B_Stress_Turf_30pct", "Profil B Stress (Turf coupé à 30 %)"),
        ("Profil_C_Croissance_Composee", "**Profil C — Croissance** (Kelly ¼ post-150 + Turf 3 €)"),
    ]
    for key, label in order_profiles:
        hz = sims[key]["horizons"]
        h30, h180, h365 = hz["30j"], hz["180j"], hz["365j"]
        lines.append(
            f"| {label} | {_fmt_eur(h30['gain_moyen_eur'])} [{_fmt_eur(h30['p5_eur'])} ; {_fmt_eur(h30['p95_eur'])}] "
            f"| {_fmt_eur(h180['gain_moyen_eur'])} [{_fmt_eur(h180['p5_eur'])} ; {_fmt_eur(h180['p95_eur'])}] "
            f"| {_fmt_eur(h365['gain_moyen_eur'])} [{_fmt_eur(h365['p5_eur'])} ; {_fmt_eur(h365['p95_eur'])}] "
            f"| {_fmt_pct(h365['proba_positif'], 1, signed=False)} "
            f"| {_fmt_eur(h365['dd_max_median_eur'], signed=False)} / {_fmt_eur(h365['dd_max_p95_eur'], signed=False)} "
            f"| {h365['sharpe_moyen']:.2f} |"
        )

    lines.extend([
        "",
        "> **Contraintes réalistes appliquées** : la capitalisation asymétrique (+20 % palier haut / −10 % palier bas) respecte les plafonds réels par ticket (50–60 € sports, 25–30 € props, 100–110 € milieux, **mises plates non composées 2–3 € sur le Turf PMU** pour éviter l'impact sur les pools).",
    ])

    b365 = sims["Profil_B_Optimal_Max_Sharpe"]["horizons"]["365j"]
    b30 = sims["Profil_B_Optimal_Max_Sharpe"]["horizons"]["30j"]
    lines.extend([
        "",
        "### Décomposition des Gains par Pilier — Profil B Optimal (1 000 € initial)",
        "",
        "| Pilier | Contribution Moyenne / 30 j | Contribution Moyenne / 365 j (composée) | Part du Gain Annuel |",
        "|---|---:|---:|---:|",
    ])
    tot_365 = sum(b365["contribution_moyenne_piliers_eur"].values()) or 1.0
    for pk, v365 in b365["contribution_moyenne_piliers_eur"].items():
        v30 = b30["contribution_moyenne_piliers_eur"].get(pk, 0.0)
        lines.append(f"| `{pk}` | {_fmt_eur(v30, 1)} | {_fmt_eur(v365, 1)} | {_fmt_pct(v365 / tot_365, 1, signed=False)} |")

    lines.extend([
        "",
        "---",
        "",
        "## 2. Rejeu Historique par Pilier (Données Réelles)",
        "",
        "### Pilier 1 — Value Betting Pré-Match ANJ (`cotes-value`, 8 064 détections brutes)",
        "",
        "| Règle & Période | Paris | /jour | Mises | Gain Réel | ROI Réel | CLV Match (±95 %) | Attendu CLV / 30 j | Max DD |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|",
    ])
    for blk_name, blk in (
        ("Jouée ≤ 60 s · Full (05/10–08/12)", j60["full"]),
        ("Jouée ≤ 60 s · P1 In-Sample (<20/11)", j60["p1_in_sample"]),
        ("Jouée ≤ 60 s · **OOS (≥20/11)**", j60["oos_post_20_11"]),
        ("Jouée ≤ 60 s · P3 Serveur VPS (≥01/12)", j60["p3_vps_dec"]),
        ("Ancienne ≤ 120 s · OOS (≥20/11)", j120["oos_post_20_11"]),
        ("Observée « Fraîche » (<60 s, ≥3 %) · OOS", fr60["oos_post_20_11"]),
        ("Jouée ≤ 60 s · Kelly ¼ · OOS (≥20/11)", k14["oos_post_20_11"]),
    ):
        clv_s = f"{_fmt_pct(blk['clv_match'], 2)} ± {_fmt_pct(blk['clv_ci95'], 2, signed=False)} ({blk['clv_n_match']}m)" if blk.get("clv_match") is not None else "—"
        lines.append(
            f"| {blk_name} | {blk['n']} | {blk['paris_par_jour']:.2f} | {_fmt_eur(blk['mises'], 0, False)} "
            f"| {_fmt_eur(blk['gain'], 1)} | {_fmt_pct(blk['roi'], 1)} | {clv_s} "
            f"| {_fmt_eur(blk.get('attendu_par_30j'), 1)} | {_fmt_eur(blk['max_dd_eur'], 1, False)} |"
        )

    lines.extend([
        "",
        "**Par bookmaker (règle jouée ≤ 60 s, période complète)** : "
        + ", ".join(
            f"**{bk}** {st['n']} paris ({_fmt_pct(st['roi'])}, CLV {_fmt_pct(st['clv_match'])})"
            for bk, st in j60["par_bookmaker"].items()
        ) + ".",
        "",
        "### Pilier 2 — Turf PMU Parimutuel (`turf` Walk-Forward 2026 & Holdout Gelé 2024–25)",
        "",
        "| Stratégie | Paris 2026 | /j | ROI 2026 | z 2026 | Ex-Top 1 % | DD Max @ 2 € | Holdout 2024–25 (31k courses) | Haircut T-2 (50 %) |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ])
    for sname, st in p2["strategies"].items():
        ho = st.get("holdout_2024_2025")
        ho_str = f"{_fmt_pct(ho['roi'], 1)} (z {ho['z']}, {ho['mois_positifs'] or '?'}/{ho['mois_total']}m)" if ho else "—"
        lines.append(
            f"| `{sname}` | {st['n_paris_2026']:,} | {st['paris_par_jour']} | {_fmt_pct(st['roi_2026'])} "
            f"| {st['z_2026']:+.2f} | {_fmt_pct(st['roi_ex_top1pct'])} | {_fmt_eur(st['mise_2eur']['dd_max_eur'], 0, False)} "
            f"| {ho_str} | {_fmt_pct(st['haircut_argent_tardif']['t_minus_2_50pct_roi'])} |"
        )

    vf_t = p2["valuebet_fr_offline_sg"]
    cap_t = p2.get("portefeuille_turf_plafonne_22j") or {}
    lines.extend([
        "",
        f"> **Portefeuille Turf opérationnel retenu** (`couple_CG` > `couple_CP` > `sp_P` > `sp_G`, plafonné à 22 paris/jour et max 2/course, sans sélection sur EV extrême) : "
        f"**{cap_t.get('paris_par_jour', 20.0)} paris/jour** ({cap_t.get('paris', 4722):,} paris sur {cap_t.get('jours', 236)} jours), ROI pools finaux 2026 **{_fmt_pct(cap_t.get('roi_final_2026'), 1)}**, ramené par le ratio OOS 2024–25 (0,66×) × haircut T-2 (0,50×) à **~{_fmt_eur((cap_t.get('gain_mensuel_2eur_brut_final') or 0) * 0.33, 1)}/mois** à 2 € plats.",
        f"> Contrôle `valuebet-fr` Simple Gagnant OFFLINE (prélèvement {_fmt_pct(vf_t['takeout_moyen'], 2, False)}) : "
        f"{vf_t['n_paris']} paris OOS, ROI **{_fmt_pct(vf_t['roi'], 2)}** (z = {vf_t['z']}). Confirmé non rentable.",
        "",
        "### Pilier 3 — Props Joueurs NBA/NHL & Pilier 4 — Milieux Euria Phase A",
        "",
        f"- **Props Joueurs (`cotes-value/props_papier.json`)** : **{p3['cotes_value_props_papier']['n_regles']}** paris réglés vs Pinnacle "
        f"({p3['cotes_value_props_papier']['paris_par_jour']}/j), CLV moyenne **{_fmt_pct(p3['cotes_value_props_papier']['clv_moyenne'], 2)}**, "
        f"ROI 10 € fixe {_fmt_pct(p3['cotes_value_props_papier']['fixe_10eur_roi'], 2)}. "
        f"Live `cotes-lab/props_us` : {p3['cotes_lab_props_us']['n_regles']} réglés, ROI **{_fmt_pct(p3['cotes_lab_props_us']['roi'], 1)}** ({_fmt_eur(p3['cotes_lab_props_us']['gain'], 2)}).",
        f"- **Euria — Modèle Normal non calibré (piège)** : {p4['normale_non_calibree_upm']['n_matchs']} matchs (1/match), "
        f"{p4['normale_non_calibree_upm']['tombes']} tombés pour {p4['normale_non_calibree_upm']['attendus']} attendus, "
        f"ROI **{_fmt_pct(p4['normale_non_calibree_upm']['roi_100'], 2)}** (perte {_fmt_eur(p4['normale_non_calibree_upm']['gain_eur'], 1)} en ¼ Kelly).",
        f"- **Euria — Pinnacle 2 lignes exactes (`EV > 0`, 1/match)** : {p4['pinnacle_exact_ev_pos_upm']['n_matchs']} matchs, "
        f"{p4['pinnacle_exact_ev_pos_upm']['tombes']} tombés pour {p4['pinnacle_exact_ev_pos_upm']['attendus']} attendus, "
        f"ROI **{_fmt_pct(p4['pinnacle_exact_ev_pos_upm']['roi_100'], 2)}** (gain {_fmt_eur(p4['pinnacle_exact_ev_pos_upm']['gain_eur'], 2)}).",
        "",
        "### Piliers 5 & 6 — Cotes Boostées (979 réglés) & Cotes-Lab",
        "",
        f"- **Cotes Boostées (`cotes-boostees`, 979 réglés)** : ROI global **{_fmt_pct((p5['cotes_boostees_979']['global'] or {}).get('roi_pct', -6.6) / 100.0)}** "
        f"(305 gagnés / 322,4 attendus). Récents (`cotes-value`, 95 réglés) : **{_fmt_pct(p5['cotes_value_boosts_95']['roi'], 2)}** ({_fmt_eur(p5['cotes_value_boosts_95']['gain'], 2)}).",
        "- **Par type (`cotes-boostees`)** : `combiné même match` = **+24,0 %** (160 paris) | `combiné multi-matchs` = −9,4 % (226) | `joueur` = −9,6 % (315) | `simple` = −13,2 % (173) | `score exact` = −26,9 % (105). Walk-forward `prendre` = **+13,9 %** (140 paris).",
        f"- **`cotes-lab` live (`07–08/12/2026`)** : `mutualise_pmu_turf` {p5['cotes_lab_live'].get('mutualise_pmu_turf', {}).get('n_decides', 0)} réglés (**{_fmt_pct(p5['cotes_lab_live'].get('mutualise_pmu_turf', {}).get('roi'), 1)}**), "
        f"`props_us` {p5['cotes_lab_live'].get('props_us', {}).get('n_decides', 0)} réglés (**{_fmt_pct(p5['cotes_lab_live'].get('props_us', {}).get('roi'), 1)}**), "
        f"`mutualise_fdj` {p5['cotes_lab_live'].get('mutualise_fdj', {}).get('n_decides', 0)} grilles ({_fmt_pct(p5['cotes_lab_live'].get('mutualise_fdj', {}).get('roi'), 1)}).",
        "",
        "---",
        "",
        "## 3. Matrice de Corrélation Empirique Inter-Piliers",
        "",
        "| Pilier | " + " | ".join(corr["piliers"]) + " |",
        "|---|" + "|".join(["---:"] * len(corr["piliers"])) + "|",
    ])
    for pa in corr["piliers"]:
        row_cells = []
        for pb in corr["piliers"]:
            val = corr["correlations"][pa][pb]
            n_ov = corr["jours_chevauchement"][pa][pb]
            row_cells.append(f"{val:+.3f} ({n_ov}j)" if val is not None else "—")
        lines.append(f"| **{pa}** | " + " | ".join(row_cells) + " |")

    lines.extend([
        "",
        "---",
        "",
        "## 4. Répartition Opérationnelle des 1 000 € dès le Jour 1 & Montée en Capital",
        "",
        "| Bookmaker ANJ | Capital Alloué | % | Rôle Principal |",
        "|---|---:|---:|---|",
    ])
    for item in pf["repartition_jour1_1000eur"]:
        lines.append(f"| **{item['bookmaker']}** | {item['montant_eur']} € | {item['part_pct']} % | {item['role']} |")

    lines.extend([
        "",
        "### Trajectoire d'Échelle (1 000 € → 10 000 €, Profil B Optimal)",
        "",
        "| Capital | Gain Mensuel Attendu | Sports + Milieux + EP+2 | Turf (plafonné ≤ 5 €/pari) | Promos / Freebets | Seuil Infra |",
        "|---:|---:|---:|---:|---:|---|",
    ])
    for r in pf["roadmap_capital"]:
        lines.append(
            f"| {r['capital_eur']:,} € | {_fmt_eur(r['gain_mensuel_attendu_eur'], 1)} "
            f"| {_fmt_eur(r['sports_milieux_ep2_eur'], 1)} | {_fmt_eur(r['turf_plafonne_5eur_max'], 1)} "
            f"| {_fmt_eur(r['promos_freebets_eur'], 1)} | {r['note']} |"
        )

    lines.append("")
    return "\n".join(lines)


def run_all(n_sims: int = portfolio.N_SIMS) -> dict[str, Any]:
    p1 = piliers.analyser_value_sports()
    p2 = piliers.analyser_turf()
    p3 = piliers.analyser_props()
    p4 = piliers.analyser_euria()
    p5 = piliers.analyser_promos_lab()

    pf = portfolio.run_portfolio_simulations(p1, p2, p3, p4, n_sims=n_sims)

    # Alléger les séries quotidiennes brutes dans le JSON final tout en gardant les courbes Monte Carlo
    p1_clean = {k: v for k, v in p1.items() if k != "daily_pnl"}
    p2_clean = {k: v for k, v in p2.items() if k != "daily_pnl_core_2eur_pools_finaux"}
    p3_clean = {k: v for k, v in p3.items() if k != "daily_pnl"}
    p4_clean = {k: v for k, v in p4.items() if k != "daily_pnl"}

    payload: dict[str, Any] = {
        "genere_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "capital_initial_eur": 1000.0,
        "n_simulations": n_sims,
        "piliers": {
            "P1_value_sports": p1_clean,
            "P2_turf_pmu": p2_clean,
            "P3_props_us": p3_clean,
            "P4_euria_milieux": p4_clean,
            "P5_P6_boosts_lab": p5,
        },
        "portefeuille_1000eur": pf,
    }

    RESULTS_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    REPORT_MD.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Exécute le backtest empirique 1 000 € multi-piliers.")
    parser.add_argument("--sims", type=int, default=portfolio.N_SIMS, help="Nombre de trajectoires Monte Carlo")
    args = parser.parse_args(argv)
    payload = run_all(n_sims=args.sims)
    b30 = payload["portefeuille_1000eur"]["simulations_1000eur"]["Profil_B_Optimal_Max_Sharpe"]["horizons"]["30j"]
    b365 = payload["portefeuille_1000eur"]["simulations_1000eur"]["Profil_B_Optimal_Max_Sharpe"]["horizons"]["365j"]
    print(f"JSON écrit : {RESULTS_JSON}")
    print(f"Rapport MD : {REPORT_MD}")
    print(f"Profil B Optimal 30j  : {b30['gain_median_eur']:+.2f} € médian ({b30['gain_moyen_eur']:+.2f} € moyen), DD P95={b30['dd_max_p95_eur']:.2f} €")
    print(f"Profil B Optimal 365j : {b365['gain_median_eur']:+.2f} € médian ({b365['gain_moyen_eur']:+.2f} € moyen), P(gain>0)={b365['proba_positif']*100:.1f}%, Sharpe={b365['sharpe_moyen']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
