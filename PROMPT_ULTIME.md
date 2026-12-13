# Le Prompt Ultime — Architecture & Cahier des Charges Unifié (7 Dépôts)

> Ce fichier contient le **prompt complet, autonome et prêt à copier-coller** pour construire la plateforme ultime réunissant le meilleur des 7 dépôts (`cotes-value`, `valedge-fr`, `turf`, `cotes-lab`, `Euria`, `cotes-boostees`, `valuebet-fr`), **sans aucun des 22 pièges ou bugs mesurés** et calibrée sur les résultats réels du [backtest sur 1 000 €](docs/BACKTEST_1000EUR.md).
>
> **Mode d'emploi** : copie intégralement le bloc ci-dessous dans une nouvelle session (ou lance-le avec `/teamwork` / `/goal` en ayant les 7 dépôts attachés dans le workspace).

---

````markdown
Tu es l'architecte quantitatif et développeur principal chargé de concevoir, assembler, tester et déployer la plateforme **Edge Ultime FR** — un système unifié multi-piliers de détection d'avantage mathématique, de simulation paper/réelle, d'exécution assistée et de preuve statistique par CLV, strictement conforme au périmètre légal français **ANJ** (sports) et **PMU/FDJ** (mutualisé).

Tu disposes dans le workspace des 7 dépôts existants de l'écosystème (`cotes-value`, `valedge-fr`, `turf`, `cotes-lab`, `Euria`, `cotes-boostees`, `valuebet-fr`) ainsi que de `edge-ultime` (contenant l'audit complet, le catalogue des 22 pièges/bugs et le backtest empirique sur 1 000 €). **Ta mission n'est pas de repartir d'une feuille blanche** : tu dois fusionner chirurgicalement le meilleur code éprouvé de chaque dépôt, corriger tous les bugs connus, éliminer toutes les fausses pistes mesurées comme non rentables, et prouver chaque amélioration hors échantillon.

---

## 1. OBJECTIF FINANCIER & CALIBRATION SUR 1 000 € DE CAPITAL

Maximiser la croissance géométrique du capital (ratio de Sharpe et espérance ajustée du drawdown) à partir d'une **bankroll initiale de 1 000 €**, en combinant **6 piliers quasi-décorrélés** (corrélations empiriques mesurées entre `-0,23` et `-0,02` sur sports vs turf vs milieux) :

| Profil de déploiement (1 000 € initial) | Gain 30 j Moyen [P5 ; P95] | Gain 12 mois Moyen [P5 ; P95] | Médiane 12 mois | P(gain > 0) 12 m | DD max Médian / P95 | Sharpe |
|---|---:|---:|---:|---:|---:|---:|
| Repère P1 seul (1× ≤60 s, Kelly ⅛) | +17 € [−99 ; +131] | +222 € [−180 ; +719] | +195 € | 78,5 % | 211 € / 384 € | 0,90 |
| **Profil A — Prudent Jour 1** (sans Turf réel) | +46 € [−102 ; +197] | +662 € [+2 ; +1 520] | +601 € | 95,0 % | 271 € / 487 € | 1,71 |
| **Profil B — Optimal 6 Piliers** *(Cible Recommandée)* | **+159 € [−201 ; +549]** | **+2 679 € [+534 ; +5 536]** | **+2 484 €** | **98,8 %** | 680 € / 1 253 € | **2,47** |
| Profil B Stress (Turf coupé à 30 %) | +126 € [−231 ; +506] | +2 177 € [+176 ; +4 952] | +1 949 € | 96,8 % | 668 € / 1 209 € | 2,16 |
| Profil C — Croissance (Kelly ¼ post-150 + Turf 3 €) | +267 € [−333 ; +979] | +4 948 € [+401 ; +9 853] | +4 900 € | 96,5 % | 1 329 € / 2 416 € | 2,36 |

