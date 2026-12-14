#!/usr/bin/env bash
set -euo pipefail

# Installeur idempotent Contabo pour Edge Ultime (Ubuntu/Debian).
# - Migre silencieusement les clés depuis /etc/cotes-value.env -> /etc/edge-ultime.env
# - N'affiche JAMAIS la valeur d'un secret dans les logs ou le terminal.

REPO_URL="${REPO_URL:-https://github.com/Matttgic/edge-ultime.git}"
APP_DIR="${APP_DIR:-/opt/edge-ultime}"
DATA_DIR="${DATA_DIR:-/var/lib/edge-ultime}"
SRC_ENV="${SRC_ENV:-/etc/cotes-value.env}"
DEST_ENV="${DEST_ENV:-/etc/edge-ultime.env}"

migrate_env_file() {
  local src_env="$1"
  local dst_env="$2"
  local example_env="$3"

  python3 - "$src_env" "$dst_env" "$example_env" <<'PYEOF'
import os
import re
import sys
from pathlib import Path

src_p = Path(sys.argv[1])
dst_p = Path(sys.argv[2])
ex_p = Path(sys.argv[3])

MIGRATE_KEYS = [
    "PUSHOVER_APP_TOKEN",
    "PUSHOVER_USER_KEY",
    "PUSHOVER_BANKROLL",
    "EDGE_BANKROLL",
    "PINNFEED_KEY",
    "PINNFEED_API_KEY",
    "PINNFEED_SPORTS",
    "PINNFEED_PAUSE_S",
    "PINNFEED_LIMITE_JOUR",
    "UNIBET_RELAIS_URL",
    "UNIBET_RELAIS_SECRET",
    "UNIBET_RELAIS_REGION",
    "BETFAIR_RELAIS_URL",
    "BETFAIR_RELAIS_SECRET",
    "HC_PING_URL",
    "PERIODE_S",
    "PUBLICATION_S",
    "EDGE_GITHUB_TOKEN",
    "EDGE_GITHUB_REPO",
    "EDGE_GITHUB_BRANCH",
]

def parse_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
            v = v[1:-1]
        out[k] = v
    return out

created_fresh = not dst_p.exists()
if created_fresh:
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    if ex_p.exists():
        dst_p.write_text(ex_p.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        dst_p.write_text("EDGE_DATA_DIR=/var/lib/edge-ultime\nTURF_MODE=paper\n", encoding="utf-8")

src_vals = parse_env(src_p)
dst_text = dst_p.read_text(encoding="utf-8")
dst_vals = parse_env(dst_p)

migrated_names: list[str] = []
lines = dst_text.splitlines()

def set_key(lines_list: list[str], key: str, val: str) -> list[str]:
    pat = re.compile(rf"^\s*(?:export\s+)?{re.escape(key)}\s*=")
    for i, ln in enumerate(lines_list):
        if pat.match(ln):
            lines_list[i] = f"{key}={val}"
            return lines_list
    lines_list.append(f"{key}={val}")
    return lines_list

for key in MIGRATE_KEYS:
    sval = (src_vals.get(key) or "").strip()
    dval = (dst_vals.get(key) or "").strip()
    if sval and (created_fresh or not dval):
        lines = set_key(lines, key, sval)
        dst_vals[key] = sval
        migrated_names.append(key)

# Synchronise EDGE_BANKROLL depuis PUSHOVER_BANKROLL si présent
src_br = (src_vals.get("PUSHOVER_BANKROLL") or "").strip()
if src_br and (created_fresh or not (dst_vals.get("EDGE_BANKROLL") or "").strip()):
    lines = set_key(lines, "EDGE_BANKROLL", src_br)
    dst_vals["EDGE_BANKROLL"] = src_br
    migrated_names.append("EDGE_BANKROLL")

# Porte 1 obligatoire si non défini
if not dst_vals.get("TURF_MODE"):
    lines = set_key(lines, "TURF_MODE", "paper")

dst_p.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
if migrated_names:
    print("Cles migrees (noms uniquement) : " + ", ".join(dict.fromkeys(migrated_names)))
else:
    print("Configuration /etc/edge-ultime.env verifiee (aucune nouvelle cle a migrer).")
PYEOF
}

if [[ "${1:-}" == "--migrate-only" ]]; then
  if [[ $# -lt 4 ]]; then
    echo "Usage: $0 --migrate-only <src_env> <dst_env> <example_env>" >&2
    exit 2
  fi
  migrate_env_file "$2" "$3" "$4"
  exit 0
fi

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Lance ce script avec sudo : sudo bash $0" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
echo "[1/7] Installation des dependances systeme..."
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git sqlite3 ca-certificates >/dev/null

echo "[2/7] Creation utilisateur systeme edge et dossier de donnees..."
if ! id -u edge >/dev/null 2>&1; then
  useradd --system --home-dir "$DATA_DIR" --create-home --shell /usr/sbin/nologin edge
fi
mkdir -p "$DATA_DIR" "$DATA_DIR/turf"
chown -R edge:edge "$DATA_DIR"

echo "[3/7] Synchronisation du code dans $APP_DIR..."
if [[ -d "$APP_DIR/.git" ]]; then
  git -C "$APP_DIR" pull --ff-only
else
  rm -rf "$APP_DIR"
  git clone --depth 1 "$REPO_URL" "$APP_DIR"
fi

echo "[4/7] Creation du .venv et installation des dependances Python..."
if [[ ! -d "$APP_DIR/.venv" ]]; then
  python3 -m venv "$APP_DIR/.venv"
fi
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
"$APP_DIR/.venv/bin/pip" install -q --no-deps -e "$APP_DIR"

echo "[5/7] Migration silencieuse des cles vers $DEST_ENV..."
migrate_env_file "$SRC_ENV" "$DEST_ENV" "$APP_DIR/serveur/env.exemple"
chown root:edge "$DEST_ENV"
chmod 640 "$DEST_ENV"

echo "[6/7] Installation de la commande globale /usr/local/bin/edge-ultime..."
cat >/usr/local/bin/edge-ultime <<EOF
#!/usr/bin/env bash
set -a
[ -r "$DEST_ENV" ] && . "$DEST_ENV"
set +a
exec "$APP_DIR/.venv/bin/python" -m edge_ultime.cli "\$@"
EOF
chmod 755 /usr/local/bin/edge-ultime

echo "[7/7] Installation et demarrage des 2 services systemd..."
if command -v systemctl >/dev/null 2>&1; then
  if systemctl is-active --quiet cotes-value-direct 2>/dev/null; then
    systemctl disable --now cotes-value-direct || true
    echo "Ancien service cotes-value-direct mis en pause (secrets conserves dans $SRC_ENV)."
  fi
  cp "$APP_DIR/serveur/edge-ultime.service" /etc/systemd/system/edge-ultime.service
  cp "$APP_DIR/serveur/edge-ultime-turf.service" /etc/systemd/system/edge-ultime-turf.service
  systemctl daemon-reload
  systemctl enable --now edge-ultime edge-ultime-turf
  systemctl restart edge-ultime edge-ultime-turf
fi

echo ""
echo "Installation Edge Ultime terminee !"
echo "Verifie avec : sudo edge-ultime doctor && sudo edge-ultime test-pushover"
