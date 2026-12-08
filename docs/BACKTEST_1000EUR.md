# Backtest Empirique Multi-Piliers — Simulation sur 1 000 € de Capital

> Généré automatiquement par `python3 -m backtest.rapport` le 2026-12-08T23:36:24+00:00 à partir des données historiques réelles des 7 dépôts (`N_sims = 10,000`, graine `20261208`). **Aucun chiffre inventé** : les hypothèses prospectives (Sniper 2×, haircut 50 % argent tardif Turf) sont explicitement séparées des mesures historiques.

---

## 1. Synthèse Comparative — Portefeuilles sur 1 000 € (Monte Carlo 10 000 Trajectoires)

| Profil / Benchmark | 1 mois (30 j) Moyen [P5 ; P95] | 6 mois (180 j) Moyen [P5 ; P95] | 12 mois (365 j) Moyen [P5 ; P95] | P(gain > 0) 12 m | DD max Médian / P95 (12 m) | Sharpe Moyen |
|---|---:|---:|---:|---:|---:|---:|
| Repère P1 seul (1× ≤60 s, Kelly ⅛) | +17 € [−99 € ; +131 €] | +102 € [−167 € ; +406 €] | +222 € [−180 € ; +719 €] | 78,5 % | 211 € / 384 € | 0.90 |
| Repère P2 Turf seul (2 € plat, haircut 50 %) | +74 € [−210 € ; +364 €] | +447 € [−263 € ; +1178 €] | +893 € [−145 € ; +1914 €] | 92,2 % | 426 € / 814 € | 1.58 |
| **Profil A — Prudent Jour 1** (sans Turf réel) | +46 € [−102 € ; +197 €] | +294 € [−95 € ; +764 €] | +662 € [+2 € ; +1520 €] | 95,0 % | 271 € / 487 € | 1.71 |
| **Profil B — Optimal 6 Piliers** (Sniper 2× + Turf 2 € @50 %) | +159 € [−201 € ; +549 €] | +1099 € [−8 € ; +2464 €] | +2679 € [+534 € ; +5536 €] | 98,8 % | 680 € / 1253 € | 2.47 |
| Profil B Stress (Turf coupé à 30 %) | +126 € [−231 € ; +506 €] | +883 € [−174 € ; +2181 €] | +2177 € [+176 € ; +4952 €] | 96,8 % | 668 € / 1209 € | 2.16 |
| **Profil C — Croissance** (Kelly ¼ post-150 + Turf 3 €) | +267 € [−333 € ; +979 €] | +2072 € [−188 € ; +5160 €] | +4948 € [+401 € ; +9853 €] | 96,5 % | 1329 € / 2416 € | 2.36 |

