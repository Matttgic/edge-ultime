# Serveur Contabo US & Intégration Pushover — Analyse Opérationnelle

> Analyse basée sur la configuration réelle mesurée dans [`cotes-value/docs/serveur-direct.md`](https://github.com/Matttgic/cotes-value/blob/main/docs/serveur-direct.md), [`cotes-value/docs/notifications.md`](https://github.com/Matttgic/cotes-value/blob/main/docs/notifications.md), [`cotes-value/cotes/alertes/pushover.py`](https://github.com/Matttgic/cotes-value/blob/main/cotes/alertes/pushover.py) et [`cotes-value/serveur/cotes-value-direct.service`](https://github.com/Matttgic/cotes-value/blob/main/serveur/cotes-value-direct.service).

---

## 1. Verdict sur le Serveur Contabo US Central (2 vCPU / 4 Go) : **OUI — Indispensable & Déjà Amorti (0 € de surcoût)**

Sans le serveur Contabo US, **deux tiers de l'espérance de gain des Piliers 1, 2 et 3 disparaissent** sur GitHub Actions seul :

| Critère Mesuré | GitHub Actions Seul (5–30 min) | Contabo US Central + Relais Supabase + Failover GH | Gain / Raison Technique |
|---|---|---|---|
| **Cadence de cycle & Latence** | Cron 5–10 min souvent retardé ou sauté (jusqu'à 25 min d'écart réel) | **Cycle rapide 60 s** (médiane `62 s`), cycle complet `5 min` | `30 %` des vraies values meurent en `≤ 1 min`, `55 %` en `≤ 2 min` (~0,5 pt de CLV perdu/min). |
| **Âge prix Pinnacle (`≤ 60 s`)** | Bulk cache Cloudflare (médiane `278–417 s` → rarement `≤ 60 s`) | **Sniper 2 phases** (`bulk` puis `/matchups/{id}/markets/straight` sur tout écart `≥ 2 %`) + probe `HEAD` | Fait passer l'échantillon frais de `~44 %` vers une quasi-couverture temps réel gratuitement. |
| **Processus persistants 24/7** | Impossible (jobs éphémères sans RAM conservée entre runs) | **WebSocket Polymarket CLOB** (`< 2 s`) + **SQLite WAL `quote_history` 24 h** | Indispensable pour la garde **Anti-Steam** (`valedge-fr`) et **`steam_tardif` 120 min** (corrige la troncature à 25 min). |
| **Veille Turf PMU (T-4 / T-2 / T-1)** | Cron incapable de viser `T-2 min` / `T-1 min` à la seconde | **2ᵉ service systemd dédié** (`edge-ultime-turf.service`, `Nice=10`, `< 80 Mo RAM`) | Seulement `23 %` du pool est posé à T-4 contre `41 %` à T-1 : décider trop tôt coûte l'edge. |
| **Géolocalisation IP** | IP US aléatoires | **IP US stable** : acceptée par **Pinnacle** (bloqué en Allemagne), **FanDuel OH**, **DraftKings NJ** | Zéro proxy payant pour les Props US ; **3 relais Supabase gratuits** pour les books bloqués (`betfair-relais` Irlande `eu-west-1`, `unibet-relais` et `france-relais` Paris `eu-west-3`). |
| **Consolidation & Empreinte** | 3 dépôts qui interrogent les mêmes APIs chacun de leur côté | **1 seul collecteur partagé** (`~300 Mo / 4 Go RAM`) + bail anti-split-brain `14 min` | Réduit fortement les HTTP 429/403 (Kambi PMU, Unibet DataDome) et économise la bande passante. |

### Architecture Recommandée sur le VPS (2 Services Systemd Isolés)

1. **`edge-ultime.service`** (`Nice=5`, ~220 Mo RAM) :
   - Boucle `60 s` (sources jouées + Sniper Pinnacle Phase 2 + Anti-Steam SQLite WAL + Pushover **fast-path avant git push**).
   - Cycle complet `5 min` (toutes sources observées, Milieux Euria Phase A, EP+2/Dérivés Dixon-Coles & Markov, Props US, Règlement 5 sources gratuites + NHL Official API, heartbeat `serveur_direct.json`).
   - Reprise de secours : si le push Git échoue pendant `14 min` (`BAIL_S`), le serveur se met en pause et **GitHub Actions reprend automatiquement à `15 min`** (zéro doublon d'alerte). Monitoring externe par **Healthchecks.io**.
2. **`edge-ultime-turf.service`** (`Nice=10`, ~80 Mo RAM) :
   - Planificateur événementiel sur les heures exactes de départ PMU (`specialisation=INTERNET`) : snapshots automatiques à **T-30 / T-10 / T-4 / T-2 / T-1**.
   - **Mode observation paper obligatoire** pendant 4 semaines (`0 €` engagé) pour mesurer la dilution de l'argent tardif sur `couple_CG_1.30`, `couple_CP_1.30`, `sp_P_1.05` et `sp_G_1.10`.
3. **Limites honnêtes à respecter** :
   - **Aucune automatisation de clics/paris** sur les bookmakers ANJ ou PMU (contraire aux CGU, risque de clôture).
   - **Créneau nocturne (`01 h – 10 h` heure de Paris)** : environ `70 %` des vraies values `≤ 60 s` arrivent la nuit (ligues US + ouverture marchés). Contabo continue de collecter et d'enregistrer la CLV, tandis que Pushover filtre le bruit via les Heures Calmes et prépare le **Récap Matinal à 07h45**.

---

## 2. Intégration Pushover — Routage à 4 Niveaux (~5 € Unique, 10 000 Messages/Mois)

Pushover reste le canal mobile le plus rapide et le plus fiable (déjà intégré dans `cotes-value/cotes/alertes/pushover.py` avec `ttl = 86 400 s` max jusqu'au coup d'envoi, déduplication stricte sur 3 jours, et liens cliquables). Voici la matrice optimisée pour le système unifié :

| Niveau | Priorité API | Son | Qui Déclenche ? | Heures Calmes (`23h30–07h30`) | Règle d'Envoi & Expirabilité |
|---|---|---|---|---|---|
| **Niveau 1 — Urgence Haute** | `priority = 1` | `cashregister` | • **Milieux Dynamiques Freeroll** (`hors_100 >= 0`)<br>• **Boosts Couverts** garantis (`1/c + Σ 1/couv < 1`)<br>• **Value Sports Prioritaires** (`ecart >= 10 %` ou `>= 2` sources, `age_pin <= 60 s`) | **Ignorées** (réveille uniquement pour freeroll ou très haute EV) | Envoi fast-path (`< 2 s` après détection), revérif live Unibet (`verif_unibet.py`) & Sniper Pinnacle juste avant envoi. |
| **Niveau 0 — Standard Jouable** | `priority = 0` | `pushover` | • **Value Sports ≤ 60 s** (`4–9,9 %`)<br>• **Props US Exact Consensus**<br>• **Milieux Euria Phase A** (`EV >= 1 %`)<br>• **Football EP+2** & Dérivés validés | **Respectées** (livraison silencieuse dans la boîte au réveil) | `ttl = coup_d_envoi` (max 24 h) pour ne jamais perdre une alerte de nuit ; plafond 5 % ticket / 5 % match vérifié avant envoi. |
| **Niveau 0 — Express Turf** *(Post-validation T-1)* | `priority = 0` | `bike` | • **Turf PMU Couplés / SP UK** à **T-2 / T-1** *(désactivé tant que la porte paper 4 sem n'est pas franchie)* | Respectées | **`ttl = 90 s`** : expire automatiquement juste avant le départ de la course (aucune alerte périmée). |
| **Niveau −1 — Silencieux & Récap** | `priority = -1` | `none` | • **Statut Vivant** (`Cote baissée` / `Plus jouable`)<br>• **Récap Matinal 07h45** (values nocturnes encore au-dessus de `cote_min_jeu` + Défis + Grilles reports ≥ 2 000 €)<br>• **Santé / Dérive** (`derive.py`, `Healthchecks.io`) | Respectées | Zéro distraction ; garde le téléphone propre et trace les pannes silencieuses HTTP 200. |

### Boucle d'Exécution & Preuve Réelle (`html = 1`)
Chaque alerte Pushover embarque deux outils essentiels :
1. **Lien profond direct vers le match** chez le bookmaker (`cotes/liens.py`, ouvrant directement l'app mobile Winamax, PMU, Unibet, Betclic ou NetBet).
2. **Barre de réponse 1-tap `Joué · Refusé · Plafonné · Disparu`** (`#notifications?journal=<id>&r=...`) qui enregistre la **cote réellement obtenue**, mesure l'écart avec la `clv_jouable` (`+3 min`), et déclenche automatiquement une alerte de **limitation ANJ** dès qu'un bookmaker plafonne `≥ 3` mises et `≥ 30 %` des tentatives.
