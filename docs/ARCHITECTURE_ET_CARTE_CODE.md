# Architecture Unifiée & Carte de Réutilisation du Code des 7 Dépôts

---

## 1. Architecture Technique Zéro-Coût & Basse Latence

```mermaid
flowchart TD
    subgraph Relais["Relais Géo-Bypass Gratuits (Supabase Edge Functions)"]
        SP["pinnacle-rechauffe & france-relais (eu-west-3 Paris)"]
        SI["betfair-relais (eu-west-1 Irlande)"]
        SU["unibet-relais (eu-west-3, jeton 12h)"]
    end

    subgraph Collecte["Collecte Double Cadence (VPS 60s + Failover GH Actions 10min)"]
        VPS["Daemon VPS US (Contabo) — Cycle rapide 60s / Complet 5min"]
        GHA["GitHub Actions — Relais auto si heartbeat VPS > 14 min"]
        SNIPER["Pinnacle Sniper 2 Phases (Bulk + /matchups/{id}/markets/straight Age<=60s)"]
        ANJ["7 Flux ANJ (PMU Kambi split, Betclic gRPC, Unibet/PSEL dédupliqué, Winamax WS, NetBet, Vbet, OlyBet)"]
        US["Sources US & Bourses (Matchbook 0s, Smarkets v3, Polymarket WS, FanDuel/DK, Betfair)"]
        TURF["Veille Turf T-30/T-10/T-4/T-2/T-1 (PMU INTERNET + matrice_cg + SportingLife live)"]
    end

    subgraph Moteur["Moteur Quantitatif & Garde-Fous"]
        MATCH["Matching strict bilingue + parité genre/réserves/préfixes"]
        DEVIG["Power Devig + Modèles Dérivés (Dixon-Coles Foot + Markov Tennis Bo3/Bo5)"]
        HARV["Harville Escompté sans biais 1er rang + Formule CP exacte"]
        ANTI["Garde Anti-Steam SQLite WAL + Contrôle conformité + Règlements ANJ"]
        KELLY["Kelly 1/8 corrigé × sources (5% cap) | Milieux 1/4 Kelly (1.5% risque) | Turf 2-5€ plat"]
    end

    subgraph Diffusion["Stockage, Preuve CLV & Diffusion"]
        D1["Cloudflare Worker + D1 + KV (SPA zéro-cache /index.html)"]
        GIT["Branche donnees Git + Releases mensuelles JSONL.gz"]
        SETTLE["Règlement gratuit (ESPN + NHL API score 60m + LiveScore + Flashscore + PMU)"]
        ALERT["Pushover Fast-Path (<2s) + Vérif live Unibet pré-envoi + CLV jouable +3min"]
    end

    Relais --> Collecte
    VPS --> SNIPER
    VPS --> ANJ
    VPS --> US
    GHA --> Collecte
    SNIPER --> Moteur
    ANJ --> Moteur
    US --> Moteur
    TURF --> Moteur
    Moteur --> Diffusion
```

---

## 2. Carte Exacte des Modules à Réutiliser par Dépôt

### A. `Matttgic/cotes-value` (Squelette de Production, Gouvernance & Garde-Fous)
| Composant | Fichier Source | Rôle Exact dans le Projet Ultime |
|---|---|---|
| **Règles & Simulation** | `cotes/simulation.py` | `motif_hors_regle`, `motif_hors_jeu` (`AGE_PINNACLE_MAX_S=60`), `AVANTAGE_COMPTE`, `mise_conseillee`, `mises_jouees` (Union-Find `groupes_match` plafond 5 %/match), `cloture_figee`, `clv_jouable` (+3 min), `compteur_sources` sans lookahead. |
| **Conformité & Dérive** | `cotes/controle.py`, `cotes/derive.py`, `cotes/inconnus.py` | Blocage automatique de tout nouveau libellé avant `>= 8` obs conformes ; détection des pannes silencieuses HTTP 200 (volume -50 %, marché disparu, hash figé). |
| **Règlements ANJ** | `cotes/pulsescore.py` + `docs/reglements/` | Table de vérité OT/RT/Abandon par bookmaker et par sport (`MATCH?`, `MT2?`, `QT4?`), plus textes intégraux archivés. |
| **Pinnacle + Polymarket WS** | `cotes/pinnacle.py`, `cotes/polymarket_flux.py` | Probe `HEAD` multi-orthographes, réchauffeur Paris, flux WebSocket Polymarket CLOB `< 30 s` + prix prudent sur carnet `5–10 pts`. |
| **Vérif Live & Bankroll** | `cotes/alertes/verif_unibet.py`, `cotes/alertes/bankroll.py` | Relecture directe page Unibet juste avant Pushover (évite pages 410/chutes), bankroll asymétrique (`+20 %` / `-10 %`, arrondi à 1 € sup.). |
| **Orchestration VPS/GH** | `scripts/serveur_direct.py`, `cotes/sources/registre.py` | Double cadence 60 s / 5 min, bail anti-split-brain 14 min avec GH Actions, `os.killpg SIGKILL` sur timeouts, fast-path Pushover avant push Git. |
| **Règlement Multi-Sources** | `cotes/resultats.py`, `cotes/reglement.py` | Consensus 5 sources gratuites (ESPN, LiveScore, Flashscore, 365Scores, NHL) + propagation inter-bookmakers `par_freres` + alerte si taux manuel > 5 %. |
| **Euria Backend** | `cotes/euria.py`, `cotes/defis.py`, `cotes/boosts.py` | Moteur Phase A milieux + `milieux_dynamiques` freeroll (`hors >= 0`) + solveur de défis + `couverts` (boosts à gain garanti). |

