# Edge Ultime — Audit 7 Dépôts, Backtest Multi-Piliers (1 000 €) & Prompt Maître

Dépôt de synthèse regroupant l'audit empirique complet des 7 projets (`cotes-value`, `valedge-fr`, `turf`, `cotes-lab`, `Euria`, `cotes-boostees`, `valuebet-fr`), un **moteur de backtest reproductible sur données réelles** (`10 000` trajectoires Monte Carlo pour `1 000 €` de capital), le catalogue des **22 pièges et bugs critiques découverts**, et le **prompt parfait** prêt à exécuter.

> **Site Interactif (GitHub Pages)** : [**https://matttgic.github.io/edge-ultime/**](https://matttgic.github.io/edge-ultime/) — Simulateur 1 000 €, 6 piliers, audit des 7 dépôts, architecture Contabo + Pushover, liste noire des 22 pièges (avec infobulles `i` détaillées) et studio du Prompt Ultime.
>
> **Livrable principal** : [**`PROMPT_ULTIME.md`**](PROMPT_ULTIME.md) — cahier des charges complet, autonome et directement copiable pour bâtir le projet unifié.
>
> **Mise en ligne Contabo (Termius en 4 commandes)** : [**`docs/GUIDE_TERMIUS_CONTABO.md`**](docs/GUIDE_TERMIUS_CONTABO.md) — code de production dans [`edge_ultime/`](edge_ultime/) + installeur auto [`serveur/installer.sh`](serveur/installer.sh).

---

## 1. Résultats Clés — Simulation sur 1 000 € de Capital (10 000 Trajectoires)

Calculés par `python3 -m backtest.rapport` directement sur les historiques réels (8 064 détections `cotes-value`, 509 321 lignes walk-forward `turf` + holdout 2024–25 sur 31k courses, 19 730 épisodes `euria_regles`, 148 `props_papier`, 979 `cotes-boostees`, 562 `cotes-lab`). Rapport complet : [`docs/BACKTEST_1000EUR.md`](docs/BACKTEST_1000EUR.md) et [`results/backtest_1000eur.json`](results/backtest_1000eur.json).

| Profil / Benchmark | 1 mois (30 j) Moyen [P5 ; P95] | 12 mois (365 j) Moyen [P5 ; P95] | Médiane 12 m | P(gain > 0) 12 m | DD max Médian / P95 | Sharpe |
|---|---:|---:|---:|---:|---:|---:|
| Repère P1 seul (1× ≤60 s, Kelly ⅛) | +17 € [−99 ; +131] | +222 € [−180 ; +719] | +195 € | 78,5 % | 211 € / 384 € | 0,90 |
| Repère P2 Turf seul (2 € plat, cap 22/j, haircut 50 %) | +74 € [−210 ; +364] | +893 € [−145 ; +1 914] | +900 € | 92,2 % | 426 € / 814 € | 1,58 |
| **Profil A — Prudent Jour 1** (sans Turf réel) | +46 € [−102 ; +197] | +662 € [+2 ; +1 520] | +601 € | 95,0 % | 271 € / 487 € | 1,71 |
| **Profil B — Optimal 6 Piliers** *(Cible Recommandée)* | **+159 € [−201 ; +549]** | **+2 679 € [+534 ; +5 536]** | **+2 484 €** | **98,8 %** | 680 € / 1 253 € | **2,47** |
| Profil B Stress (Turf coupé à 30 %) | +126 € [−231 ; +506] | +2 177 € [+176 ; +4 952] | +1 949 € | 96,8 % | 668 € / 1 209 € | 2,16 |
| **Profil C — Croissance** (Kelly ¼ post-150 + Turf 3 €) | +267 € [−333 ; +979] | +4 948 € [+401 ; +9 853] | +4 900 € | 96,5 % | 1 329 € / 2 416 € | 2,36 |

### Répartition Opérationnelle des 1 000 € dès le Jour 1

| Bookmaker ANJ | Montant | % | Piliers & Rôle |
|---|---:|---:|---|
| **PMU.fr (Sport + Turf)** | 350 € | 35 % | 200 € Sport (+21,8 % ROI historique, lent à bouger) + 150 € Turf Couplés/SP (0 limitation ANJ) |
| **Unibet.fr / ParionsSport En Ligne** | 200 € | 20 % | Value ≤ 60 s (+22,3 % ROI), Milieux Euria Phase A, Freebets/Défis hebdo |
| **Winamax.fr** | 200 € | 20 % | EP+2 Football, Dérivés DC/Markov, Value ≥ 2 sources, Boosts couverts, Grilles reports ≥ 2 000 € |
| **Betclic.fr** | 120 € | 12 % | EarlyWin +2, Milieux Euria Phase A, Value ≥ 10 % (ou ≥ 6 % sniper live) |
| **NetBet.fr** | 80 € | 8 % | Value ≤ 60 s, couvertures Euria Phase A, Boosts couverts |
| **Réserve / FDJ PDV** | 50 € | 5 % | Rééquilibrage comptes + Pactoles Loto Foot PDV ≥ 100 k€ |

---

## 2. Documentation & Structure du Dépôt

- [`site/`](site/) — Application Web statique éditoriale (publiée via `.github/workflows/pages.yml` sur GitHub Pages).
- [`PROMPT_ULTIME.md`](PROMPT_ULTIME.md) — Le prompt parfait complet, autonome et copiable pour bâtir l'architecture ultime.
- [`docs/CONTABO_ET_PUSHOVER.md`](docs/CONTABO_ET_PUSHOVER.md) — Verdict opérationnel sur le serveur Contabo US (2 services systemd) et routage Pushover à 4 niveaux.
- [`docs/BACKTEST_1000EUR.md`](docs/BACKTEST_1000EUR.md) — Rapport détaillé des rejeux historiques (P1–P6), corrélations inter-piliers, stress tests argent tardif et trajectoire `1 000 € → 10 000 €`.
- [`docs/AUDIT_7_DEPOTS.md`](docs/AUDIT_7_DEPOTS.md) — Comparaison forensique des 7 dépôts : ce qu'on garde, ce qu'on corrige, ce qu'on élimine.
- [`docs/PIEGES_ET_BUGS.md`](docs/PIEGES_ET_BUGS.md) — Catalogue des **22 pièges statistiques et bugs techniques** identifiés dans le code des 7 dépôts (avec localisation et correctifs).
- [`docs/ARCHITECTURE_ET_CARTE_CODE.md`](docs/ARCHITECTURE_ET_CARTE_CODE.md) — Diagramme d'architecture zéro-coût (VPS 60 s + GH Actions failover + Relais Supabase + Cloudflare Workers/D1/KV) et carte fichier-par-fichier de réutilisation.
- [`backtest/`](backtest/) — Code Python 3.12 sans dépendance externe (`math_utils.py`, `loaders.py`, `piliers.py`, `portfolio.py`, `rapport.py`).
- [`tests/`](tests/) — Suites de tests unitaires et d'intégrité (`pytest`).

---

## 3. Reproduire le Backtest & Lancer les Tests

```bash
# 1. Exécuter la suite de tests (formules devig, Kelly, Harville corrigé, clôture figée, intégrité JSON)
pytest -v tests/

# 2. Recalculer tout le backtest empirique (charge les données via dépôts frères ou gh api et met en cache dans .cache_donnees/)
python3 -m backtest.rapport --sims 10000
```

> ⚠️ **Avertissement** : Les simulations passées (même hors échantillon) ne garantissent pas les gains futurs. Deux hypothèses prospectives du Profil B — l'effet multiplicateur `2×` du Sniper Pinnacle et le maintien de `50 %` de l'avantage Turf à T-2/T-1 face à l'argent tardif — doivent être validées en conditions réelles avant d'engager ou d'augmenter le capital.
