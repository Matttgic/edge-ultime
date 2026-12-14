"""Configuration, seuils audités et compatibilité double variables (.env Contabo cotes-value & Edge Ultime)."""
from __future__ import annotations

import os
from pathlib import Path

ANJ_BOOKMAKERS: dict[str, dict[str, str]] = {
    "pmu": {"name": "PMU", "color": "#16a34a", "home_url": "https://www.pmu.fr/sport/"},
    "betclic": {"name": "Betclic", "color": "#dc2626", "home_url": "https://www.betclic.fr/"},
    "unibet_psel": {
        "name": "Unibet / Parions Sport",
        "color": "#10b981",
        "home_url": "https://www.unibet.fr/sport",
        "secondary_name": "Parions Sport En Ligne",
        "secondary_url": "https://www.enligne.parionssport.fdj.fr/",
    },
    "winamax": {"name": "Winamax", "color": "#ef4444", "home_url": "https://www.winamax.fr/paris-sportifs"},
    "netbet": {"name": "NetBet", "color": "#eab308", "home_url": "https://www.netbet.fr/"},
    "vbet": {"name": "Vbet", "color": "#ec4899", "home_url": "https://www.vbet.fr/"},
    "olybet": {"name": "OlyBet", "color": "#8b5cf6", "home_url": "https://www.olybet.fr/sportsbook/pre-match/match"},
}

SHARP_SOURCES: tuple[str, ...] = ("pinnacle", "matchbook", "smarkets", "polymarket")

SPORTS_LABELS: dict[str, str] = {
    "football": "Football",
    "tennis": "Tennis",
    "basket": "Basketball",
    "hockey": "Hockey sur glace",
    "rugby": "Rugby à XV",
    "handball": "Handball",
    "volley": "Volleyball",
    "football_americain": "Football US",
    "baseball": "Baseball",
}

MARKETS_LABELS: dict[str, str] = {
    "RESULTAT_1N2": "Résultat 1N2",
    "VAINQUEUR": "Vainqueur",
    "TOTAL": "Total (Plus / Moins)",
    "TOTAL_DOM": "Total Domicile",
    "TOTAL_EXT": "Total Extérieur",
    "HANDICAP": "Handicap",
    "BOTH_TEAMS_TO_SCORE": "Les 2 équipes marquent",
    "DRAW_NO_BET": "Remboursé si nul (DNB)",
    "DOUBLE_CHANCE": "Double Chance",
    "JEUX_TOTAL": "Total de jeux",
    "JEUX_HANDICAP": "Handicap de jeux",
    "SETS_TOTAL": "Total de sets",
    "SETS_HANDICAP": "Handicap de sets",
    "POINTS_TOTAL": "Total de points",
    "POINTS_HANDICAP": "Handicap de points",
}

# --- Seuils quantitatifs audités sur 7 dépôts ------------------------------------
DEFAULT_BANKROLL: float = 1000.0
DEFAULT_KELLY_FRACTION: float = 0.125       # Kelly 1/8
MAX_STAKE_PCT_TICKET: float = 0.05          # 5 % max par ticket
MAX_STAKE_PCT_MATCH: float = 0.05           # 5 % max cumulé par match
MIN_STAKE_PCT_JOUER: float = 0.004          # 0.4 % min (4 € sur 1 000 €)

MIN_RAW_EDGE_JOUER: float = 0.035           # +3.5 % brut mini
MIN_RAW_EDGE_BETCLIC_SOLO: float = 0.06     # +6 % Betclic si sniper frais
MIN_RAW_EDGE_BETCLIC_CACHE: float = 0.10    # +10 % Betclic si pas sniper <= 60 s
MIN_RAW_EDGE_SURVEILLER: float = 0.025

MIN_ODDS_JOUER: float = 1.25
MAX_ODDS_JOUER: float = 5.0                 # Plafond strict FLB pour source unique
MAX_ODDS_JOUER_MULTI: float = 6.0           # Jusqu'à 6.0 si >= 2 sources sharp concordantes
MAX_ODDS_SURVEILLER: float = 8.0

PINNACLE_FRESH_SNIPER_S: int = 60           # Règle stricte <= 60 s pour 1 source
SHARP_MAX_AGE_SURVEILLER_S: int = 300
CLOSING_FROZEN_WINDOW_S: int = 20 * 60      # 20 min anti cloture_figee
PLAYABLE_CHECK_MIN_S: int = 180             # clv_jouable à +3 min