### B. `Matttgic/valedge-fr` (Ingénierie Temps Réel, Anti-Steam & Edge Cloud)
| Composant | Fichier Source | Rôle Exact dans le Projet Ultime |
|---|---|---|
| **Pinnacle Sniper 2 Phases** | `backend/valedge/sources/pinnacle.py` | Stage 1 Bulk sport → Stage 2 parallèle sur `/0.1/matchups/{id}/markets/straight` dès `raw_edge >= 2,0 %` pour obtenir `age_s <= 30 s` gratuitement. |
| **Kambi PMU Split & NHL** | `backend/valedge/sources/pmu.py` | `LEAF_TERMS` entrelacés round-robin, bissection automatique dès `1 950` offres (contre troncature 2 000 Kambi), regex `_OT_INCL_RE` restaurant Moneyline/Totals NHL OT+SO, Basket `QT1`. |
| **Unibet/PSEL Dédupliqué** | `backend/valedge/sources/unibet_psel.py` | Fusion en source unique avec double lien opérateur (supprime faux surebets et doubles mises Kelly). |
| **Garde Anti-Steam** | `backend/valedge/engine/scanner.py` (`check_anti_steam`) | Historique SQLite WAL 24 h : déclasse en `PIÈGE` si la cote FR monte `>= +1,5 %` sur 10 min ou `>= 2` books ANJ montent `> +1,0 %` sur 15 min. |
| **Matching Strict** | `backend/valedge/math/matching.py` | Traduction FR→EN, protection initiale tennis (`"Woollaston B."`), parité stricte femmes/jeunes/réserves, pénalité `_CLUB_PREFIX_DISTINCT` (`CD Recoleta` ≠ `Deportes Recoleta`). |
| **Règlement NHL OT/SO** | `backend/valedge/sources/results.py` | `api-web.nhle.com/v1/score/{date}` lisant `lastPeriodType in ("OT","SO")` pour distinguer exactement `TEMPS_REG` (60 min) et `MATCH` (OT incluse). |
| **Edge UI Cloudflare** | `cloudflare/worker.js`, `schema.sql`, `scripts/publish_assets.py` | SPA React servie depuis Workers KV + `/index.html` dans D1 (`no-cache`), calculateur Freebets exécuté en Edge JS. |

### C. `Matttgic/turf` (Modèle Hippique PMU & Veille T-2/T-1)
| Composant | Fichier Source | Rôle Exact dans le Projet Ultime |
|---|---|---|
| **API PMU INTERNET** | `src/turf/pmu.py`, `src/turf/masses.py` | Collecte `specialisation=INTERNET` (~12,5 % SG / ~10,1 % SP), `combinaisons` top 12 et `matrice_cg` (toutes paires CG). |
| **Modèle Benter 30 Vars** | `src/turf/features.py`, `src/turf/model.py` | `LogitConditionnel` L2=20 sans fuite (stats drivers/entraîneurs bayésiennes strictement antérieures au jour J) + calibration Power (`alpha ≈ 1.07`). |
| **Couplés & Formule CP** | `src/turf/couples.py`, `src/turf/probas.py` | Vraie formule PMU Couplé Placé moyennée sur le 3ᵉ cheval, TRJ glissant 90 j, simulation d'impact de propre mise (`5 €` / `2 €`). |
| **SportingLife UK/IE** | `src/turf/sportinglife.py` | `__NEXT_DATA__` `historical_odds[-1]` / Betfair Sportsbook (exclut prévisions presse), appariement piste/heure/dossard + couverture 100 %. |
| **Veille Live T-4/T-2/T-1** | `src/turf/live.py`, `.github/workflows/veille.yml` | Snapshots horodatés T-30/T-10/T-4/T-2/T-1 pour valider en paper trading la survie de l'avantage face à l'argent tardif. |

### D. `Matttgic/cotes-lab`, `Euria`, `cotes-boostees`, `valuebet-fr`
| Dépôt | Modules Retenus | À Corriger / Ne Pas Reprendre |
|---|---|---|
| **`cotes-lab`** | `dixon_coles.py` (Foot EP+2 DP + dérivés), `markov_tennis.py`, `regles_speciales.py` (EP+2 uniquement), `props_us.py` + `props_dist.py` (`NegBin`), `mutualise_fdj.py` (reports Winamax `>= 2 000 €`), `pmu_turf.py` (relais Betfair Irlande). | **Corriger** : `harville.py` (1ʳᵉ place), `best_of=5` Slams dans `_index.py`, `cote_cloture` sur perdants PMU, `ZoneInfo("Europe/Paris")`. **Retirer** : Tennis Abandon `+0.018`, `COMBO_BONUS` +10/15 %, `live_pauses` AH 0-0. |
| **`Euria`** | `site/calculs.js`, `site/stats.js`, `site/onglet-stats.js` | Garder strictement **Phase A** + dynamiques freeroll + convertisseur Freebets/Remboursés. Ne pas réactiver `normale` en value sans validation OOS `>= 100` matchs. |
| **`cotes-boostees`** | `boosts/regle_auto.py` (188/188 accord vs IA), `boosts/jambes_auto.py`, `boosts/nuxt.py` | Ne jamais jouer les boosts sans value exacte ou couverture garantie ; ne pas payer de proxy résidentiel tant que le volume exact reste marginal. |
| **`valuebet-fr`** | `valuebet/devig.py` (`robust` sur 4 méthodes), `valuebet/budget.py` | Ne pas utiliser `valuebet/turf` (OFFLINE 15,55 % vig) ni compter sur un scan direct sans Winamax/PMU/Betclic. |
