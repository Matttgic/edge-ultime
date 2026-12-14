# Guide Express Termius — Mettre Edge Ultime en ligne sur Contabo (2 minutes)

Tu as déjà un serveur Contabo qui tourne avec `cotes-value` : **tu n'as rien à recréer et aucune clé à retaper à la main**.
L'installeur récupère automatiquement tes clés Pushover, Relais Unibet/Betfair et PinnFeed depuis `/etc/cotes-value.env`, met l'ancien bot en pause sans supprimer sa config, et démarre **Edge Ultime** en 2 services séparés (`Sports` + `Turf` bloqué en mode test gratuit `paper`).

---

## Étape 1 — Ouvre Termius et connecte-toi à ton serveur Contabo

Dans Termius, ouvre ton hôte Contabo habituel (la même session SSH que pour `cotes-value`).

---

## Étape 2 — Copie-colle ces 4 commandes (une par une)

### 1. Télécharger et installer Edge Ultime + migrer tes clés

```bash
sudo bash -c 'git clone --depth 1 https://github.com/Matttgic/edge-ultime.git /opt/edge-ultime || git -C /opt/edge-ultime pull --ff-only; bash /opt/edge-ultime/serveur/installer.sh'
```

Ce que ça fait automatiquement :
- crée l'utilisateur sécurisé `edge` et le dossier `/var/lib/edge-ultime` ;
- installe Python et les librairies nécessaires ;
- copie automatiquement tes clés Pushover, Relais Unibet et PinnFeed dans `/etc/edge-ultime.env` (sans jamais rien afficher à l'écran) ;
- démarre `edge-ultime` (Sports + Euria + EP+2) et `edge-ultime-turf` (Turf en mode **Test gratuit `paper`**).

### 2. Vérifier que tout est bien branché

```bash
sudo edge-ultime doctor
```

Tu dois voir `"db_ok": true`, `"pushover_token": "SET(...)"`, `"pushover_user": "SET(...)"` et `"turf_mode": "paper"`.

### 3. Tester Pushover sur ton téléphone

```bash
sudo edge-ultime test-pushover
```

Ton téléphone doit vibrer dans les 3 secondes avec un message **`Edge Ultime · Test Contabo OK`**.

### 4. Vérifier que les 2 moteurs tournent

```bash
sudo edge-ultime status
```

---

## Comment lire tes alertes Pushover

| Niveau | Quand tu la reçois | Son & Priorité | Signification |
|---|---|---|---|
| **1 — Urgence** | Surebet garanti ≥ +0,5 % · Freeroll Euria · Value ≤ 60 s prioritaire | `cashregister` · prioritaire (même la nuit) | Opportunité forte ou garantie sans exposition |
| **2 — Action directe** | Pari `JOUER` (Pinnacle/Bourse ≤ 60 s, cote ≤ 5,0) · Milieu Euria · EP+2 Foot ≥ +2,5 % | `pushover` (normal) | Un seul bouton **Joué · Refusé · Plafonné · Disparu** pour suivre tes comptes |
| **3 — Turf T-2** | *(Désactivé tant que `TURF_MODE=paper`)* | `bike` (expire à 90 s) | Pari PMU à jouer à 2 min du départ |
| **4 — Récap matinal** | Tous les matins à **07h45 heure de Paris** | Silencieux | Résume tout ce qui a été détecté pendant la nuit (`23h30 – 07h30`) |

---

## Quand passer le Turf du mode Test (`paper`) au mode Réel (`live`) ?

Au départ, **`TURF_MODE=paper`** est verrouillé exprès : le bot enregistre les courses et calcule les résultats PMU gratuitement **sans envoyer d'alerte** ni risquer 1 €.

Après **10 à 14 jours** de suivi positif :
```bash
sudo sed -i 's/^TURF_MODE=paper/TURF_MODE=live/' /etc/edge-ultime.env && sudo systemctl restart edge-ultime-turf
```

---

## Commandes utiles en cas de besoin

```bash
# Voir les logs en direct (Ctrl+C pour quitter)
journalctl -u edge-ultime -f

# Voir les logs du bot Turf
journalctl -u edge-ultime-turf -f

# Lancer 1 scan Sports manuel immédiatement
sudo edge-ultime scan-once --mode complete

# Revenir en arrière vers l'ancien bot si besoin (0 perte)
sudo systemctl disable --now edge-ultime edge-ultime-turf && sudo systemctl enable --now cotes-value-direct
```