# Garde Anti-Steam
STEAM_SELF_RISE_PCT: float = 0.015          # +1.5 % sur 10 min chez le même book
STEAM_SELF_WINDOW_S: int = 10 * 60
STEAM_CROSS_BOOKS_MIN: int = 2              # >= 2 autres books ANJ montent sur 15 min
STEAM_CROSS_WINDOW_S: int = 15 * 60

# Euria Phase A strict
EURIA_KELLY_FRACTION: float = 0.25          # Kelly 1/4
EURIA_MAX_TOTAL_PCT: float = 0.10           # Plafond 10 % BR
EURIA_MAX_RISK_PCT: float = 0.015           # Plafond 1.5 % risque hors milieu
EURIA_MIN_WORST_LOSS_EUR: float = -20.0
EURIA_MIN_LEG_ODDS: float = 1.35

# Pushover & Heures calmes Europe/Paris
PARIS_TZ_NAME: str = "Europe/Paris"
QUIET_START: tuple[int, int] = (23, 30)     # 23h30 Paris
QUIET_END: tuple[int, int] = (7, 30)        # 07h30 Paris
RECAP_TIME: tuple[int, int] = (7, 45)       # 07h45 Paris
PUSHOVER_TTL_MAX_S: int = 86400
PUSHOVER_TURF_TTL_S: int = 90
ALERT_DEDUP_HOURS: int = 72                 # 3 jours de déduplication

# Turf Porte 1 (verrou papier obligatoire au démarrage)
TURF_DEFAULT_MODE: str = "paper"            # "paper" | "live"
TURF_DEFAULT_STAKE_EUR: float = 2.0
TURF_MAX_STAKE_EUR: float = 5.0
TURF_DEFAULT_MAX_BETS_DAY: int = 22

HORIZON_HOURS: float = 72.0


def env_str(env: dict[str, str] | None, *names: str, default: str = "") -> str:
    src = os.environ if env is None else env
    for name in names:
        val = (src.get(name) or "").strip()
        if val:
            return val
    return default


def env_float(env: dict[str, str] | None, *names: str, default: float = 0.0) -> float:
    raw = env_str(env, *names, default="")
    if not raw:
        return default
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return default


def env_int(env: dict[str, str] | None, *names: str, default: int = 0) -> int:
    raw = env_str(env, *names, default="")
    if not raw:
        return default
    try:
        return int(float(raw.replace(",", ".")))
    except ValueError:
        return default


def get_pushover_creds(env: dict[str, str] | None = None) -> tuple[str, str]:
    token = env_str(env, "EDGE_PUSHOVER_TOKEN", "PUSHOVER_APP_TOKEN", "PUSHOVER_TOKEN")
    user = env_str(env, "EDGE_PUSHOVER_USER", "PUSHOVER_USER_KEY", "PUSHOVER_USER")
    return token, user


def get_bankroll(env: dict[str, str] | None = None) -> float:
    b = env_float(env, "EDGE_BANKROLL", "PUSHOVER_BANKROLL", default=DEFAULT_BANKROLL)
    return b if 10.0 <= b <= 1_000_000.0 else DEFAULT_BANKROLL


def get_turf_mode(env: dict[str, str] | None = None) -> str:
    mode = env_str(env, "TURF_MODE", default=TURF_DEFAULT_MODE).lower()
    return "live" if mode == "live" else "paper"


def get_turf_stake_eur(env: dict[str, str] | None = None) -> float:
    stake = env_float(env, "TURF_STAKE_EUR", default=TURF_DEFAULT_STAKE_EUR)
    return max(1.0, min(TURF_MAX_STAKE_EUR, stake))


def get_turf_max_bets_day(env: dict[str, str] | None = None) -> int:
    n = env_int(env, "TURF_MAX_BETS_DAY", default=TURF_DEFAULT_MAX_BETS_DAY)
    return max(1, min(100, n))


def get_periode_s(env: dict[str, str] | None = None) -> int:
    return max(20, env_int(env, "PERIODE_S", "VALEDGE_SCAN_INTERVAL", default=60))


def get_publication_s(env: dict[str, str] | None = None) -> int:
    return max(60, env_int(env, "PUBLICATION_S", default=300))


def get_data_dir(env: dict[str, str] | None = None) -> Path:
    custom = env_str(env, "EDGE_DATA_DIR", "VALEDGE_DATA_DIR", default="")
    if custom:
        p = Path(custom)
        p.mkdir(parents=True, exist_ok=True)
        return p
    local = Path.cwd() / "data"
    local.mkdir(parents=True, exist_ok=True)
    return local