> **Contraintes réalistes appliquées** : la capitalisation asymétrique (+20 % palier haut / −10 % palier bas) respecte les plafonds réels par ticket (50–60 € sports, 25–30 € props, 100–110 € milieux, **mises plates non composées 2–3 € sur le Turf PMU** pour éviter l'impact sur les pools).

### Décomposition des Gains par Pilier — Profil B Optimal (1 000 € initial)

| Pilier | Contribution Moyenne / 30 j | Contribution Moyenne / 365 j (composée) | Part du Gain Annuel |
|---|---:|---:|---:|
| `P1_Value_Sports` | +35,9 € | +857,5 € | 32,0 % |
| `P2_Turf_PMU` | +75,9 € | +901,4 € | 33,7 % |
| `P3_Props_US` | +9,3 € | +220,4 € | 8,2 % |
| `P4_Euria_Milieux` | +8,8 € | +212,2 € | 7,9 % |
| `P5_EP2_et_Derives` | +13,6 € | +298,2 € | 11,1 % |
| `P6_Freebets_Defis_BoostsCouverts` | +15,5 € | +188,9 € | 7,1 % |

---

## 2. Rejeu Historique par Pilier (Données Réelles)

### Pilier 1 — Value Betting Pré-Match ANJ (`cotes-value`, 8 064 détections brutes)

| Règle & Période | Paris | /jour | Mises | Gain Réel | ROI Réel | CLV Match (±95 %) | Attendu CLV / 30 j | Max DD |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| Jouée ≤ 60 s · Full (05/10–08/12) | 343 | 5.36 | 2849 € | +486,7 € | +17,1 % | +6,18 % ± 1,73 % (153m) | +60,9 € | 94,0 € |
| Jouée ≤ 60 s · P1 In-Sample (<20/11) | 312 | 6.93 | 2572 € | +425,7 € | +16,6 % | +6,54 % ± 1,91 % (135m) | +82,4 € | 94,0 € |
| Jouée ≤ 60 s · **OOS (≥20/11)** | 31 | 1.72 | 277 € | +61,0 € | +22,0 % | +3,53 % ± 3,06 % (18m) | +10,6 € | 44,4 € |
| Jouée ≤ 60 s · P3 Serveur VPS (≥01/12) | 18 | 2.57 | 161 € | +29,1 € | +18,1 % | +3,39 % ± 2,17 % (10m) | +14,2 € | 21,9 € |
| Ancienne ≤ 120 s · OOS (≥20/11) | 39 | 2.17 | 327 € | +92,7 € | +28,4 % | +1,85 % ± 3,24 % (23m) | +9,5 € | 36,5 € |
| Observée « Fraîche » (<60 s, ≥3 %) · OOS | 25 | 1.67 | 218 € | −86,6 € | -39,8 % | +6,23 % ± 3,90 % (17m) | +19,5 € | 87,1 € |
| Jouée ≤ 60 s · Kelly ¼ · OOS (≥20/11) | 31 | 1.72 | 549 € | +116,2 € | +21,2 % | +3,53 % ± 3,06 % (18m) | +20,9 € | 88,7 € |

**Par bookmaker (règle jouée ≤ 60 s, période complète)** : **Betclic** 43 paris (-6,6 %, CLV +8,3 %), **NetBet** 19 paris (+8,9 %, CLV +7,2 %), **PMU** 216 paris (+21,8 %, CLV +6,6 %), **Unibet** 61 paris (+22,3 %, CLV +3,8 %), **Winamax** 4 paris (+25,6 %, CLV +0,6 %).

### Pilier 2 — Turf PMU Parimutuel (`turf` Walk-Forward 2026 & Holdout Gelé 2024–25)

| Stratégie | Paris 2026 | /j | ROI 2026 | z 2026 | Ex-Top 1 % | DD Max @ 2 € | Holdout 2024–25 (31k courses) | Haircut T-2 (50 %) |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| `couple_CG_1.30` | 5,895 | 31.0 | +20,7 % | +3.21 | -11,1 % | 314 € | +15,0 % (z 3.7, 16/20m) | +7,5 % |
| `couple_CP_1.30` | 3,392 | 17.9 | +16,6 % | +3.57 | +5,4 % | 202 € | +10,0 % (z 3.2, 15/20m) | +5,0 % |
| `sp_P_1.05` | 2,781 | 20.9 | +14,5 % | +2.78 | -2,0 % | 129 € | +11,0 % (z 2.4, 14/20m) | +5,5 % |
| `sp_G_1.10` | 2,150 | 16.4 | +31,7 % | +2.68 | -8,2 % | 178 € | +21,0 % (z 1.9, 12/20m) | +10,5 % |
| `drz_P_fav` | 6,837 | 24.2 | +2,1 % | +1.86 | -0,5 % | 140 € | +2,7 % (z 2.7, 17/20m) | +1,4 % |
| `placemod_P_trot` | 3,523 | 12.5 | +4,7 % | +2.70 | +1,8 % | 61 € | +0,6 % (z 0.5, ?/20m) | +0,3 % |
| `steam_G` | 21,012 | 74.5 | -8,8 % | -5.67 | -21,0 % | 3769 € | — | -4,4 % |
| `favori_P` | 14,999 | 53.2 | -7,0 % | -10.92 | -8,9 % | 2111 € | — | -3,5 % |

> **Portefeuille Turf opérationnel retenu** (`couple_CG` > `couple_CP` > `sp_P` > `sp_G`, plafonné à 22 paris/jour et max 2/course, sans sélection sur EV extrême) : **20.0 paris/jour** (4,722 paris sur 236 jours), ROI pools finaux 2026 **+18,7 %**, ramené par le ratio OOS 2024–25 (0,66×) × haircut T-2 (0,50×) à **~+74,2 €/mois** à 2 € plats.
> Contrôle `valuebet-fr` Simple Gagnant OFFLINE (prélèvement 15,55 %) : 719 paris OOS, ROI **-2,00 %** (z = -0.28). Confirmé non rentable.

### Pilier 3 — Props Joueurs NBA/NHL & Pilier 4 — Milieux Euria Phase A

- **Props Joueurs (`cotes-value/props_papier.json`)** : **148** paris réglés vs Pinnacle (6.43/j), CLV moyenne **+3,23 %**, ROI 10 € fixe -1,53 %. Live `cotes-lab/props_us` : 16 réglés, ROI **+27,0 %** (+62,95 €).
- **Euria — Modèle Normal non calibré (piège)** : 206 matchs (1/match), 87 tombés pour 116.38 attendus, ROI **-6,52 %** (perte −384,8 € en ¼ Kelly).
- **Euria — Pinnacle 2 lignes exactes (`EV > 0`, 1/match)** : 14 matchs, 6 tombés pour 4.29 attendus, ROI **+9,68 %** (gain +61,99 €).

### Piliers 5 & 6 — Cotes Boostées (979 réglés) & Cotes-Lab

- **Cotes Boostées (`cotes-boostees`, 979 réglés)** : ROI global **-6,6 %** (305 gagnés / 322,4 attendus). Récents (`cotes-value`, 95 réglés) : **-1,28 %** (−26,25 €).
- **Par type (`cotes-boostees`)** : `combiné même match` = **+24,0 %** (160 paris) | `combiné multi-matchs` = −9,4 % (226) | `joueur` = −9,6 % (315) | `simple` = −13,2 % (173) | `score exact` = −26,9 % (105). Walk-forward `prendre` = **+13,9 %** (140 paris).
- **`cotes-lab` live (`07–08/12/2026`)** : `mutualise_pmu_turf` 59 réglés (**+20,1 %**), `props_us` 16 réglés (**+27,0 %**), `mutualise_fdj` 222 grilles (-90,0 %).

---

## 3. Matrice de Corrélation Empirique Inter-Piliers

| Pilier | P1_Value_Sports | P2_Turf_PMU | P3_Props_US | P4_Euria_Milieux |
|---|---:|---:|---:|---:|
| **P1_Value_Sports** | +1.000 (58j) | -0.019 (64j) | -0.168 (23j) | -0.228 (14j) |
| **P2_Turf_PMU** | -0.019 (64j) | +1.000 (236j) | -0.159 (23j) | -0.211 (15j) |
| **P3_Props_US** | -0.168 (23j) | -0.159 (23j) | +1.000 (22j) | +0.297 (10j) |
| **P4_Euria_Milieux** | -0.228 (14j) | -0.211 (15j) | +0.297 (10j) | +1.000 (11j) |

---

## 4. Répartition Opérationnelle des 1 000 € dès le Jour 1 & Montée en Capital

| Bookmaker ANJ | Capital Alloué | % | Rôle Principal |
|---|---:|---:|---|
| **PMU.fr (Sport + Turf)** | 350 € | 35 % | 200 € Sport (meilleur ROI historique ANJ, lent à bouger) + 150 € Turf Couplés/SP (0 limitation ANJ) |
| **Unibet.fr / ParionsSport En Ligne** | 200 € | 20 % | Value sports <= 60s + Milieux Euria + Freebets/Défis hebdo (flux LVS unique) |
| **Winamax.fr** | 200 € | 20 % | EP+2 Football (1N2), Dérivés DC/Markov, Value >= 2 sources, Boosts couverts, Grilles sur reports |
| **Betclic.fr** | 120 € | 12 % | EarlyWin +2, Milieux Euria Phase A, Value >= 10 % (ou >= 6 % sniper), SGP/Dérivés |
| **NetBet.fr** | 80 € | 8 % | Value sports <= 60s, couvertures Euria Phase A et Boosts couverts (10 € max) |
| **Réserve / FDJ PDV** | 50 € | 5 % | Rééquilibrage rapide entre comptes gagnants/perdants + Pactoles Loto Foot PDV |

### Trajectoire d'Échelle (1 000 € → 10 000 €, Profil B Optimal)

| Capital | Gain Mensuel Attendu | Sports + Milieux + EP+2 | Turf (plafonné ≤ 5 €/pari) | Promos / Freebets | Seuil Infra |
|---:|---:|---:|---:|---:|---|
| 1,000 € | +158,9 € | +67,5 € | +75,9 € | +15,5 € | Flux 100 % gratuit optimal |
| 2,000 € | +306,3 € | +135,1 € | +151,9 € | +19,4 € | PinnFeed payant (49 USD/mois) devient rentable |
| 5,000 € | +555,3 € | +337,6 € | +189,8 € | +27,9 € | PinnFeed payant (49 USD/mois) devient rentable |
| 10,000 € | +791,7 € | +574,0 € | +189,8 € | +27,9 € | PinnFeed payant (49 USD/mois) devient rentable |
