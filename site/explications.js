/**
 * Dictionnaire complet des explications contextuelles (« i ») pour Edge Ultime.
 * Chaque clé référencée par `data-info="..."` dans index.html ou app.js doit exister ici.
 */

export const EXPLICATIONS = {
  // === MASTHEAD & KPIs ===
  kpi_capital: {
    cat: "Capital & Structure",
    titre: "Capital initial de 1 000 € multi-poches",
    texte: "Le capital de 1 000 € n'est jamais bloqué sur un seul site. Il est fractionné dès le Jour 1 entre 5 comptes ANJ (PMU 350 €, Unibet/PSEL 200 €, Winamax 200 €, Betclic 120 €, NetBet 80 €) et 50 € de réserve liquide pour rééquilibrer les soldes gagnants sans manquer une cote.",
    preuve: "Plafond strict de 5 % par match (Union-Find multi-books) et 5 % par ticket."
  },
  kpi_profil_b: {
    cat: "Simulation Monte-Carlo",
    titre: "Profil B — Optimal Max-Sharpe (6 Piliers)",
    texte: "Combine les 6 piliers prouvés sur 10 000 trajectoires Monte-Carlo bootstrap (seed 20261208) : Value Sports ≤ 60 s (Kelly 1/8), Turf PMU plafonné à 2 €/pari (22/jour, avec décote prudente de 50 % pour l'argent tardif), Props US exact-consensus, Milieux Euria Phase A, Football EP+2 / Dérivés et Promos/Boosts couverts.",
    preuve: "30 j : +158,9 € moy. (P(>0) 75,0 %) · 365 j : +2 678,6 € moy. / +2 483,7 € méd. (P(>0) 98,8 %, Sharpe 2,473)."
  },
  kpi_profil_a: {
    cat: "Simulation Prudent Jour 1",
    titre: "Profil A — Prudent Jour 1 (sans Turf réel)",
    texte: "Profil actif pendant les 4 premières semaines obligatoires : il exclut toute mise réelle sur le Turf tant que la veille papier T-2 / T-1 n'a pas confirmé la tenue de l'edge face aux mises de dernière minute. Zéro exposition au risque de dilution PMU dès le démarrage.",
    preuve: "30 j : +45,8 € moy. · 180 j : +294,4 € · 365 j : +661,5 € moy. (P(>0) 95,0 %, Sharpe 1,708)."
  },
  kpi_sharpe: {
    cat: "Risque & Diversification",
    titre: "Pourquoi le Sharpe passe à 2,473 en multi-piliers ?",
    texte: "Un seul pilier (Value P1 seul = Sharpe 0,895 ; Turf P2 seul = 1,584) subit de longs creux quand sa variance s'exprime. En combinant des sources empiriquement décorrélées voire négativement corrélées au quotidien (ex. P1 Value × P4 Milieux = −0,228 ; P2 Turf × P4 Milieux = −0,211), la volatilité totale chute pour une même espérance.",
    preuve: "Drawdown P95 sur 30 j limité à 328,60 € sur 1 000 € de capital (P(DD > 50 %) = 0,12 %)."
  },
  kpi_p95_dd: {
    cat: "Gestion du Risque",
    titre: "Drawdown Médian vs P95 (pire scénario 5 %)",
    texte: "Le Drawdown mesure la plus forte baisse entre un sommet de bankroll et le creux suivant durant toute la période simulée. La médiane reflète un parcours typique ; le P95 donne le seuil atteint dans les 5 % pires tirages sur 10 000.",
    preuve: "Profil B à 30 j : DD médian 157,9 € | DD P95 328,6 €. À 365 j (capitalisation) : DD médian 679,6 € | DD P95 1 252,9 €."
  },
  kpi_infra: {
    cat: "Coût Opérationnel",
    titre: "Infrastructure à 0 €/mois supplémentaire",
    texte: "L'architecture exploite des briques déjà acquises ou gratuites : votre VPS Contabo US (déjà payé), 3 relais Edge Functions Supabase (Paris & Irlande gratuits), Cloudflare Pages/D1/KV gratuit, GitHub Actions failover 10 min gratuit, et Pushover (~5 € en licence unique pour 10 000 msg/mois).",
    preuve: "Aucune API payante nécessaire avant d'atteindre 2 000 € de capital (seuil PinnFeed 49 USD/mois)."
  },

  // === CHAPITRE 01 : SIMULATEUR ===
  sim_controles: {
    cat: "Paramètres Interactifs",
    titre: "Comment interpréter les contrôles du simulateur ?",
    texte: "Horizon bascule entre les métriques exactes à 30 j, 180 j et 365 j issues du fichier results/backtest_1000eur.json. Le sélecteur de Profil affiche les 6 stratégies et éclate les contributions par pilier. Le curseur Capital ajuste proportionnellement les piliers scalables (Sports/Milieux/EP+2) tout en plafonnant réalistement le Turf (impact de pool à ~5 €/pari max) et les Promos ANJ.",
    preuve: "Reproduit exactement la logique de portfolio.py : roadmap_capital(1000 → 10000 €)."
  },
  sim_fan_chart: {
    cat: "Courbe d'Éventail Monte-Carlo",
    titre: "Lecture de l'éventail P5 – P95 sur 365 jours",
    texte: "La ligne centrale vert pin trace la trajectoire médiane (50ᵉ percentile). La bande intérieure soutenue couvre P25 à P75 (50 % des cas centraux). L'enveloppe extérieure couvre P5 à P95 (90 % des 10 000 simulations). Passez la souris ou touchez un point du graphe pour lire les quantiles exacts à ce jour.",
    preuve: "Profil B au jour 365 : P5 = +534,0 € · P25 = +1 562,7 € · Médiane = +2 483,7 € · P75 = +3 600,7 € · P95 = +5 536,3 €."
  },
  sim_piliers_bar: {
    cat: "Ventilation par Pilier",
    titre: "Poids de chaque moteur dans la performance",
    texte: "Visualise la contribution nette en euros de chaque pilier sur le profil et l'horizon sélectionnés. On distingue clairement pourquoi le Turf plafonné (P2) amortit la variance du départ tandis que le Value Sports (P1), les Milieux Phase A (P4), l'EP+2 (P5) et les Promos (P6) accélèrent dès que la bankroll grossit.",
    preuve: "Pour Profil B sur 30 j (+158,9 €) : P1 +35,9 €, P2 +75,9 €, P3 +9,3 €, P4 +8,8 €, P5 +13,6 €, P6 +15,5 €."
  },
  sim_pinnfeed: {
    cat: "Seuil API Payante",
    titre: "Seuil de rentabilité PinnFeed (49 USD/mois ≈ 45 €)",
    texte: "Le flux gratuit Sniper 2 phases (Contabo + /matchups/{id}/markets/straight) suffit jusqu'à ~1 500–2 000 € de capital. Passer à PinnFeed (49 USD/mois) n'est rationnel qu'à partir de ~2 000 € de bankroll, où les flux Sports/Milieux dépassent ~135 €/mois attendus.",
    preuve: "À 1 000 €, payer 45 €/mois consommerait ~67 % du flux Sports+Milieux+EP+2 (+67,5 €/mois)."
  },
  col_profil: {
    cat: "Glossaire Tableau",
    titre: "Profils comparés dans la simulation",
    texte: "Compare 2 benchmarks mono-pilier (P1 Value seul, P2 Turf seul) à 3 allocations intégrées : Profil A (sans Turf réel), Profil B (Optimal Max-Sharpe avec décote Turf −50 %), Profil B Stress (−70 % d'edge Turf pour tester la résilience) et Profil C (Kelly 1/4 + Turf 3 € après la Porte 3).",
    preuve: "Tous utilisent exactement les séries quotidiennes empiriques de chacun des 6 piliers."
  },
  col_gain_moy: {
    cat: "Métrique",
    titre: "Gain moyen attendu",
    texte: "Moyenne arithmétique des gains finaux sur les 10 000 tirages Monte-Carlo à l'horizon choisi. En régime de capitalisation, la moyenne dépasse la médiane car les très bonnes trajectoires croissent géométriquement.",
    preuve: "Profil B à 365 j : +2 678,62 € en moyenne vs +2 483,70 € en médiane."
  },
  col_gain_med: {
    cat: "Métrique",
    titre: "Gain médian (P50)",
    texte: "Le résultat exactement au milieu des 10 000 trajectoires : une simulation sur deux finit au-dessus, une sur deux en-dessous. C'est l'indicateur le plus honnête pour un joueur individuel.",
    preuve: "Profil A : +600,64 € · Profil B : +2 483,70 € · Profil C : +4 900,07 € à 365 jours."
  },
  col_ic_90: {
    cat: "Métrique",
    titre: "Intervalle P5 – P95 (90 % des scénarios)",
    texte: "Bornes basse (5e percentile) et haute (95e percentile) : 9 trajectoires simulées sur 10 terminent dans cet intervalle. Si P5 est positif à 365 j (+533,97 € sur le Profil B), cela signifie que même dans le 5 % inférieur des cas, l'année reste bénéficiaire.",
    preuve: "Benchmark P1 seul à 365 j a un P5 à −180,22 €, contre +533,97 € pour le Profil B complet."
  },
  col_proba_pos: {
    cat: "Métrique",
    titre: "Probabilité de gain positif P(> 0)",
    texte: "Pourcentage des 10 000 simulations affichant un capital final strictement supérieur à 1 000 € à la fin de la fenêtre. Elle croît vite avec la durée grâce à la loi des grands nombres et au nombre de paris indépendants.",
    preuve: "Profil B : 75,02 % à 30 j → 96,17 %+ à 180 j → 98,83 % à 365 j."
  },
  col_dd_p95: {
    cat: "Métrique",
    titre: "Drawdown max Médian & P95",
    texte: "Plus grande chute subie depuis un plus-haut historique au cours de l'horizon. Vérifiez toujours que le P95 reste psychologiquement et financièrement supportable avant d'augmenter les mises.",
    preuve: "Dans Profil C (Kelly 1/4), le DD P95 à 365 j atteint 2 415,96 € (d'où la Porte 3 obligatoire avant activation)."
  },
  col_sharpe: {
    cat: "Métrique",
    titre: "Ratio de Sharpe annualisé",
    texte: "Mesure le rendement ajusté du risque : moyenne des rendements quotidiens multipliée par √252 (ou √365 selon calendrier continu) divisée par leur écart-type. Au-delà de 2,0 sur données hors échantillon est considéré comme très robuste.",
    preuve: "Profil B atteint 2,473 contre 0,895 pour le Value Betting seul et 1,584 pour le Turf seul."
  },

  // === CHAPITRE 02 : 6 PILIERS ===
  pilier_p1: {
    cat: "Pilier 1 · Cœur Sport",
    titre: "Value Betting Pré-Match ANJ (≤ 60 s & Sniper 2 Phases)",
    texte: "Exploite les retards de mise à jour des bookmakers français (PMU, Unibet, Betclic, Winamax, NetBet) par rapport au prix juste Pinnacle dévigé (Power) et aux bourses sharp (Matchbook, Smarkets). Condition vitale : rejeter tout signal dont le prix Pinnacle a > 60 s sans double confirmation sharp.",
    preuve: "343 paris joués (full) : +17,08 % ROI, CLV +6,18 % ± 1,73 % | OOS post-20/11 (31 paris) : CLV +3,53 % ± 3,06 % | VPS déc. (18 paris) : +3,39 % ± 2,17 %."
  },
  pilier_p2: {
    cat: "Pilier 2 · 0 Limitation",
    titre: "Turf PMU Parimutuel (Couplés & Simple Placé)",
    texte: "Modèle conditionnel Benter à 30 variables + Harville escompté (λ₂=0,76, λ₃=0,62) sans fuite temporelle sur l'API PMU Internet (TRJ ~87,5–89,9 %, jamais OFFLINE). Cible uniquement les paris validés hors échantillon : Couplé Gagnant (CG ≥ 1,30), Couplé Placé (CP ≥ 1,30), SP Placé (≥ 1,05) et SP Gagnant (≥ 1,10). Aucune limitation de compte ANJ.",
    preuve: "Holdout 2024–25 (31 000 courses, pools finaux) : CG +15 % (z 3,7), CP +10 % (z 3,2), SP P +11 % (z 2,4). Portefeuille plafonné 22/j : 4 722 paris en 2026 (+18,72 % ROI)."
  },
  pilier_p3: {
    cat: "Pilier 3 · Haute EV / Haute Surveillance",
    titre: "Props Joueurs NBA & NHL (Consensus US Strict)",
    texte: "Détecte les écarts sur points/rebonds/passes/tirs joueurs entre les bookmakers américains sharp (FanDuel OH, DraftKings NJ, Pinnacle) et les books Kambi/ANJ (PMU, Unibet). Risque très élevé de limitation ANJ : à réserver strictement au consensus exact multi-sources et en excluant les buteurs foot (vig 20–30 %).",
    preuve: "148 paris papier cotes-value : CLV +3,23 % | 16 réglés props_us cotes-lab : +62,95 € pour 233,22 € misés (+26,99 % ROI, z 1,48)."
  },
  pilier_p4: {
    cat: "Pilier 4 · Couvertures & Phase A",
    titre: "Milieux Euria Phase A & Dynamiques Freeroll",
    texte: "Joue un marché en 2 jambes encadrant une ligne centrale (ou couvrant partiellement un pari ouvert). En Phase A stricte (¼ Kelly, risque hors-milieu ≤ 1,5 % BR et ≥ −20 €, cote min ≥ 1,35), ne retient que les 2 lignes exactes Pinnacle/Échanges et Poisson Foot Total calibré — jamais la loi normale ni le hockey Poisson.",
    preuve: "Audit 19 730 épisodes : normale non calibrée = −384,78 € (−6,52 % sur 206 matchs) ; exact Pinnacle EV>0 = +61,99 € (+9,68 % ROI sur 14 matchs) ; Phase A stricte = +4,21 % ROI."
  },
  pilier_p5: {
    cat: "Pilier 5 · Règles & Dérivés",
    titre: "Football Early Payout +2 & Dérivés Modèles",
    texte: "Capture l'avantage structurel gratuit offert par Winamax (EP+2) et Betclic (EarlyWin +2) qui payent un pari 1N2 gagnant dès 2 buts d'avance sans surcoût, estimé exactement par programmation dynamique Dixon-Coles (~+1,5 % à +4 % d'edge). Complété par la chaîne hiérarchique Markov Tennis (corrigée Bo3/Bo5) sur marchés dérivés absents chez Pinnacle.",
    preuve: "regles_speciales cotes-lab : +35,77 % sur 3 premiers réglés ; Tennis Abandon retiré tant que le bug de signe > 2,00 n'est pas réécrit."
  },
  pilier_p6: {
    cat: "Pilier 6 · Cashflow Régulier",
    titre: "Promos, Freebets SNR, Défis, Boosts Couverts & Grilles",
    texte: "Extraction mécanique sans exposition directionnelle : conversion de Freebets à 70–75 % de valeur cachée (SNR), résolution de défis hebdomadaires, boosts uniquement lorsqu'ils sont arithmétiquement couverts en arbitrage (1/c + Σ 1/couv < 1) ou EV ≥ +5 % Pinnacle, et grilles uniquement sur reports Winamax ≥ 2 000 € / pactoles FDJ.",
    preuve: "À 1 000 €, rapporte un flux régulier d'environ +15,5 €/mois presque sans variance, contre −6,6 % ROI sur 979 boosts joués à l'aveugle."
  },
  p1_oos: {
    cat: "Rigourosité Statistique",
    titre: "Pourquoi séparer Pré-20/11 et Post-20/11 (OOS) ?",
    texte: "Les paris antérieurs au 03/12 (et surtout pré-20/11) ont servi à découvrir et ajuster les seuils par bookmaker : leur +16,55 % de ROI est donc naturellement optimiste (biais d'échantillon). Seuls les paris post-20/11 (OOS) et l'ère VPS P3 mesurent le véritable avantage reproductible sans réajustement.",
    preuve: "OOS post-20/11 (n=31) : +22,0 % ROI, +3,53 % CLV | P3 VPS (n=18) : +18,08 % ROI, +3,39 % CLV."
  },
  p1_clv_jouable: {
    cat: "Vérification Terrain",
    titre: "CLV Détection vs CLV Jouable (+3 min)",
    texte: "La Closing Line Value (CLV) à l'instant de l'alerte surestime ce qu'un humain obtient réellement s'il clique 30 à 180 secondes plus tard : 30 % des values disparaissent sous 1 min et 55 % sous 2 min (~0,5 pt/min perdu). Seule la `clv_jouable` mesurée +180 s après détection juge si un bookmaker reste prenable.",
    preuve: "Exemple mesuré : Betclic à +4 % d'écart chute à −16,1 % ROI jouable après +5 min → seuil relevé à ≥ 10 % (ou ≥ 6 % sniper)."
  },
  p1_books: {
    cat: "Performance par Bookmaker",
    titre: "Dispersion historique par bookmaker ANJ",
    texte: "PMU (216 paris : +21,77 % ROI, CLV +6,63 %) et Unibet (61 paris : +22,34 %, CLV +3,79 %) concentrent l'essentiel du volume et de la marge jouable. Betclic affiche une CLV théorique de +8,26 % mais −6,59 % réalisé car ses cotes chutent très vite si l'écart n'est pas ≥ 6–10 %. Winamax est très rare mais excellent (+25,6 %, n=4).",
    preuve: "La vérif live Unibet pré-Pushover évite d'envoyer les 20–30 % d'alertes déjà disparues."
  },
  p2_gate: {
    cat: "Sécurité Capital Turf",
    titre: "Pourquoi un haircut de −50 % et une porte paper 4 semaines ?",
    texte: "Sur le PMU, seulement 23 % des enjeux sont enregistrés à T-4 min, 33 % à T-2 min et 41 % à T-1 min avant le départ : l'argent tardif des syndicats écrase souvent les rapports probables trop optimistes lus à T-15 ou T-4. Le backtest 2024–25 étant sur pools finaux, on divise son edge par 2 (−50 %) en simulation et on exige 4 semaines live T-2/T-1 avant d'engager 1 € réel.",
    preuve: "À T-30, les couplés affichent −16 % ROI malgré une forte value sur papier : la discipline horaire T-2/T-1 est vitale."
  },
  p2_harville: {
    cat: "Mathématique Hippique",
    titre: "Harville Escompté & Vraie Formule Couplé Placé PMU",
    texte: "La formule de Harville standard sous-estime la 2ᵉ et 3ᵉ place des outsiders (favori-longshot bias). L'escompte de Lo & Bacon-Shone élève les probabilités résiduelles à λ₂=0,76 et λ₃=0,62 APRÈS avoir tiré le gagnant (et jamais avant la 1re place comme dans le bug de cotes-lab). Le Couplé Placé PMU est calculé en moyennant exactement sur tous les 3ᵉ chevaux possibles.",
    preuve: "Correctif implémenté dans math_utils.harville_place_probs() et vérifié par tests unitaires."
  },
  matrice_corr: {
    cat: "Diversification Empirique",
    titre: "Lecture de la matrice de corrélation",
    texte: "Mesure la corrélation de Pearson entre les rendements journaliers des piliers sur leurs jours communs d'activité. Des valeurs négatives ou proches de 0 (P1×P2 = −0,019 sur 64 j ; P1×P4 = −0,228 sur 14 j ; P2×P4 = −0,211 sur 15 j) prouvent que les creux d'un pilier ne coïncident pas avec ceux des autres.",
    preuve: "Seule corrélation positive modérée : P3 Props × P4 Euria (+0,297 sur 10 j), tous deux exposés au basket NBA."
  },

  // === CHAPITRE 03 : AUDIT 7 DÉPÔTS ===
  repo_cotes_value: {
    cat: "Dépôt 1/7 · Squelette Production",
    titre: "Matttgic/cotes-value — Le Référentiel Principal",
    texte: "Dépôt le plus mûr et le plus rigoureux (8 064 paris historisés, CI complète, diagnostics statistiques hebdomadaires). On en reprend intégralement simulation.py, le contrôle de conformité, la détection de dérive HTTP 200 silencieuse, les règlements textuels ANJ (pulsescore.py + docs/reglements/), le daemon 60 s et Pushover.",
    preuve: "Point faible résolu ici : son client bulk Pinnacle était caché 905 s sur Cloudflare ; on lui greffe le Sniper 2 phases de valedge-fr."
  },
  repo_valedge_fr: {
    cat: "Dépôt 2/7 · Temps Réel & Edge",
    titre: "Matttgic/valedge-fr — L'Accélérateur Technique",
    texte: "Contient les meilleures briques d'ingénierie basse latence : Sniper Pinnacle 2 phases (/markets/straight à la volée), découpage récursif Kambi PMU à 1 950 offres (vs plafond 2 000), fix NHL OT+SO et Basket QT1, déduplication Unibet/PSEL, garde Anti-Steam SQLite WAL 24 h et frontend Edge Workers KV + D1.",
    preuve: "À noter : valedge-fr seul sur GitHub Actions 10 min rate la fenêtre 60 s ; sur Contabo 60 s, son sniper tourne à plein régime."
  },
  repo_turf: {
    cat: "Dépôt 3/7 · Moteur Hippique",
    titre: "Matttgic/turf — L'Usine PMU Parimutuel",
    texte: "Pipeline quantitatif complet sur 509 321 partants 2026 + holdout 2024–25 (31 000 courses, 344 000 partants). Valide hors échantillon les couplés CG/CP ≥ 1,30 et SP P/G tout en démontrant que Simple Gagnant forme (+0,4 %), placemod_P_trot (+0,6 %), ZEturf (−8/−13 %) et steam PMU (−8,8 %) perdent.",
    preuve: "Conserve LogitConditionnel L2=20 sans fuite + matrice_cg + SportingLife UK/IE + simulation d'impact de mise."
  },
  repo_cotes_lab: {
    cat: "Dépôt 4/7 · R&D Stratégies",
    titre: "Matttgic/cotes-lab — Les Modèles Dérivés & Leçons de Code",
    texte: "Apporte Dixon-Coles Foot + EP+2 DP, la chaîne Markov Tennis exacte, les Props US (FanDuel/DK + NegBin), l'API Betfair Irlande et les reports de Grilles Winamax. Mais l'audit y a révélé 4 bugs critiques (Harville 1ʳᵉ place, Bo3 en Grand Chelem, signe Tennis Abandon, Freebets comptés en cash) tous patchés ici.",
    preuve: "mutualise_fdj brute perd −89,95 % sur 222 grilles sans filtre : restreindre strictement aux reports Winamax ≥ 2 000 €."
  },
  repo_euria: {
    cat: "Dépôt 5/7 · Milieux & Promos",
    titre: "Matttgic/Euria — Milieux Phase A & Freebets",
    texte: "Fournit l'interface analytique et les formules d'encadrement des milieux. Les données (19 730 épisodes) montrent qu'il faut limiter la prise au seul régime Phase A (¼ Kelly, 1,5 % max hors-milieu, 2 lignes exactes Pinnacle/Poisson Foot calibré) + dynamiques freeroll (hors ≥ 0) + convertisseur Freebets SNR.",
    preuve: "Élimine définitivement la loi normale (−384,8 €), les échelles < 1,25 (68 % des pertes), Polymarket seul et Hockey Poisson."
  },
  repo_cotes_boostees: {
    cat: "Dépôt 6/7 · Boosts ANJ",
    titre: "Matttgic/cotes-boostees — La Preuve par l'Audit",
    texte: "Expérience décisive sur 979 boosts réglés : jouer les cotes boostées à l'aveugle perd −6,6 % (−641,50 €), et plus la hausse promise est grande (≥ +30 %), plus la perte est lourde (−33,1 %). On réutilise uniquement regle_auto.py (188/188 accord vs IA) et la détection de boosts arithmétiquement couverts (gain garanti).",
    preuve: "Élimine aussi l'usage du proxy résidentiel payant Bright Data qui grevait la rentabilité marginale."
  },
  repo_valuebet_fr: {
    cat: "Dépôt 7/7 · Python Stdlib",
    titre: "Matttgic/valuebet-fr — Outils Maths & Garde-Fou Offline",
    texte: "Code Python 100 % bibliothèque standard avec 4 méthodes de devigging (power, shin, multiplicative, additive + mode robust), matching bilingue strict et tracking de budget The Odds API. A aussi servi de contre-exemple vital : 4 712 marchés scannés en direct sans Winamax/PMU ni Sniper donnent 0 opportunité, et le Turf OFFLINE subit 15,55 % de vig.",
    preuve: "Seul `valuebet/devig.py` et `budget.py` sont retenus ; le module turf OFFLINE est banni."
  },

  // === CHAPITRE 04 : CONTABO & PUSHOVER ===
  contabo_verdict: {
    cat: "Décision Infrastructure",
    titre: "Pourquoi Contabo US (2 vCPU / 4 Go) est indispensable",
    texte: "GitHub Actions souffre d'un délai de cron variable de 5 à 25 minutes sans RAM persistante entre les runs, ratant ~56 % des opportunités < 60 s et rendant impossible l'Anti-Steam glissant ou la précision T-2/T-1 sur les courses PMU. Comme votre Contabo US Central est déjà payé, l'utiliser en collecteur maître fait passer l'empreinte latence de ~8 min à 62 s pour 0 € de plus.",
    preuve: "Empreinte totale des 2 services : ~300 Mo sur 4 Go de RAM (< 8 % RAM), CPU moyen < 5 %."
  },
  contabo_service_main: {
    cat: "Service Systemd 1/2",
    titre: "edge-ultime.service (Nice=5 · ~220 Mo RAM)",
    texte: "Tourne 24/7 avec durcissement systemd, tuant proprement tout sous-processus bloqué par os.killpg(SIGKILL). Boucle rapide toutes les 60 s : scan des sources jouées, Sniper Pinnacle Phase 2, mise à jour du buffer Anti-Steam SQLite WAL, vérification live Unibet pré-alerte et envoi Pushover fast-path AVANT le git push.",
    preuve: "Toutes les 5 min : cycle complet multi-piliers (Euria Phase A, EP+2/Dérivés, Props US, Règlement 5 sources gratuites + NHL)."
  },
  contabo_service_turf: {
    cat: "Service Systemd 2/2",
    titre: "edge-ultime-turf.service (Nice=10 · ~80 Mo RAM)",
    texte: "Démon événementiel léger qui lit chaque matin le programme R×C PMU (`specialisation=INTERNET`) et arme des réveils exacts à T-30, T-10, T-4, T-2 et T-1 minutes avant chaque départ. Mesure en silence la dérive des cotes probables face à l'argent tardif pendant la Porte 1 (4 semaines paper) puis émet les alertes express `ttl=90s`.",
    preuve: "Totalement isolé du service Sports pour ne jamais retarder la boucle 60 s durant les départs groupés."
  },
  contabo_bail: {
    cat: "Haute Disponibilité",
    titre: "Bail anti-split-brain (14 min) & Healthchecks.io",
    texte: "Pour éviter qu'un serveur planté ET GitHub Actions ne déclenchent des alertes en double, le VPS écrit un `heartbeat` dans `serveur_direct.json`. Si le VPS échoue à pousser pendant 14 min (`BAIL_S`), il suspend ses propres alertes et GitHub Actions reprend automatiquement à la 15ᵉ min. Healthchecks.io alerte si le battement s'arrête.",
    preuve: "Pattern éprouvé en production dans cotes-value/docs/serveur-direct.md."
  },
  contabo_relais: {
    cat: "Géolocalisation IP",
    titre: "IP US stable + 3 relais Supabase gratuits (EU)",
    texte: "L'IP US de Contabo est directement acceptée par Pinnacle, FanDuel Ohio et DraftKings New Jersey sans aucun proxy payant. Pour les bookmakers/bourses géo-restreints depuis les US, 3 Edge Functions Supabase gratuites assurent le relais léger : `betfair-relais` (eu-west-1 Irlande), `unibet-relais` et `france-relais` (eu-west-3 Paris) + réchauffeur Pinnacle.",
    preuve: "Coût réseau total : 0 €/mois en restant bien sous le quota gratuit Supabase (500k invocations/mois)."
  },
  contabo_nuit: {
    cat: "Cycle Nocturne",
    titre: "70 % des vraies values arrivent entre 01 h et 10 h (Paris)",
    texte: "L'ouverture des cotes US (NBA/NHL) et la faible réactivité nocturne des équipes ANJ concentrent ~70 % des vraies values ≤ 60 s entre 01 h et 10 h heure de Paris. Contabo continue de collecter et d'archiver la CLV toute la nuit, mais les Heures Calmes Pushover (`23h30–07h30`) évitent le réveil et compilent le Récap Matinal à 07h45.",
    preuve: "Seuls les freerolls Euria (`hors >= 0`) et boosts couverts à gain garanti utilisent `priority=1`."
  },
  pushover_matrice: {
    cat: "Notifications Mobiles",
    titre: "Routage Pushover à 4 niveaux (`ttl=86400`, `html=1`)",
    texte: "Évite la fatigue d'alerte grâce à une séparation stricte : Niveau 1 (`priority=1`, son `cashregister`, perce les heures calmes pour freerolls / boosts couverts / gros écarts vérifiés live) ; Niveau 2 (`priority=0`, values/props/Euria/EP+2 standards) ; Niveau 3 (`priority=0`, `ttl=90s` Turf T-1 après Porte 1) ; Niveau 4 (`priority=-1`, récap 07h45, mises à jour statut et santé).",
    preuve: "Coût unique ~5 € (licence iOS/Android), 10 000 messages gratuits/mois, déduplication 3 jours."
  },
  pushover_verif_live: {
    cat: "Qualité d'Alerte",
    titre: "Pré-vérification live `verif_unibet.py` avant sonnerie",
    texte: "Entre le calcul de la boucle et l'envoi au téléphone, une cote anormale peut déjà être suspendue (erreur HTTP 410) ou rabaissée. Pour les alertes prioritaires Unibet/ANJ, Contabo relit instantanément la page marché via le relais Paris AVANT de pousser sur Pushover : si le marché a bougé ou disparu, l'alerte est silencieusement abandonnée.",
    preuve: "Empêche le syndrome de la fausse urgence sur téléphone et protège la concentration."
  },
  pushover_journal: {
    cat: "Boucle de Preuve",
    titre: "Liens profonds & Journal 1-tap (`Joué · Refusé · Plafonné · Disparu`)",
    texte: "Chaque alerte Pushover intègre le lien profond vers le match chez l'opérateur (ouvrant directement l'app bookmaker) et 4 actions 1-clic (`#notifications?journal=<id>&r=...`). En un tap, vous enregistrez votre statut d'exécution et votre cote obtenue pour mesurer la CLV réelle vs la `clv_jouable` (+3 min).",
    preuve: "Permet de distinguer les pertes de vitesse (Disparu) des restrictions de compte (Plafonné)."
  },
  pushover_limitation: {
    cat: "Survie des Comptes",
    titre: "Détecteur automatique de limitation ANJ",
    texte: "Dès que vos retours 1-tap `Plafonné` sur un bookmaker donné atteignent au moins 3 paris ET 30 % des tentatives sur la fenêtre glissante, le système passe le compte en alerte limitation : il ajuste l'arrondi à l'euro strict, bascule les dérivés risqués (Props) vers d'autres poches et préserve l'historique.",
    preuve: "Détection objective directement issue de votre usage réel plutôt qu'à l'aveugle."
  },

  // === CHAPITRE 05 : 22 PIÈGES & BUGS ===
  pieges_intro: {
    cat: "Hygiène Quantitative",
    titre: "Pourquoi exposer les 22 pièges sans rien cacher ?",
    texte: "Dans les paris sportifs et le turf, presque tous les résultats miraculeux en backtest proviennent d'un des 12 biais statistiques ou d'un des 10 bugs de code/règlement documentés ci-dessous. Chaque piège listé ici a été mesuré dans nos 7 dépôts, chiffré et neutralisé par test unitaire.",
    preuve: "La liste couvre 100 % de docs/PIEGES_ET_BUGS.md sans aucun filtre."
  },
  piege_01: {
    cat: "Biais Statistique #1",
    titre: "Clôture Pinnacle figée (`cloture_figee`)",
    texte: "Cloudflare cache l'endpoint bulk de Pinnacle ~905 s : 97 % des clôtures lues moins de 5 min après la détection et 90 % entre 5 et 10 min étaient en fait EXACTEMENT le même instantané ! Cela créait le faux miracle « < 1 h » en gonflant la CLV de décembre de +1,4 % à +3,3 %.",
    preuve: "Règle : exclure de la CLV toute clôture Pinnacle dont l'écart de prix juste avec la détection est < 0,1 % et Δt < 1 200 s (20 min)."
  },
  piege_02: {
    cat: "Biais Statistique #2",
    titre: "Sélection sur prix sharp périmé (> 60 s)",
    texte: "Chercher `cote_fr > juste_sharp` sélectionne mécaniquement les moments où le cache Pinnacle a 1 à 15 min de retard après un mouvement du marché : la CLV tombe à −3,7 % entre 60 et 120 s et −2,4 % au-delà (vs +3,5 % sous 60 s). Pire, Kelly mise le plus gros sur les plus gros retards (63 % des mises post-20/11 !).",
    preuve: "Règle : exiger age_prix_pinnacle_s <= 60 (ou Sniper live /markets/straight) pour 1 source ; sinon ≥ 2 sources concordantes."
  },
  piege_03: {
    cat: "Biais Statistique #3",
    titre: "CLV à la détection vs `clv_jouable` (+3 / +5 min)",
    texte: "30 % des vraies values meurent sous 1 minute et 55 % sous 2 minutes (~0,5 pt de CLV perdu par minute). Juger une règle à T=0 est illusoire : Betclic à +4 % chute à −16,1 % de ROI jouable 5 minutes plus tard.",
    preuve: "Règle : relever systématiquement `cote_jouable` à t + 180 s (+3 min) et relever les seuils min (Betclic ≥ 10 %, ou ≥ 6 % sniper)."
  },
  piege_04: {
    cat: "Biais Statistique #4",
    titre: "Contre-steam FR (cote française qui vient de monter)",
    texte: "Quand un bookmaker français vient de monter sa cote (+1,5 % sur 10 min, ou ≥ 2 books ANJ montent sur 15 min), ce n'est presque jamais un cadeau mais le signe d'une info nouvelle ou d'une mauvaise référence Pinnacle retardataire. CLV observée : −3,5 % post-20/11 et −6,3 % en phase VPS P3.",
    preuve: "Règle : garde Anti-Steam (historique SQLite WAL 24 h) bloquant toute cote FR en hausse récente."
  },
  piege_05: {
    cat: "Biais Statistique #5",
    titre: "Surajustement / Tests multiples (12 319 règles)",
    texte: "Tester des milliers de combinaisons de filtres garantit de trouver du bruit qui brille en backtest : les Top 10/25/50 règles minées dans `cotes-value` ont fait −2,0 % / −0,9 % / −2,3 % hors échantillon ! Idem au turf avec `placemod_P_trot` qui chute de +4,7 % (2026) à +0,6 % (z 0,5) sur 2024–25.",
    preuve: "Règle : geler toute règle avant OOS, appliquer Holm/Bonferroni, et bannir la réoptimisation glissante (J_adaptative = −24,2 %)."
  },
  piege_06: {
    cat: "Biais Statistique #6",
    titre: "Corrélation intra-match / intra-journée",
    texte: "En value sports (~2,07 paris par match) ou en milieux Euria (~60 fenêtres par match), compter chaque pari comme indépendant sous-estime l'erreur-type de la moyenne de 39 % (variance ×1,9) et gonfle faussement les z-scores.",
    preuve: "Règle : toujours évaluer 1 meilleur EV par match en Euria, moyenner les CLV par match et clusteriser les IC par match/jour."
  },
  piege_07: {
    cat: "Biais Statistique #7",
    titre: "Lookahead sur les sources & auto-confirmation du Consensus",
    texte: "Compter rétrospectivement une source sharp arrivée *après* la prise de décision ajoutait +28 paris fantômes (+60 €) en backtest. De plus, compter `Consensus` comme une source supplémentaire laissait Polymarket s'auto-confirmer tout seul (−19,5 % ROI).",
    preuve: "Règle : ne compter que les REFERENCES_JOUEES réellement connues à t_decision (ou fenêtre +60 s max), jamais Consensus."
  },
  piege_08: {
    cat: "Biais Statistique #8",
    titre: "Biais favori-outsider (FLB) sur cotes > 5,0",
    texte: "Même après un devigging Power soigneux, les grosses cotes ANJ sous-performent massivement la probabilité implicite sharp : cotes 5–10 = −40 % à −80 % ROI, cotes > 10 = −45 % à −63 % malgré +7,8 % de CLV apparente. Au turf, les cotes 51+ gagnent 0,66 % contre 1,04 % implicite (−45,9 % ROI).",
    preuve: "Règle : plafonner les value bets simples à cote ≤ 5,0 (6,0 max en sniper multi-corroboré) et appliquer la calibration Power au turf (α ≈ 1,07)."
  },
  piege_09: {
    cat: "Biais Statistique #9",
    titre: "Argent tardif PMU (pools finaux vs T-4 / T-2 / T-1)",
    texte: "La masse des enjeux sur PMU arrive dans les ultimes secondes : seulement 23 % du pool est posé à T-4, 33 % à T-2 et 41 % à T-1. À T-30, les couplés affichent −16 % ROI et à T-2 l'edge apparent sur les probables est fortement dilué (souvent divisé par 2 à 4).",
    preuve: "Règle : ne jamais jouer avant T-2 / T-1, appliquer une décote de −50 % en simulation, borner à 2–5 € et passer la Porte 1 (4 sem. paper)."
  },
  piege_10: {
    cat: "Biais Statistique #10",
    titre: "Polymarket seul & faux appariements d'équipes",
    texte: "Jouer Polymarket seul comme référence donne −39 % ROI (−3,8 % CLV). En décembre, 12 gagnés contre 31 attendus (z = −4,9) provenaient d'erreurs de matching entre homonymes (CD Recoleta Paraguay ≠ Deportes Recoleta Chili, équipes réserves ou féminines).",
    preuve: "Règle : Polymarket autorisé en corroboration uniquement ; contrôle strict du genre, U21/B et pénalité sur préfixes distinctifs."
  },
  piege_11: {
    cat: "Biais Statistique #11",
    titre: "Illusion des cotes boostées & hausse inversée",
    texte: "Audit de 979 boosts ANJ : −6,6 % ROI global (−641,50 €). Plus le bookmaker vante une grosse hausse (+30 % et plus), pire est l'EV réelle (−33,1 % ROI !). Le modèle logistique sur le prior du book faisait pire que le marché brut (Brier 0,2179 vs 0,2147).",
    preuve: "Règle : ne retenir un boost que s'il est 100 % couvert en profit certain (`1/c + Σ 1/couv < 1`) ou à EV Pinnacle ≥ +5 %."
  },
  piege_12: {
    cat: "Biais Statistique #12",
    titre: "Modèles statistiques autonomes contre le marché Pinnacle",
    texte: "Sur 174 333 matchs analysés, même un bon Elo / Dixon-Coles autonome perd de −180 à −208 × 10⁻⁴ de log-loss face à Pinnacle (−6,1 % ROI en frontal) et reçoit un poids négatif dans la régression.",
    preuve: "Règle : ne jamais opposer DC/Elo au 1N2 Pinnacle ; s'en servir uniquement pour pricer les dérivés absents chez Pinnacle en ancrant leurs paramètres sur Pinnacle."
  },
  piege_13: {
    cat: "Bug Code #13 · Euria",
    titre: "Loi normale Euria à double bug (sigma mixte + 2 lignes)",
    texte: "Dans `cotes/euria.py` avant le 04/12, les 12 275 premiers milieux en loi normale ont fait −11,1 % ROI (−4,0 σ) car l'écart-type était 1,55× à 1,84× trop étroit, et l'application de `FACTEUR_SIGMA` à une seule jambe multipliait par 5× à 8× la probabilité de queue.",
    preuve: "Correction : suppression de FACTEUR_SIGMA, régression z(x) sur ≥ 5 lignes + plancher SIGMA_MIN, coupe des échelles `< 1,25` (68 % des pertes) et exclusion de la normale jusqu'à preuve OOS."
  },
  piege_14: {
    cat: "Bug Code #14 · cotes-lab",
    titre: "Harville appliqué avant la 1ʳᵉ place",
    texte: "`cotes-lab/lab/modeles/harville.py:22-24` élevait `p ** gamma` et renormalisait AVANT même le calcul de la 1re place, faussant ainsi toutes les probabilités marginales de victoire comme de place.",
    preuve: "Correction : garder `p_i` intact en 1re place selon Lo & Bacon-Shone et n'appliquer λ₂=0,76 / λ₃=0,62 qu'aux rangs 2 et 3 conditionnels (`math_utils.harville_place_probs`)."
  },
  piege_15: {
    cat: "Bug Code #15 · cotes-lab",
    titre: "Tennis Markov codé en dur à `best_of=3`",
    texte: "`cotes-lab/lab/strategies/_index.py:93` appelait la chaîne Markov en `best_of=3` même pour les Grands Chelems masculins disputés au meilleur des 5 sets, faussant recalibration et scores exacts de sets.",
    preuve: "Correction : détection automatique des 4 Grands Chelems ATP hommes (AO, RG, Wimbledon, US Open) pour forcer `best_of=5`."
  },
  piege_16: {
    cat: "Bug Code #16 · cotes-lab",
    titre: "Bonus Tennis Abandon `+0,018` de signe faux dès `cote > 2,0`",
    texte: "`regles_speciales.py:153` ajoutait +1,8 % de proba quelle que soit la cote (1,50 à 4,50). Or, avec abandon symétrique `r` après 1 set, le gain net du remboursement ANJ face à un règlement 1-set Pinnacle est `r/2 × (2 − cote)` : dès que `cote > 2,00`, l'effet est STRICTEMENT NÉGATIF !",
    preuve: "Correction : remplacer par `r/2 × (2 − cote)` exacte et désactiver sur toute cote > 1,90."
  },
  piege_17: {
    cat: "Bug Code #17 · cotes-lab",
    titre: "Table `COMBO_BONUS` gonflée & Freebets comptés en cash",
    texte: "`combo_freebets_outrights.py` supposait des bonus de +10 % (4 sél.), +15 % (5), +20 % (6) payés en cash, très au-dessus des grilles réelles ANJ (plutôt +2,5 à +7,5 % avec cotes min ≥ 1,50). Pire, `resultats.py:759` débitait −10 € de cash sur un freebet perdant.",
    preuve: "Correction : utiliser les tables officielles par bookmaker et la comptabilité SNR réelle (0 € de perte cash en cas d'échec, valeur ~70–75 %)."
  },
  piege_18: {
    cat: "Bug Code #18 · cotes-lab",
    titre: "Fenêtre `steam_tardif` tronquée à 25–30 min au lieu de 120 min",
    texte: "`steam_tardif.py` limitait `_MAX_SNAPSHOTS = 6` : avec un cycle GitHub Actions de 5 min, il ne gardait que 25 à 30 minutes d'historique au lieu des 2 heures requises pour détecter un vrai décrochage.",
    preuve: "Correction : s'appuyer sur le stockage persistant SQLite WAL 24 h de Contabo (comme `valedge-fr`) ou `_MAX_SNAPSHOTS >= 36`."
  },
  piege_19: {
    cat: "Bug Code #19 · cotes-lab",
    titre: "Handicap Live Football `0-0` & `\"timeout\"` en pause",
    texte: "Le handicap asiatique live Pinnacle repart du score courant (`0-0`), tandis que les books FR règlent sur le score final cumulé. De plus, `betconstruct.py:61` traitait un temps-mort basket (`timeout` de 60 s) comme une véritable mi-temps pour autoriser la prise live.",
    preuve: "Correction : exclure les AH live non remis à zéro, retirer `timeout` des pauses et exiger une latence < 15 s."
  },
  piege_20: {
    cat: "Bug Code #20 · cotes-lab",
    titre: "Biais de survivance CLV Turf & fuseau UTC+1 codé en dur",
    texte: "`resultats.py:710-717` n'écrivait `cote_cloture` que dans le bloc des chevaux classés (`if num_s in table:`), oubliant tous les perdants et créant un biais massif de CLV. Par ailleurs, `pmu_turf.py:29` ajoutait `UTC+1` fixe au lieu de l'heure légale `Europe/Paris`, décalant le programme l'été entre 22 h et 00 h UTC.",
    preuve: "Correction : renseigner `cote_cloture` sur 100 % des partants et utiliser `ZoneInfo(\"Europe/Paris\")`."
  },
  piege_21: {
    cat: "Bug Code #21 · Règlements Multi-Flux",
    titre: "ESPN score final vs Temps Réglementaire, troncature Kambi 2 000 & NHL SO",
    texte: "ESPN retourne le score final (prolongation incluse) : sur 1N2 Hockey `TEMPS_REG`, un nul suivi d'une prolongation était réglé à tort comme victoire. Chez PMU Kambi, l'API tronque silencieusement à 2 000 offres (coupant ~740 props NBA). Enfin, exclure naïvement « tirs au but » supprimait la Moneyline NHL officielle.",
    preuve: "Corrections reprises : NHL Official API (`lastPeriodType in (\"OT\",\"SO\")`), bissection récursive Kambi dès 1 950 offres (`valedge-fr`) et règlements textuels `pulsescore.py`."
  },
  piege_22: {
    cat: "Bug Code #22 · API PMU & Flux LVS",
    titre: "Turf PMU `OFFLINE` (15,55 % vig) & Unibet/PSEL dupliqués",
    texte: "Dans `valuebet-fr`, appeler PMU Turf sans le paramètre `specialisation=INTERNET` lisait les masses OFFLINE (15,55 % de prélèvement en Simple Gagnant contre ~12,5 % en ligne). Inversement, Unibet et ParionsSport En Ligne partagent le fournisseur LVS : les compter en 2 sources distinctes créait de faux surebets et doublait les mises Kelly.",
    preuve: "Corrections obligatoires : toujours passer `specialisation=INTERNET` et fusionner `unibet_psel` avec doubles liens."
  },

  // === CHAPITRE 06 : PLAN JOUR 1 & 3 PORTES ===
  jour1_repartition: {
    cat: "Planification Jour 1",
    titre: "Allocation exacte des 1 000 € entre 6 poches",
    texte: "PMU reçoit 350 € (200 € Sport — meilleur ROI ANJ à +21,77 % sur 216 paris — + 150 € Turf prêts pour après la Porte 1). Unibet/PSEL (200 €) et Winamax (200 €) capturent le cœur Value ≤ 60 s, Euria, EP+2 et Freebets. Betclic (120 €) est limité aux valeurs ≥ 6–10 % et EarlyWin. NetBet (80 €) couvre Phase A et petits boosts ≤ 10 €. 50 € restent en réserve/FDJ PDV pour arbitrer vite entre poches.",
    preuve: "Garde toujours ≥ 30 % du capital liquide ou sur les poches à haut débit pour absorber la variance."
  },
  jour1_anj: {
    cat: "Protection Compte ANJ",
    titre: "Règles de survie des comptes français",
    texte: "Les bookmakers ANJ limitent les profils qui ressemblent à des robots : misez systématiquement des montants ronds arrondis à l'euro supérieur (14 €, jamais 13,47 €), utilisez une mise à jour asymétrique de bankroll (+20 % vers le haut seulement après validation d'un nouveau palier, −10 % immédiat vers le bas), privilégiez les matchs à limite Pinnacle ≥ 300 € et diluez sur PMU Turf / Grilles.",
    preuve: "Prolonge la durée de vie de comptes sains de plusieurs mois par rapport à des mises décimales brutes."
  },
  porte_1: {
    cat: "Validation S1 → S4",
    titre: "Porte 1 : 4 semaines paper Turf T-2 / T-1",
    texte: "Pendant 28 jours, `edge-ultime-turf.service` enregistre à blanc les cotes probables T-30 / T-4 / T-2 / T-1 versus les rapports définitifs PMU INTERNET. Déblocage réel du Turf à 2 €/pari (22 paris/jour max) uniquement si le ROI observé à T-1 sur Couplés CG/CP + SP reste ≥ +5 % sans dérive majeure due à l'argent tardif.",
    preuve: "Protège le capital contre l'un des pièges les plus fréquents du jeu mutuel."
  },
  porte_2: {
    cat: "Validation ≥ 200 Paris",
    titre: "Porte 2 : `clv_jouable > 0` & Euria 1/match",
    texte: "Après au moins 200 paris OOS complets sur le système unifié (et ≥ 100 paris vérifiés à +3 min), la `clv_jouable` cumulée sur Sports doit rester strictement positive (+2,0 % visé), sans anomalie de limitation anormale ni erreur de règlement > 5 % manuel.",
    preuve: "Empêche d'accélérer un moteur dont l'avantage ne serait qu'apparent à T=0."
  },
  porte_3: {
    cat: "Passage Kelly ¼",
    titre: "Porte 3 : Passage à Profil C (≥ 1 500 € & ≥ 150 paris)",
    texte: "Une fois la bankroll passée ≥ 1 500 € ET ≥ 150 paris hors échantillon exécutés avec `clv_jouable >= +2,5 %`, le Profil C peut être déverrouillé : fraction de Kelly portée de 1/8 à 1/4 et mise Turf portée de 2 € à 3–5 € plats max (never Kelly au turf).",
    preuve: "Multiplie le gain annuel espéré (+4 948 € à 365 j), mais porte le drawdown P95 au-delà de 2 400 € : jamais sans passer Portes 1 & 2."
  },
  roadmap_paliers: {
    cat: "Trajectoire d'Échelle",
    titre: "De 1 000 € à 10 000 € : pourquoi le Turf plafonne",
    texte: "Sur les paris sportifs pré-match (P1/P4/P5), les mises Kelly évoluent linéairement avec le capital (67,5 €/mois à 1 k€ → 574 €/mois à 10 k€). En revanche, sur le Turf PMU parimutuel, votre propre mise de 10–20 € commence à dégrader votre propre rapport sur les pools modestes : on plafonne donc le Turf à 5 €/pari (~189,8 €/mois attendus max) et on bloque les Promos vers ~27,9 €/mois.",
    preuve: "Calcul exact via `roadmap_capital()` dans portfolio.py."
  },

  // === CHAPITRE 07 : PROMPT STUDIO ===
  prompt_mode: {
    cat: "Cahier des Charges Exécutable",
    titre: "Comment utiliser le Prompt Ultime ci-dessous",
    texte: "Ce document Markdown (`PROMPT_ULTIME.md`) condense toute la spécification technique, mathématique, Contabo systemd, Pushover à 4 niveaux, garde-fous de code et 3 portes de validation. Vous pouvez le copier d'un clic pour initialiser directement le dépôt unifié de production avec n'importe quel agent de développement.",
    preuve: "Toujours synchronisé automatiquement par scripts/build_site.py lors de chaque mise à jour."
  },
  prompt_copy: {
    cat: "Copie Presse-Papier",
    titre: "Contenu exact servi depuis `./data/PROMPT_ULTIME.md`",
    texte: "Le texte affiché provient directement du fichier `PROMPT_ULTIME.md` versionné sur la branche `main` (incluant la dernière mise à jour des sections 3 et 8 pour Contabo US et Pushover).",
    preuve: "Copie via navigator.clipboard.writeText avec fallback automatique."
  },

  // === ONGLET BILAN & LIVE ===
  bilan_live_sync: {
    cat: "Synchronisation Contabo",
    titre: "Comment Contabo pousse ce bilan toutes les 5 minutes",
    texte: "À chaque cycle complet (toutes les 300 s), votre serveur Contabo construit `live_bilan.json` depuis SQLite WAL et les logs Turf paper, puis le pousse sur la branche `donnees` du dépôt GitHub via `EDGE_GITHUB_TOKEN`. Cette page lit ce fichier directement sans rebuilder GitHub Pages.",
    preuve: "Aucun secret exposé : seul le bilan chiffré agrégé (cotes, CLV, heartbeats, KPIs) est exporté."
  },
  bilan_clv_live: {
    cat: "Vérification Edge Réel",
    titre: "CLV Théorique vs CLV Jouable (+3 min)",
    texte: "La CLV simple compare votre cote d'alerte au prix juste Pinnacle juste avant le coup d'envoi (hors clôture figée < 20 min). La `clv_jouable` mesure la même cote sur le bookmaker français exactement 3 minutes après l'alerte pour prouver que la fenêtre est humainement jouable.",
    preuve: "Seule la CLV jouable > 0 sur ≥ 200 paris OOS valide la Porte 2 avant passage en Kelly ¼."
  },
  bilan_turf_porte1: {
    cat: "Turf PMU · Porte 1",
    titre: "Pourquoi 100 paris T-1 paper avant le premier euro réel",
    texte: "En pari mutuel PMU, 41 % des enjeux arrivent dans la dernière minute avant le départ : l'espérance affichée à T-4 est optimiste tant que la dilution finale n'est pas mesurée en conditions réelles. Contabo enregistre chaque course à T-4, T-2 et T-1 à blanc (0 € engagé) et règle le rapport payé.",
    preuve: "Critère automatique Porte 1 : ≥ 100 paris T-1 réglés avec ROI ≥ +5,0 %."
  },
  bilan_historique_reels: {
    cat: "Journalisation Réelle & 7 Dépôts",
    titre: "Pourquoi « 0 € parié réel » tant que vous ne validez pas un ticket",
    texte: "Par sécurité légale et anti-bug, Edge Ultime n'exécute jamais de mise automatique sur vos comptes ANJ : il scanne 24/7 sur Contabo et vous alerte sur Pushover uniquement quand toutes les conditions strictes sont réunies. Ajoutez vos tickets réels via `edge-ultime add-bet` pour suivre votre P&L réel séparément du paper trading.",
    preuve: "La sous-vue « Historique 7 dépôts » expose dès maintenant l'intégralité des résultats audités (P1..P6)."
  },
  bilan_opportunites: {
    cat: "Filtre Strict en Temps Réel",
    titre: "Pourquoi le tableau des opportunités est souvent vide",
    texte: "C'est normal : la règle stricte exige Pinnacle/Bourse frais ≤ 60 s (ou ≥ 2 sharps concordants), écart brut ≥ +3,5 % (+6–10 % sur Betclic solo), Anti-Steam WAL négatif et mise Kelly ⅛ ≥ 0,4 %. Sur 8 064 détections brutes passées, seuls 343 paris (~5/jour) passaient le filtre — d'où +17,1 % de ROI réel.",
    preuve: "Aucune alerte inutile = protection du capital et économie du quota Pushover."
  },
  sante_sources: {
    cat: "Santé des Collecteurs",
    titre: "Bookmakers français vs Références du marché",
    texte: "Le robot compare en continu 7 bookmakers français (PMU, Winamax, Unibet/PSEL, Betclic, OlyBet, Vbet, NetBet) contre 4 références sharp (Pinnacle, Matchbook, Smarkets, Polymarket). Si NetBet renvoie parfois HTTP 403 depuis l'IP du serveur, il est marqué « Optionnel » et n'affecte ni les alertes ni les autres sites.",
    preuve: "Une alerte Pushover est envoyée uniquement si une source cœur (Pinnacle, Matchbook, Betclic, Winamax, PMU, Unibet) décroche 5 cycles de suite."
  }
};