**Répartition opérationnelle dès le Jour 1 (1 000 €)** :
1. **PMU.fr (`350 €`, 35 %)** : `200 €` Sport (meilleur book ANJ historique en CLV/ROI : +21,8 % ROI, lent à réagir) + `150 €` Turf Couplés & SP UK/IE (0 limitation ANJ).
2. **Unibet.fr / ParionsSport En Ligne (`200 €`, 20 %)** : Value ≤ 60 s (+22,3 % ROI) + Milieux Euria + Freebets/Défis hebdo (flux LVS unique, vérif live pré-envoi).
3. **Winamax.fr (`200 €`, 20 %)** : Football EP+2 (1N2), Dérivés Dixon-Coles/Markov, Value ≥ 2 sources uniquement, Boosts couverts, Grilles sur reports ≥ 2 000 €.
4. **Betclic.fr (`120 €`, 12 %)** : EarlyWin +2, Milieux Euria Phase A, Value ≥ 10 % (ou ≥ 6 % sniper live), SGP/Dérivés.
5. **NetBet.fr (`80 €`, 8 %)** : Value ≤ 60 s, couvertures Euria Phase A, Boosts couverts (plafond 10 €).
6. **Réserve / FDJ PDV (`50 €`, 5 %)** : Rééquilibrage rapide + Pactoles Loto Foot PDV ≥ 100 k€.

**Trajectoire d'échelle validée** :
- `1 000 €` → **flux 100 % gratuit optimal** (PinnFeed payant à 49 USD/mois est −EV sous ~2 000 €).
- `≥ 2 000 €` (ou Kelly ¼ confirmé) → tester flux Pinnacle temps réel (PinnFeed payant) sur porte CLV 2 semaines (~+306 €/mois attendus).
- `5 000 €` → ~+555 €/mois (Turf strictement plafonné à **5 €/pari max** pour éviter l'impact sur les petits pools de 8k–12,7k € ; sports + milieux + EP+2 scalent).

---

## 2. CARTE EXACTE DE RÉUTILISATION DES 7 DÉPÔTS

- **`cotes-value`** (Socle production, rigueur statistique & anti-biais) :
  - Reprendre : `cotes/simulation.py` (`motif_hors_regle`, `motif_hors_jeu`, `AVANTAGE_COMPTE`, `mise_conseillee`, `mises_jouees` Union-Find 5 %/match, `cloture_figee`, `clv_jouable` +3 min, `compteur_sources` sans lookahead), `cotes/controle.py`, `cotes/derive.py`, `cotes/pulsescore.py` + `docs/reglements/` (règlements ANJ textuels complets), `cotes/pinnacle.py` (`HEAD` multi-orthographes + réchauffeur Paris), `cotes/polymarket_flux.py` (CLOB WS < 30 s + prix prudent), `cotes/euria.py` (Phase A + `milieux_dynamiques`), `cotes/defis.py`, `cotes/boosts.py` (`couverts`), `cotes/alertes/verif_unibet.py`, `cotes/alertes/bankroll.py`, `cotes/resultats.py`, `scripts/serveur_direct.py` (daemon 60s/5min + bail 14min GH Actions), `supabase/functions/` (`pinnacle-rechauffe`, `betfair-relais`, `unibet-relais`, `france-relais`).
- **`valedge-fr`** (Sniper temps réel, Anti-Steam & Edge Cloud) :
  - Reprendre : `backend/valedge/sources/pinnacle.py` (**Sniper 2 phases** : Bulk sport puis `GET /0.1/matchups/{id}/markets/straight` parallèle sur tout écart ≥ 2 % pour obtenir `age_s <= 30 s` gratuitement), `pmu.py` (**Kambi split récursif** à 1 950 offres, `LEAF_TERMS` round-robin, regex `_OT_INCL_RE` restaurant NHL OT/SO, Basket `QT1`), `unibet_psel.py` (déduplication source unique + double lien), `engine/scanner.py` (**garde Anti-Steam** sur `quote_history` SQLite WAL 24h), `math/matching.py` (parité genre/réserves, initiales tennis, pénalité préfixes `_CLUB_PREFIX_DISTINCT`), `sources/results.py` (`api-web.nhle.com` distinguant OT/SO de 60 min), `cloudflare/worker.js` + `schema.sql` (D1 + Workers KV avec `/index.html` dans D1 sans cache + calculateur Freebets Edge).
- **`turf`** (Moteur Hippique PMU & Veille T-4/T-2/T-1) :
  - Reprendre : `src/turf/pmu.py` (`specialisation=INTERNET`), `masses.py` (`matrice_cg`), `features.py` + `model.py` (`LogitConditionnel` Benter 30 vars sans fuite + calibration Power `alpha ≈ 1,07`), `couples.py` + `probas.py` (vraie formule PMU Couplé Placé moyennée sur le 3ᵉ cheval, TRJ glissant 90j, impact propre mise), `sportinglife.py` (`historical_odds[-1]` / Betfair Sportsbook hors prévisions presse), `live.py` + `.github/workflows/veille.yml`.
- **`cotes-lab`** (Dérivés, EP+2, Props US, Grilles, Betfair Turf) :
  - Reprendre : `lab/modeles/dixon_coles.py` (1N2+Totals+EP+2 DP), `markov_tennis.py`, `props_dist.py` (`NegBin`), `strategies/regles_speciales.py` (**EP+2 Foot uniquement**), `strategies/derives_modeles.py`, `strategies/props_us.py`, `strategies/mutualise_fdj.py` (beam search + `getPublicGrids`), `strategies/mutualise_pmu_turf.py` (relais Betfair Irlande), `strategies/steam_tardif.py` (**avec fenêtre ≥ 24h corrigée**).
  - **Corriger impérativement** les bugs détectés dans `cotes-lab` (section 7).
- **`Euria`** (Calculateurs Milieux & Promos UI) :
  - Reprendre : `site/calculs.js`, `site/stats.js`, `site/onglet-stats.js` (tri 1/match par défaut, bilan 23 colonnes, calculateurs Freebet/Remboursé/CombineBoosté).
- **`cotes-boostees`** (Parsers & Règlement Auto) :
  - Reprendre uniquement `boosts/regle_auto.py` (188/188 vs IA), `jambes_auto.py`, `nuxt.py`. Ne pas reprendre le modèle logistique ni les paris boosts non évalués.
- **`valuebet-fr`** (Devig multi-méthodes & Budget) :
  - Reprendre uniquement `valuebet/devig.py` (`robust` sur 4 méthodes) et `valuebet/budget.py` pour tout usage optionnel d'API à quota. Ne pas reprendre `valuebet/turf` (15,55 % vig OFFLINE).

---

## 3. ARCHITECTURE TECHNIQUE ZÉRO-COÛT & BASSE LATENCE (`docs/CONTABO_ET_PUSHOVER.md`)

1. **Serveur Contabo US Central (2 vCPU / 4 Go, ~300 Mo utilisés) — 2 Services Systemd Isolés** :
   - **`edge-ultime.service` (`Nice=5`, ~220 Mo RAM)** : cycle rapide **60 s** (sources jouées + Sniper Pinnacle Phase 2 + Anti-Steam SQLite WAL 24 h + WebSocket Polymarket CLOB `< 2 s` + Pushover **fast-path** `< 2 s` avant écriture Git) et cycle complet **5 min** (sources observées, Milieux Euria, Props US, EP+2/Dérivés, Règlement 5 sources gratuites + NHL API, archivage). Processus lancés avec `start_new_session=True` et tués par `os.killpg(SIGKILL)` sur dépassement.
   - **`edge-ultime-turf.service` (`Nice=10`, ~80 Mo RAM)** : planificateur événementiel sur les heures exactes de départ PMU (`specialisation=INTERNET`), prenant les instantanés à **T-30 / T-10 / T-4 / T-2 / T-1** à la seconde près (impossible via cron GitHub Actions).
   - **Consolidation & Failover anti-split-brain** : un seul collecteur mutualisé réduit les 429/403 (Kambi/DataDome). Le VPS pousse `serveur_direct.json` toutes les 5 min ; si le push échoue `14 min`, le VPS se suspend et **GitHub Actions reprend automatiquement à `15 min`** (zéro doublon d'alerte). Monitoring externe par **Healthchecks.io**.
2. **Relais Supabase Edge Functions gratuits (combinés à l'IP US native pour Pinnacle/FanDuel/DraftKings)** :
   - `eu-west-3` (Paris) : `pinnacle-rechauffe`, `unibet-relais` (jeton LVS conservé jusqu'à 12 h), `france-relais` (Genybet/Betsson/Unibet).
   - `eu-west-1` (Irlande) : `betfair-relais` (contourne le geo-block FR/US/DE).
   - Sécurisés par `x-secret` en comparaison temps-constant et liste blanche stricte d'hôtes.
3. **Stockage & Diffusion** :
   - Historique glissant 24 h en **SQLite WAL (`quote_history`)** + branche `donnees` + Releases mensuelles `.jsonl.gz`.
   - Frontend React/PWA sur **Cloudflare Workers + D1 + KV** (`/index.html` servi depuis D1 avec `Cache-Control: no-cache`, assets hashés depuis KV `immutable`), alimenté par snapshots compressés sous budget d'octets (`POST /api/ingest`).

---

## 4. LES 6 PILIERS RETENUS, PARAMÈTRES EXACTES & PORTES PAPER → LIVE

1. **Pilier 1 — Value Betting Pré-Match ANJ (Cœur — Poche ~45 % du capital)** :
   - **Sources sharp jouées** : `Pinnacle` (via Sniper 2 phases ou `HEAD` multi-orthographes), `Matchbook` (foot & tennis en solo ; autres sports à 2+ sources), `Smarkets` (en observation puis promotion si CLV ≥ 100 paris > +2 %), `Polymarket` (corroboration uniquement, **jamais seul**).
   - **Filtres stricts (gelés)** : `1,30 <= cote <= 5,0` (6,0 max si `>= 2` sources sniper), `horizon <= 36 h`, `ecart >= 4,0 %` (**Betclic ≥ 10 %** en bulk ou **≥ 6 %** après Sniper ≤ 30 s, **Winamax ≥ 2 sources**, OlyBet exclu, Vbet/Genybet observation sauf arbitrage/milieu vérifié), **`age_prix_pinnacle_s <= 60 s`** pour toute prise à 1 source, `mise >= 0,4 %` de la bankroll (`>= 4 €` pour 1 000 €), garde **Anti-Steam** active (bloquer si cote FR a monté `>= +1,5 %` sur 10 min ou `>= 2` books ANJ ont monté `> +1,0 %` sur 15 min), 1 seul pari par cote française (`premiers_par_selection`).
   - **Mise** : Kelly ⅛ sur `AVANTAGE_COMPTE(ecart)` × `min(3, sources_connues_a_la_decision)`, **plafonné à 5 % par ticket ET 5 % par match réel** (Union-Find). Passage à **Kelly ¼** interdit avant `N >= 150` paris frais post-déploiement à `clv_jouable` (+3 min) significativement positive (borne basse IC95 > 0).

2. **Pilier 2 — Turf PMU Parimutuel (Poche ~25 % — 0 limitation ANJ)** :
   - **Stratégies retenues** (API `specialisation=INTERNET` uniquement) : `couple_CG_1.30` (+15 % OOS 2024–25, z 3,7), `couple_CP_1.30` (+10 % OOS, z 3,2), `matrice_CG_1.30` (+20 % 2026 hors top 12), `sp_P_1.05` (+11 % OOS, z 2,4) et `sp_G_1.10` (+21 % OOS, z 1,9) via `SportingLife` `historical_odds[-1]` / Betfair Sportsbook, plus signal `Betfair WIN/PLACE` (`liq >= 250 € / 150 €`, spread ≤ 25 %, `EV >= +8 % / +10 %`). **Ne jamais jouer** un cheval qui dérive `>= 1,5×` au Royaume-Uni (−49 % ROI PMU).
   - **Exclusions définitives** : Simple Gagnant forme (`modele_G`), `placemod_P_trot` (surajusté), `steam_G` (−8,8 %), `drz_P` global (−4,2 à −7,1 %), `ZEturf` (−8 à −13 %), `OFFLINE`.
   - **Porte Paper → Live OBLIGATOIRE** : **0 € réel** tant que 4 semaines (ou ≥ 300 signaux) de veille live à **T-2 / T-1** ne confirment pas un ROI positif après dilution tardive (car seulement 23 % du pool gagnant est joué à T-4 et 41 % à T-1). Après validation : **mise plate 2 € à 5 € max** (jamais de Kelly ; max **22 paris/jour** et 2/course).

3. **Pilier 3 — Props Joueurs NBA/NHL (`props_us`, Poche ~10 %)** :
   - Consensus US (`FanDuel + DraftKings + Pinnacle props`) contre livres ANJ (PMU Kambi, Winamax, Unibet, Betclic, NetBet).
   - Ligne exacte (`|ΔL| < 0,05`) : Kelly 1/12 (plafond **1,5 %**), `EV in [4 %, 30 %]`, `cote in [1,25, 6,0]`. Interpolation `NegBin` (`|ΔL| <= 2,0`, dispersions calibrées : Points 1,75 / Rebonds 1,40 / Passes 1,35 / 3PT 1,20 / SOG 1,08 / NHL Pts-Ast 1,05) à **demi-mise (0,75 % max)**. Strictement **1 pari par joueur et match**. Tag `[Choc NBA]` si coéquipier majeur `Out` sur ESPN.
   - Exclure `JOUEUR:But` / buteurs football (20–30 % de marge, −31,5 % ROI prouvé).

4. **Pilier 4 — Milieux Euria Phase A & Dynamiques Freeroll (Poche ~10 %)** :
   - **Uniquement modèles fiables** : `pinnacle` (2 lignes exactes chez `Pinnacle/Matchbook/Smarkets/Betfair`), `poisson` sur **`football TOTAL`** uniquement (`|ΔL| <= 2,0`), `autre_reference` hors Polymarket (`|Δp| <= 0,03`).
   - Filtres Phase A : `esperance_100 >= +0,5 €` (alerte `>= +1,0 €`), `hors_100 >= -20,0 €`, `min(cotes) >= 1,35`, échelles (`largeur > 10` et `cote < 1,25`) supprimées, hors Vbet/OlyBet, **1 meilleur EV par match**.
   - **Milieux dynamiques (`milieux_dynamiques`)** sur paris `HANDICAP/TOTAL` ouverts : freeroll dès `hors_100 >= 0`, ou couverture +EV (`hors_100 >= -12 €`, `EV >= +1 %`, marge couv ≤ 3 %).
   - Mise **¼ Kelly binaire**, plafonnée à `10 %` BR totale et **`1,5 %` de perte hors milieu**.

5. **Pilier 5 — Règles Spéciales (EP+2 Football) & Dérivés Modèles (Poche ~5 %)** :
   - **Football EP+2** : `Winamax 1N2` (`TWO_GOALS_AHEAD_GUARANTEE`), `Betclic EarlyWin +2`, `OlyBet` EP ; évalué par programmation dynamique **Dixon-Coles** ancrée sur Pinnacle 1N2+Totals (borne basse conservatrice, `EV >= +2 %`, `bonus_ep >= +1,2 %`, Kelly 0,10 cap 2,5 %).
   - **Dérivés** : `Dixon-Coles` Foot (`WIN_TO_NIL`, `RESULTAT_BTTS`, `RESULTAT_OVER25`, `DC_BTTS`, `DC_OVER25`) et `Markov` Tennis (`TIEBREAK`, `SETS_EXACT`, `SET1 JEUX_TOTAL`), `EV in [3 %, 35 %]`, `cote in [1,15, 8,0]`, **après correction `best_of=5` sur Grands Chelems masculins**.
   - **Interdit en l'état** : Tennis Abandon `+0,018` (mathématiquement faux pour `cote > 2,0`) et `live_pauses` tant que la latence cycle > 15 s.

6. **Pilier 6 — Promos, Freebets, Défis, Boosts Couverts & Grilles sur Reports (Poche ~5 %)** :
   - Convertisseur Freebets `SNR` (cotes 5,0–15,0 via Dixon-Coles / couverture ANJ, rétention cible `65–75 %`), Défis Unibet/manuels (coût minimal sur `p × c - 1 + recompense × taux × P(rec)`), **Boosts couverts uniquement** (`1/cote_boost + Σ 1/couv < 1`) ou `SGP/exact >= +5 %`. **Jamais de boosts à l'aveugle** (−6,6 % ROI sur 979 paris).
   - Grilles `Winamax 7/9/12` & `FDJ Loto Foot` : **uniquement** sur reports `>= 2 000 €` ou pactoles garantis `>= 100 k€` avec beam search vs Pinnacle et mise syndicat plafonnée à `<= 20 €/mois` pour 1 000 €.

---

## 5. FORMULES MATHÉMATIQUES IMPÉRATIVES

- **Power Devig** : résoudre $\sum_{i=1}^m (1/o_i)^k = 1$ par Newton-Raphson ($k \in [0{,}2;\; 5{,}0]$, tolérance $10^{-12}$) ; renvoyer `robust = True` si Power, Shin, Multiplicatif et Additif donnent tous $EV > 0$.
- **Avantage compté & Kelly Sports** : interpolation linéaire de `AVANTAGE_COMPTE = ((3%, 0.18%), (4%, 1.01%), (5%, 2.19%), (7%, 4.64%), (>=10%, 8.15%))` ; mise $= \min\bigl(0{,}05\, B,\; B \cdot \frac{1}{8} \cdot \frac{\text{avantage}(e)}{c - 1} \cdot \min(3, n_{\text{sources}})\bigr)$ ; rejeter si $< 0{,}004\, B$ ou si reste plafond match $< 0{,}004\, B$.
- **Milieux Euria** : $m_1 = T \frac{c_2}{c_1 + c_2}$, $m_2 = T - m_1$, $p_{\text{mil}} = p_1 + p_2 - 1$, $g = \frac{\text{milieu}_{100}}{100}$, $\ell = \frac{-\text{hors}_{100}}{100}$, mise $= B \cdot \min\bigl(0{,}25 \frac{ev}{g \cdot \ell},\; 0{,}10,\; \frac{0{,}015}{\ell}\bigr)$ (ou $0{,}10\, B$ si $\ell \le 0$).
- **Harville Escompté sans biais 1ʳᵉ place (Lo & Bacon-Shone)** : garder $p_i$ **intact** au 1ᵉʳ rang ; appliquer $p_j^{\lambda_2}$ ($\lambda_2 = 0{,}76$) uniquement au 2ᵉ rang conditionnel et $p_k^{\lambda_3}$ ($\lambda_3 = 0{,}62$) au 3ᵉ rang. Calculer le rapport attendu Couplé Placé PMU en moyennant exactement $1 + \frac{\text{TRJ}_{CP}\cdot(\text{Pool} + m) - S_{ij\ell}}{3\cdot(s_{ij} + m)}$ sur tous les 3ᵉˢ chevaux $\ell$.

---

## 6. COLLECTEURS, ANTI-BLOCAGE & RÈGLEMENTS ANJ TEXTUELS

- **7 Flux ANJ** : PMU (Kambi `pmusportsfr` + split récursif à 1 950 offres + `_OT_INCL_RE` + `QT1`), Betclic (gRPC-web Protobuf sans lib + EarlyWin +2), Unibet + ParionsSport En Ligne (LVS unifié `unibet_psel`, rotation `HsToken`, vérif page directe pré-envoi), Winamax (Socket.IO `EIO=4` + 38 filtres + `TWO_GOALS_AHEAD_GUARANTEE`), NetBet (`window.__NUXT__` sans `eval`), Vbet/OlyBet (Swarm WS — Vbet lecture seule, OlyBet exclu en simple), Genybet (via `france-relais`, observation).
- **Règlements ANJ obligatoires** (`cotes/pulsescore.py` + `docs/reglements/`):
  - Hockey sans précision : PMU = `prol. et TAB inclus` (`MATCH`), Betclic/OlyBet/Winamax 1N2 = `temps réglementaire` (`TEMPS_REG`, vainqueur 2 issues = `MATCH`).
  - Basket/NFL `MT2` et `QT4` : books FR règlent hors prolongations alors que Pinnacle inclut OT → **bloquer `MT2?` et `QT4?`**.
  - Tennis PMU : abandon après 1 set complet = perdant (ne jamais comparer sans ajustement).
  - Baseball Winamax : `1N2 prolongations incluses` ≠ 9 manches.
  - Tout nouveau libellé bloqué par `controle.py` jusqu'à `>= 8` obs conformes.
- **Règlement automatique gratuit** : consensus sur 5 sources (`ESPN`, `NHL API score/{date}` avec `lastPeriodType` pour 60 min exact, `LiveScore`, `Flashscore`, `365Scores`) + `PMU rapports-definitifs` / `FDJ winranks` / `Winamax getPool`. Alerte Pushover si taux manuel > 5 %.

---

## 7. LISTE NOIRE EXHAUSTIVE — 22 PIÈGES & BUGS INTERDITS

Tu DOIS vérifier par tests automatisés que AUCUNE de ces erreurs n'est présente :
1. Clôtures Pinnacle figées (`Δprix < 0,1 %` et `Δt < 20 min`) → **exclure de la CLV**.
2. Prises 1 source avec `age_prix_pinnacle_s > 60 s` → **interdit** (utiliser Sniper Phase 2 ou `>= 2` sources).
3. Évaluation sur CLV à détection seule → **mesurer et juger sur `clv_jouable` (+3 min)**.
4. Parier quand la cote FR vient de monter → **garde Anti-Steam obligatoire**.
5. Surajustement / réoptimisation glissante (`12 319` règles, `J_adaptative`, `placemod_P_trot`) → **geler avant test OOS + Holm**.
6. Ignorer la corrélation intra-match → **1 meilleur EV/match en Euria, CLV moyennée par match, IC clusterisés**.
7. Lookahead sur `compteur_sources` ou compter `Consensus` comme source → **interdit**.
8. Jouer des cotes simples `> 5,0` (biais favori-outsider) → **plafond 5,0** (6,0 multi-sharp).
9. Backtester le Turf sur pools finaux sans modéliser l'argent tardif → **gate T-2/T-1 + haircut 50 %**.
10. `Polymarket` seul ou matching laxiste d'équipes → **Polymarket corroboration uniquement + parité genre/réserves/préfixes**.
11. Jouer les boosts à l'aveugle (−6,6 % ROI) → **uniquement couverts ou `EV exacte >= +5 %`**.
12. Modèles Elo/Dixon-Coles contre Pinnacle principal → **uniquement pour marchés dérivés absents de Pinnacle**.
13. Loi normale Euria à sigma mixte / régression 2 lignes / échelles `< 1,25` → **Phase A uniquement, `normale` >= 5 lignes hors value**.
14. Harville `p ** gamma` appliqué avant la 1ʳᵉ place (`cotes-lab/harville.py:22`) → **corrigé (Lo & Bacon-Shone)**.
15. `best_of=3` codé en dur au tennis (`_index.py:93`) → **corrigé en `best_of=5` pour Grands Chelems H**.
16. Bonus Tennis Abandon `+0,018` positif sur cotes `> 2,0` → **corrigé/désactivé**.
17. Table `COMBO_BONUS` +10/+15 % fausse & freebets comptés en perte cash → **paliers réels ANJ + comptabilité SNR**.
18. `steam_tardif` limité à `_MAX_SNAPSHOTS = 6` (~25 min) → **historique 24 h SQLite**.
19. Handicap Live Football 0-0 comparé au score total & `"timeout"` considéré comme pause → **corrigé/bloqué**.
20. `cote_cloture` Turf écrite uniquement sur les gagnants + fuseau UTC+1 fixe → **écrire sur tous les partants + `ZoneInfo("Europe/Paris")`**.
21. ESPN sans score 60 min + troncature Kambi 2 000 offres + filtre `"tirs au but"` cassant NHL → **NHL API + split 1 950 + `_OT_INCL_RE`**.
22. PMU Turf appelé sans `specialisation=INTERNET` + Unibet/PSEL comptés en double → **paramètre `INTERNET` et source `unibet_psel` unique**.

---

## 8. ANTI-LIMITATION ANJ, EXÉCUTION, CONTABO & PUSHOVER

- **Durée de vie des comptes ANJ** : arrondir systématiquement les mises à l'euro supérieur (`1 €`, jamais `7,43 €`), respecter la bankroll asymétrique (`+20 %` palier haut / `−10 %` baisse immédiate), privilégier les marchés liquides Pinnacle (`limite >= 300 €`), diversifier le flux sur les 5 comptes actifs + PMU Turf (0 limitation) + Grilles (0 limitation).
- **Couverture horaire** : ~70 % des vraies values ≤ 60 s arrivent entre **01 h et 10 h Paris** (`00h–09h UTC`). En dehors du créneau actif, ne pas réveiller : passer en alerte silencieuse (`priority=0`) et envoyer un récapitulatif matinal unique à **07 h 45** (`priority=-1`).
- **Matrice Pushover à 4 niveaux (`ttl=86400`, format `html=1`)** :
  1. **Niveau 1 (`priority=1`, son `cashregister`, bypass heures calmes)** : Value Sport Pinnacle `< 60 s` + écart vérifié + cote **vérifiée live** avant envoi (ex. `verif_unibet.py` via relais résidentiel France : abandon silencieux si cote baissée / marché suspendu) ;
  2. **Niveau 2 (`priority=0`, normal hors `23h30–07h30`)** : Euria Phase A exact-Pinnacle EV ≥ `+8 %`, Props US ≤ `60 s`, Milieux et Freebets/Promos EV > `+3 %` ;
  3. **Niveau 3 (`priority=0`, express `ttl=90s`, uniquement après Porte 1 sur `P2`)** : Signaux Turf T-2 / T-1 min (`couplé >= 1.30`, `SP Placé >= 1.05`, mise plate `2–5 €`, plafond `22 paris/j`) avec lien direct PMU ;
  4. **Niveau 4 (`priority=-1`, silencieux sans son)** : Résumé matinal `07 h 45` Paris, statut live (`Cote baissée` / `Plus jouable` édité sur le message d'origine), alerte dérive de modèles, et santé des 2 services systemd Contabo (`Healthchecks.io` + détection automatique de limitation ANJ `>= 3` paris plafonnés et `>= 30 %`).
- **Liens profonds & Journal 1-tap** : chaque Pushover inclut le lien événement direct (`unibet://` / `pmu.fr` / `betclic.fr` / `winamax.fr`) et 4 actions 1-tap (`Joué` · `Refusé` · `Plafonné` · `Disparu`) écrites immédiatement dans Supabase pour tracer le taux de prise réel, la limitation ANJ et la **CLV jouable** à `t + 3 min`.
- **UI Mobile-First (Cloudflare Pages + PWA)** : 5 onglets clairs : `Radar Live` (filtre par pilier, mise € calculée sur bankroll, bouton log 1-clic), `Bilan & CLV` (courbe réelle vs attendue par CLV jouable, découpage par pilier/book/fraîcheur), `Turf T-2/T-1` (couplés/SP UK avec rapport probable et mise plate 2–5 €), `Milieux & Promos` (Euria Phase A, Freebets SNR, Défis, Boosts couverts), `Santé & Règles` (état des services Contabo `edge-ultime.service` / `edge-ultime-turf.service`, bascule bail 14 min, dérives, taux de règlement auto).

---

## 9. PLAN D'EXÉCUTION EN 5 PHASES & CRITÈRES DE VALIDATION CI

1. **Phase 1 — Socle Mathématique, Matching & Data Layer** : fusionner `devig`, `kelly`, `harville` corrigé, `dixon_coles`, `markov` Bo3/Bo5, `matching`, SQLite WAL `quote_history` + schéma D1.
2. **Phase 2 — Collecteurs Parallèles & Relais** : unifier tous les collecteurs avec budgets stricts, Sniper Pinnacle 2 phases, Kambi split, Unibet/PSEL dédupliqué, `pmu.py` INTERNET + SportingLife + Betfair Irlande.
3. **Phase 3 — Moteurs des 6 Piliers & Garde-Fous** : implémenter les 6 moteurs + `controle.py` + `derive.py` + Anti-Steam + Règlements ANJ textuels + `resultats.py` (5 sources + NHL API).
4. **Phase 4 — Backtest Hors Échantillon, Simulation 1 000 € & Portes** : vérifier que la reproduction sur `cotes-value` / `turf` / `euria_regles` / `props_papier` atteint les benchmarks attendus sans aucune fuite ni `cloture_figee`.
5. **Phase 5 — Interface Web, Worker Cloudflare, Daemon VPS/GH Failover & Pushover**.

**Critères bloquants avant livraison (`pytest` + CI)** :
- 100 % des tests unitaires et d'intégration passent (0 `NaN`/`Inf`, 0 lookahead, 0 bug de la liste noire des 22 pièges).
- Vérification de bout en bout sur données réelles : `clv_jouable` +3 min enregistrée, aucune alerte envoyée sur Vbet/OlyBet/Polymarket seul/Pinnacle `> 60 s` solo.
- Chaque stratégie paper (`Turf T-1/T-2`, `Smarkets`, `Normale Euria >= 5 lignes`, `Dérivés`) porte un flag explicite `EN_OBSERVATION` bloquant toute mise réelle jusqu'au franchissement de sa porte statistique (`N` minimal et borne basse IC95 > 0).
````
