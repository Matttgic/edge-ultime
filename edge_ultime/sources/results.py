"""Collecteurs gratuits multi-sources de résultats finaux et règlement consensuel.

Sources gratuites sans clé (inspirées et fiabilisées depuis cotes-value) :
- ESPN Scoreboard API (football top ligues, NBA/WNBA, NHL, NFL/NCAA, MLB, ATP/WTA)
- NHL Official API (`api-web.nhle.com`, distinction stricte temps réglementaire vs OT/SO)
- LiveScore public API (football mondial, basket, hockey avec périodes, tennis)
- Flashscore feed web (12 sports dont volley, handball, rugby, snooker, badminton)
- 365Scores API (2e avis gratuit pour basket, handball, volley, rugby)
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from edge_ultime.math.matching import extract_category_flags, match_pair_score, team_similarity
from edge_ultime.sources.base import parse_utc_dt

log = logging.getLogger("edge_ultime.results")

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_PATHS: dict[str, list[str]] = {
    "football": ["soccer/all"],
    "basket": ["basketball/nba", "basketball/wnba"],
    "hockey": ["hockey/nhl"],
    "football_americain": ["football/nfl", "football/college-football"],
    "baseball": ["baseball/mlb"],
    "tennis": ["tennis/atp", "tennis/wta"],
}

LIVESCORE_BASE = "https://prod-public-api.livescore.com/v1/api/app/date"
LIVESCORE_SPORTS: dict[str, str] = {
    "football": "soccer",
    "hockey": "hockey",
    "basket": "basketball",
    "tennis": "tennis",
}
LIVESCORE_FINALS: dict[str, set[str]] = {
    "football": {"FT", "AET", "AP"},
    "hockey": {"FT", "OT", "AP"},
    "basket": {"FT", "OT"},
    "tennis": {"FT"},
}

FLASHSCORE_BASE = "https://www.flashscore.fr/x/feed"
FLASHSCORE_HEADERS = {
    "x-fsign": "SW9D1eZo",
    "x-requested-with": "XMLHttpRequest",
    "referer": "https://www.flashscore.fr/",
    "User-Agent": "Mozilla/5.0",
}
FLASHSCORE_SPORTS: dict[str, int] = {
    "football": 1,
    "tennis": 2,
    "basket": 3,
    "hockey": 4,
    "football_americain": 5,
    "baseball": 6,
    "handball": 7,
    "rugby": 8,
    "volley": 12,
    "flechettes": 14,
    "snooker": 15,
    "badminton": 21,
}
_FLASHSCORE_INDIVIDUELS = frozenset({"tennis", "snooker", "badminton", "flechettes"})
_FLASHSCORE_TEAM_SPORTS = frozenset({"football", "hockey", "basket", "football_americain", "handball", "rugby"})

SCORES365_BASE = "https://webws.365scores.com/web/games/allscores/"
SCORES365_SPORTS: dict[str, int] = {"basket": 2, "handball": 5, "volley": 8, "rugby": 9}

_PRIMARY_SOURCES = frozenset({"espn", "nhl_official", "livescore"})
_WEB_SOURCES = frozenset({"flashscore", "365scores"})
_FAST_SINGLE_WEB_SPORTS = frozenset({"volley", "handball", "rugby", "snooker", "basket", "baseball", "flechettes", "badminton"})


@dataclass
class MatchScore:
    sport: str
    home: str
    away: str
    kickoff: datetime
    home_score: float
    away_score: float
    reg_home_score: float | None = None
    reg_away_score: float | None = None
    source: str = "espn"
    retired: bool = False
    periods: list[tuple[int, int]] = field(default_factory=list)
    period_labels: list[str] = field(default_factory=list)
    cancelled: bool = False
    alt_names: list[tuple[str, str]] = field(default_factory=list)
    league: str = ""


def _int_nonneg(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        s = str(val).strip()
        if not s:
            return None
        f = float(s)
        if f < 0 or f != int(f):
            return None
        return int(f)
    except (TypeError, ValueError):
        return None


def _build_needed_map(
    days_back: int,
    pending_bets: list[dict[str, Any]] | None,
    now: datetime,
) -> dict[str, set[str]]:
    """Construit `{sport: {YYYY-MM-DD}}` ciblé d'après `pending_bets` (ou défaut ESPN)."""
    if pending_bets is None:
        all_dates = {(now.date() - timedelta(days=d)).isoformat() for d in range(max(0, days_back) + 1)}
        return {sport: set(all_dates) for sport in ESPN_PATHS}

    needed: dict[str, set[str]] = {}
    max_window = max(days_back, 7)
    today_d = now.date()
    for bet in pending_bets:
        sport = str(bet.get("sport") or "").strip()
        ko = parse_utc_dt(bet.get("kickoff"))
        if not sport or not ko:
            continue
        ko_d = ko.astimezone(UTC).date()
        for shift in (-1, 0, 1):
            cand = ko_d + timedelta(days=shift)
            age_days = (today_d - cand).days
            if 0 <= age_days <= max_window:
                needed.setdefault(sport, set()).add(cand.isoformat())
    return needed


# ---------------------------------------------------------------------------
# 1. ESPN Scoreboard API
# ---------------------------------------------------------------------------
def _parse_espn_linescores(home_c: dict[str, Any], away_c: dict[str, Any]) -> list[tuple[int, int]]:
    hl = home_c.get("linescores") or []
    al = away_c.get("linescores") or []
    if not isinstance(hl, list) or not isinstance(al, list) or len(hl) != len(al) or not hl:
        return []
    periods: list[tuple[int, int]] = []
    for hx, ax in zip(hl, al):
        if not isinstance(hx, dict) or not isinstance(ax, dict):
            return []
        hv = _int_nonneg(hx.get("value"))
        av = _int_nonneg(ax.get("value"))
        if hv is None or av is None:
            return []
        periods.append((hv, av))
    return periods


def _parse_espn_comp(comp: dict[str, Any], sport: str, league: str = "") -> MatchScore | None:
    if not isinstance(comp, dict):
        return None
    status_name = str(((comp.get("status") or {}).get("type") or {}).get("name") or "")
    if status_name not in ("STATUS_FULL_TIME", "STATUS_FINAL", "STATUS_RETIRED"):
        return None
    ko = parse_utc_dt(comp.get("date"))
    if not ko:
        return None
    comps = comp.get("competitors") or []
    if len(comps) != 2:
        return None
    home_c = next((c for c in comps if c.get("homeAway") == "home"), comps[0])
    away_c = next((c for c in comps if c.get("homeAway") == "away"), comps[1])

    def _cname(c: dict[str, Any]) -> str:
        return str((c.get("team") or {}).get("displayName") or (c.get("athlete") or {}).get("displayName") or "").strip()

    home, away = _cname(home_c), _cname(away_c)
    if not home or not away:
        return None
    try:
        hs = float(home_c.get("score"))
        as_ = float(away_c.get("score"))
    except (TypeError, ValueError):
        return None

    periods = _parse_espn_linescores(home_c, away_c)
    reg_cnt = {"football": 2, "hockey": 3, "basket": 4, "football_americain": 4}.get(sport)
    period_labels: list[str] = []
    if periods:
        for idx in range(len(periods)):
            if reg_cnt is None or idx < reg_cnt:
                period_labels.append(str(idx + 1))
            else:
                period_labels.append("OT")

    reg_h: float | None = None
    reg_a: float | None = None
    if sport == "football" and status_name in ("STATUS_FULL_TIME", "STATUS_FINAL"):
        reg_h, reg_a = hs, as_
    elif sport == "hockey" and len(periods) >= 3:
        reg_h = float(sum(p[0] for p in periods[:3]))
        reg_a = float(sum(p[1] for p in periods[:3]))
    elif sport in ("basket", "football_americain") and len(periods) >= 4:
        reg_h = float(sum(p[0] for p in periods[:4]))
        reg_a = float(sum(p[1] for p in periods[:4]))

    return MatchScore(
        sport=sport,
        home=home,
        away=away,
        kickoff=ko,
        home_score=hs,
        away_score=as_,
        reg_home_score=reg_h,
        reg_away_score=reg_a,
        source="espn",
        retired=(status_name == "STATUS_RETIRED"),
        periods=periods,
        period_labels=period_labels,
        league=league,
    )


def _fetch_espn(client: Any, needed: dict[str, set[str]]) -> list[MatchScore]:
    out: list[MatchScore] = []
    for sport, dates in needed.items():
        paths = ESPN_PATHS.get(sport)
        if not paths or not dates:
            continue
        for path in paths:
            for d_iso in sorted(dates):
                d_str = d_iso.replace("-", "")
                try:
                    r = client.get(f"{ESPN_BASE}/{path}/scoreboard", params={"dates": d_str})
                    if r.status_code != 200:
                        continue
                    doc = r.json()
                    if not isinstance(doc, dict):
                        continue
                    doc_leagues = doc.get("leagues") or []
                    default_league = str((doc_leagues[0] or {}).get("name") or "") if doc_leagues else ""
                    for ev in doc.get("events") or []:
                        if not isinstance(ev, dict):
                            continue
                        ev_league = str((ev.get("league") or {}).get("name") or default_league or "")
                        if sport == "tennis":
                            for grp in ev.get("groupings") or []:
                                for comp in grp.get("competitions") or []:
                                    ms = _parse_espn_comp(comp, sport, league=ev_league)
                                    if ms:
                                        out.append(ms)
                        else:
                            for comp in ev.get("competitions") or []:
                                ms = _parse_espn_comp(comp, sport, league=ev_league)
                                if ms:
                                    out.append(ms)
                except Exception:
                    continue
    return out


# ---------------------------------------------------------------------------
# 2. NHL Official API
# ---------------------------------------------------------------------------
def _fetch_nhl(client: Any, needed: dict[str, set[str]]) -> list[MatchScore]:
    dates = needed.get("hockey")
    if not dates:
        return []
    out: list[MatchScore] = []
    for d_iso in sorted(dates):
        try:
            r = client.get(f"https://api-web.nhle.com/v1/score/{d_iso}")
            if r.status_code != 200:
                continue
            doc = r.json() or {}
            for g in doc.get("games") or []:
                if not isinstance(g, dict) or g.get("gameState") not in ("OFF", "FINAL"):
                    continue
                ht = g.get("homeTeam") or {}
                at = g.get("awayTeam") or {}
                hname = (ht.get("name") or {}).get("default") or ht.get("abbrev")
                aname = (at.get("name") or {}).get("default") or at.get("abbrev")
                ko = parse_utc_dt(g.get("startTimeUTC"))
                hs, as_ = ht.get("score"), at.get("score")
                if not (hname and aname and ko and hs is not None and as_ is not None):
                    continue
                period_type = str((g.get("gameOutcome") or {}).get("lastPeriodType") or "REG")
                reg_h, reg_a = float(hs), float(as_)
                if period_type in ("OT", "SO"):
                    reg_min = min(reg_h, reg_a)
                    reg_h, reg_a = reg_min, reg_min
                out.append(
                    MatchScore(
                        sport="hockey",
                        home=str(hname),
                        away=str(aname),
                        kickoff=ko,
                        home_score=float(hs),
                        away_score=float(as_),
                        reg_home_score=reg_h,
                        reg_away_score=reg_a,
                        source="nhl_official",
                        league="NHL",
                    )
                )
        except Exception:
            continue
    return out


# ---------------------------------------------------------------------------
# 3. LiveScore Public API
# ---------------------------------------------------------------------------
def _ls_equipes(ev: dict[str, Any], key: str) -> list[str]:
    items = ev.get(key) or []
    names: list[str] = []
    for field_name in ("Nm", "NmEn"):
        parts = [str(x.get(field_name)) for x in items if isinstance(x, dict) and x.get(field_name)]
        if parts and len(parts) == len(items):
            joined = " / ".join(parts)
            if joined not in names:
                names.append(joined)
    return names


def _ls_pairs(ev: dict[str, Any], prefixes: list[str]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for pref in prefixes:
        a = _int_nonneg(ev.get(f"Tr1{pref}"))
        b = _int_nonneg(ev.get(f"Tr2{pref}"))
        if a is None or b is None:
            break
        out.append((a, b))
    return out


def _parse_livescore_event(sport: str, ev: dict[str, Any], league: str = "") -> MatchScore | None:
    if not isinstance(ev, dict):
        return None
    statut = str(ev.get("Eps") or "")
    if statut not in LIVESCORE_FINALS.get(sport, set()):
        return None
    esd = str(ev.get("Esd") or "")
    try:
        ko = datetime.strptime(esd, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None

    doms = _ls_equipes(ev, "T1")
    exts = _ls_equipes(ev, "T2")
    final_pair = (_int_nonneg(ev.get("Tr1")), _int_nonneg(ev.get("Tr2")))
    if not doms or not exts or final_pair[0] is None or final_pair[1] is None:
        return None

    alt_names: list[tuple[str, str]] = []
    if (doms[-1], exts[-1]) != (doms[0], exts[0]):
        alt_names.append((doms[-1], exts[-1]))

    periods: list[tuple[int, int]] = []
    labels: list[str] = []
    reg_h: float | None = None
    reg_a: float | None = None
    score: tuple[int, int] = (final_pair[0], final_pair[1])

    if sport == "football":
        if statut != "FT":
            or_pair = (_int_nonneg(ev.get("Tr1OR")), _int_nonneg(ev.get("Tr2OR")))
            if or_pair[0] is None or or_pair[1] is None:
                return None
            score = (or_pair[0], or_pair[1])
        reg_h, reg_a = float(score[0]), float(score[1])
        mt = (_int_nonneg(ev.get("Trh1")), _int_nonneg(ev.get("Trh2")))
        if mt[0] is not None and mt[1] is not None and mt[0] <= score[0] and mt[1] <= score[1]:
            periods = [(mt[0], mt[1]), (score[0] - mt[0], score[1] - mt[1])]
            labels = ["1", "2"]
    elif sport == "hockey":
        if score[0] == score[1]:
            return None
        reg_p = _ls_pairs(ev, ["Pe1", "Pe2", "Pe3"])
        if len(reg_p) == 3:
            periods = list(reg_p)
            labels = ["1", "2", "3"]
            reg_h = float(sum(p[0] for p in reg_p))
            reg_a = float(sum(p[1] for p in reg_p))
            ot = (_int_nonneg(ev.get("Tr1OT")), _int_nonneg(ev.get("Tr2OT")))
            if ot[0] is not None and ot[1] is not None and (ot[0], ot[1]) != (0, 0):
                periods.append((ot[0], ot[1]))
                labels.append("OT")
        elif statut == "FT":
            reg_h, reg_a = float(score[0]), float(score[1])
    elif sport == "basket":
        if score[0] == score[1]:
            return None
        reg_p = _ls_pairs(ev, ["Q1", "Q2", "Q3", "Q4"])
        if len(reg_p) == 4:
            periods = list(reg_p)
            labels = ["1", "2", "3", "4"]
            reg_h = float(sum(p[0] for p in reg_p))
            reg_a = float(sum(p[1] for p in reg_p))
            ot = (_int_nonneg(ev.get("Tr1OT")), _int_nonneg(ev.get("Tr2OT")))
            if ot[0] is not None and ot[1] is not None and (ot[0], ot[1]) != (0, 0):
                periods.append((ot[0], ot[1]))
                labels.append("OT")
        elif statut == "FT":
            reg_h, reg_a = float(score[0]), float(score[1])
    else:  # tennis
        periods = _ls_pairs(ev, ["S1", "S2", "S3", "S4", "S5"])
        labels = [str(i + 1) for i in range(len(periods))]

    return MatchScore(
        sport=sport,
        home=doms[0],
        away=exts[0],
        kickoff=ko,
        home_score=float(score[0]),
        away_score=float(score[1]),
        reg_home_score=reg_h,
        reg_away_score=reg_a,
        source="livescore",
        periods=periods,
        period_labels=labels,
        alt_names=alt_names,
        league=league,
    )


def _fetch_livescore(client: Any, needed: dict[str, set[str]]) -> list[MatchScore]:
    out: list[MatchScore] = []
    for sport, dates in needed.items():
        slug = LIVESCORE_SPORTS.get(sport)
        if not slug or not dates:
            continue
        for d_iso in sorted(dates):
            try:
                r = client.get(
                    f"{LIVESCORE_BASE}/{slug}/{d_iso.replace('-', '')}/0",
                    params={"countryCode": "FR", "locale": "fr"},
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                if r.status_code != 200:
                    continue
                doc = r.json()
                stages = doc.get("Stages") if isinstance(doc, dict) else None
                if not isinstance(stages, list):
                    continue
                for stage in stages:
                    if not isinstance(stage, dict):
                        continue
                    league = str(stage.get("Snm") or stage.get("Scd") or "")
                    for ev in stage.get("Events") or []:
                        ms = _parse_livescore_event(sport, ev, league=league)
                        if ms:
                            out.append(ms)
            except Exception:
                continue
    return out


# ---------------------------------------------------------------------------
# 4. Flashscore Feed Web
# ---------------------------------------------------------------------------
def _parse_flashscore_block(sport: str, kv: dict[str, str], league: str = "") -> MatchScore | None:
    try:
        ko = datetime.fromtimestamp(int(kv["AD"]), UTC)
    except (KeyError, ValueError, OSError):
        return None
    dom = str(kv.get("AE") or "").strip()
    away = str(kv.get("AF") or "").strip()
    if kv.get("AB") != "3" or not dom or not away:
        return None

    sc_pair = (_int_nonneg(kv.get("AG")), _int_nonneg(kv.get("AH")))
    ac = kv.get("AC")

    if sport in _FLASHSCORE_INDIVIDUELS and ac != "3":
        if ac in ("5", "9") and (sc_pair[0] is None or sc_pair[1] is None):
            if "forfait" in str(kv.get("AM") or "").lower() or ac == "9":
                return MatchScore(
                    sport=sport,
                    home=dom,
                    away=away,
                    kickoff=ko,
                    home_score=0.0,
                    away_score=0.0,
                    source="flashscore",
                    cancelled=True,
                    league=league,
                )
        if ac == "8" and sport == "tennis" and sc_pair[0] is not None and sc_pair[1] is not None:
            jeux: list[tuple[int, int]] = []
            for a_k, b_k in (("BA", "BB"), ("BC", "BD"), ("BE", "BF"), ("BG", "BH"), ("BI", "BJ")):
                x, y = _int_nonneg(kv.get(a_k)), _int_nonneg(kv.get(b_k))
                if x is None or y is None:
                    break
                jeux.append((x, y))
            while jeux and jeux[-1] == (0, 0):
                jeux.pop()
            return MatchScore(
                sport=sport,
                home=dom,
                away=away,
                kickoff=ko,
                home_score=float(sc_pair[0]),
                away_score=float(sc_pair[1]),
                source="flashscore",
                retired=True,
                periods=jeux,
                period_labels=[str(i + 1) for i in range(len(jeux))],
                league=league,
            )
        return None

    if ac != "3" or sc_pair[0] is None or sc_pair[1] is None:
        return None
    score = (sc_pair[0], sc_pair[1])

    periods: list[tuple[int, int]] = []
    for a_k, b_k in (("BA", "BB"), ("BC", "BD"), ("BE", "BF"), ("BG", "BH"), ("BI", "BJ")):
        x, y = _int_nonneg(kv.get(a_k)), _int_nonneg(kv.get(b_k))
        if x is None or y is None:
            break
        periods.append((x, y))

    if sport == "football" and not periods:
        x2, y2 = _int_nonneg(kv.get("BC")), _int_nonneg(kv.get("BD"))
        if x2 is not None and y2 is not None and x2 <= score[0] and y2 <= score[1]:
            periods = [(score[0] - x2, score[1] - y2), (x2, y2)]

    if sport == "volley":
        if periods and (sum(a > b for a, b in periods), sum(b > a for a, b in periods)) != score:
            periods = []
    elif sport not in _FLASHSCORE_INDIVIDUELS:
        attendu = {"hockey": 3, "basket": 4, "football_americain": 4}.get(sport, 2)
        if periods and (len(periods) != attendu or (sum(a for a, _ in periods), sum(b for _, b in periods)) != score):
            periods = []

    reg_h: float | None = float(score[0]) if sport in _FLASHSCORE_TEAM_SPORTS else None
    reg_a: float | None = float(score[1]) if sport in _FLASHSCORE_TEAM_SPORTS else None

    return MatchScore(
        sport=sport,
        home=dom,
        away=away,
        kickoff=ko,
        home_score=float(score[0]),
        away_score=float(score[1]),
        reg_home_score=reg_h,
        reg_away_score=reg_a,
        source="flashscore",
        periods=periods,
        period_labels=[str(i + 1) for i in range(len(periods))],
        league=league,
    )


def _parse_flashscore_feed(sport: str, text: str) -> list[MatchScore]:
    out: list[MatchScore] = []
    cur_league = ""
    for chunk in text.split("~"):
        if not chunk:
            continue
        kv = dict(part.split("÷", 1) for part in chunk.split("¬") if "÷" in part)
        if chunk.startswith("ZA÷"):
            cur_league = str(kv.get("ZA") or "").strip()
        elif chunk.startswith("AA÷"):
            ms = _parse_flashscore_block(sport, kv, league=cur_league)
            if ms:
                out.append(ms)
    return out


def _fetch_flashscore(client: Any, needed: dict[str, set[str]], now: datetime) -> list[MatchScore]:
    out: list[MatchScore] = []
    today_d = now.date()
    for sport, dates in needed.items():
        sid = FLASHSCORE_SPORTS.get(sport)
        if sid is None or not dates:
            continue
        for d_iso in sorted(dates):
            try:
                decalage = (date.fromisoformat(d_iso) - today_d).days
            except ValueError:
                continue
            if decalage > 0 or decalage < -7:
                continue
            try:
                r = client.get(f"{FLASHSCORE_BASE}/f_{sid}_{decalage}_0_fr-fr_1", headers=FLASHSCORE_HEADERS)
                if r.status_code != 200:
                    continue
                txt = getattr(r, "text", "") or ""
                if "AA÷" not in txt:
                    continue
                out.extend(_parse_flashscore_feed(sport, txt))
            except Exception:
                continue
    return out


# ---------------------------------------------------------------------------
# 5. 365Scores API
# ---------------------------------------------------------------------------
def _parse_365scores_game(sport: str, g: dict[str, Any]) -> MatchScore | None:
    if not isinstance(g, dict) or g.get("statusText") != "Ended":
        return None
    dom = g.get("homeCompetitor") or {}
    ext = g.get("awayCompetitor") or {}
    if g.get("isHomeAwayInverted"):
        dom, ext = ext, dom
    ko = parse_utc_dt(g.get("startTime"))
    h_name = str(dom.get("name") or "").strip()
    a_name = str(ext.get("name") or "").strip()
    hs = _int_nonneg(dom.get("score"))
    as_ = _int_nonneg(ext.get("score"))
    if not h_name or not a_name or not ko or hs is None or as_ is None:
        return None
    league = str(g.get("competitionDisplayName") or "").strip()
    return MatchScore(
        sport=sport,
        home=h_name,
        away=a_name,
        kickoff=ko,
        home_score=float(hs),
        away_score=float(as_),
        source="365scores",
        league=league,
    )


def _fetch_365scores(
    client: Any,
    needed: dict[str, set[str]],
    now: datetime,
    use_curl_cffi: bool = True,
) -> list[MatchScore]:
    out: list[MatchScore] = []
    today_d = now.date()
    session_to_close = None
    http = client
    if use_curl_cffi:
        try:
            from curl_cffi.requests import Session as CurlSession

            session_to_close = CurlSession(impersonate="chrome")
            http = session_to_close
        except Exception:
            http = client

    try:
        for sport, dates in needed.items():
            ident = SCORES365_SPORTS.get(sport)
            if ident is None or not dates:
                continue
            valid_dates: list[date] = []
            for d_iso in dates:
                try:
                    d_obj = date.fromisoformat(d_iso)
                except ValueError:
                    continue
                if 0 <= (today_d - d_obj).days <= 7:
                    valid_dates.append(d_obj)
            valid_dates.sort(reverse=True)
            seen_ids: set[Any] = set()
            for d_obj in valid_dates[:4]:
                d_fmt = d_obj.strftime("%d/%m/%Y")
                try:
                    r = http.get(
                        SCORES365_BASE,
                        params={
                            "appTypeId": 5,
                            "langId": 1,
                            "timezoneName": "UTC",
                            "userCountryId": 1,
                            "sports": ident,
                            "startDate": d_fmt,
                            "endDate": d_fmt,
                            "showOdds": "false",
                            "onlyMajorGames": "false",
                        },
                    )
                    if r.status_code != 200:
                        continue
                    doc = r.json()
                    if not isinstance(doc, dict) or not isinstance(doc.get("games", []), list):
                        continue
                    for g in doc.get("games") or []:
                        if not isinstance(g, dict):
                            continue
                        gid = g.get("id")
                        if gid is not None and gid in seen_ids:
                            continue
                        ms = _parse_365scores_game(sport, g)
                        if ms:
                            if gid is not None:
                                seen_ids.add(gid)
                            out.append(ms)
                except Exception:
                    continue
    finally:
        if session_to_close is not None:
            try:
                session_to_close.close()
            except Exception:
                pass
    return out


def fetch_recent_results(
    days_back: int = 4,
    pending_bets: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
    http_client: Any | None = None,
) -> list[MatchScore]:
    """Récupère les matchs terminés depuis ESPN, NHL officielle, LiveScore, Flashscore et 365Scores."""
    ref_now = now or datetime.now(UTC)
    needed = _build_needed_map(days_back, pending_bets, ref_now)
    if not needed:
        return []

    out: list[MatchScore] = []
    if http_client is not None:
        out.extend(_fetch_espn(http_client, needed))
        out.extend(_fetch_nhl(http_client, needed))
        out.extend(_fetch_livescore(http_client, needed))
        out.extend(_fetch_flashscore(http_client, needed, ref_now))
        out.extend(_fetch_365scores(http_client, needed, ref_now, use_curl_cffi=False))
        return out

    with httpx.Client(timeout=15.0) as client:
        out.extend(_fetch_espn(client, needed))
        out.extend(_fetch_nhl(client, needed))
        out.extend(_fetch_livescore(client, needed))
        out.extend(_fetch_flashscore(client, needed, ref_now))
        out.extend(_fetch_365scores(client, needed, ref_now, use_curl_cffi=True))
    return out


# ---------------------------------------------------------------------------
# Rapprochement et évaluation des marchés / périodes + consensus multi-sources
# ---------------------------------------------------------------------------
def _extract_period_scores(
    res: MatchScore,
    period: str,
    inverted: bool,
    market: str = "",
) -> tuple[float, float] | None:
    if market in ("JEUX_TOTAL", "JEUX_HANDICAP") or (
        res.sport == "volley" and market in ("POINTS_TOTAL", "POINTS_HANDICAP")
    ):
        if not res.periods:
            return None
        hs = float(sum(p[0] for p in res.periods))
        as_ = float(sum(p[1] for p in res.periods))
        return (as_, hs) if inverted else (hs, as_)

    per = period.upper().strip() or "MATCH"
    hs: float
    as_: float
    if per == "MATCH":
        if res.sport == "football" and res.reg_home_score is not None and res.reg_away_score is not None:
            hs, as_ = res.reg_home_score, res.reg_away_score
        else:
            hs, as_ = res.home_score, res.away_score
    elif per == "TEMPS_REG":
        # Garde-fou strict : ne jamais régler TEMPS_REG sur un score prolongation
        if res.reg_home_score is None or res.reg_away_score is None:
            return None
        hs, as_ = res.reg_home_score, res.reg_away_score
    elif per == "MT1":
        if res.sport in ("football", "handball", "rugby") and len(res.periods) >= 1:
            hs, as_ = float(res.periods[0][0]), float(res.periods[0][1])
        elif res.sport in ("basket", "football_americain") and len(res.periods) >= 2:
            hs = float(res.periods[0][0] + res.periods[1][0])
            as_ = float(res.periods[0][1] + res.periods[1][1])
        else:
            return None
    elif per == "MT2":
        if res.sport in ("football", "handball", "rugby") and len(res.periods) >= 2:
            hs, as_ = float(res.periods[1][0]), float(res.periods[1][1])
        elif res.sport in ("basket", "football_americain") and len(res.periods) >= 4:
            hs = float(res.periods[2][0] + res.periods[3][0])
            as_ = float(res.periods[2][1] + res.periods[3][1])
        else:
            return None
    elif per in ("P1", "P2", "P3"):
        idx = int(per[1:]) - 1
        if len(res.periods) <= idx:
            return None
        hs, as_ = float(res.periods[idx][0]), float(res.periods[idx][1])
    elif per in ("QT1", "QT2", "QT3", "QT4"):
        idx = int(per[2:]) - 1
        if len(res.periods) <= idx:
            return None
        hs, as_ = float(res.periods[idx][0]), float(res.periods[idx][1])
    elif per in ("SET1", "SET2", "SET3"):
        idx = int(per[3:]) - 1
        if len(res.periods) <= idx:
            return None
        hs, as_ = float(res.periods[idx][0]), float(res.periods[idx][1])
    else:
        return None

    return (as_, hs) if inverted else (hs, as_)


def _format_score(hs: float, as_: float) -> str:
    h_str = str(int(hs)) if hs == int(hs) else f"{hs:.1f}"
    a_str = str(int(as_)) if as_ == int(as_) else f"{as_:.1f}"
    return f"{h_str}-{a_str}"


def _evaluate_bet_on_score(bet: dict[str, Any], res: MatchScore, inverted: bool) -> tuple[str, str] | None:
    sport = str(bet["sport"])
    market = str(bet["market"]).upper().strip()
    period = str(bet["period"]).upper().strip()
    outcome = str(bet["outcome"]).upper().strip()
    line = bet.get("line")

    if res.cancelled:
        return "void", "Annulé/Forfait"
    if res.retired and sport == "tennis":
        return "void", "Abandon"

    pair = _extract_period_scores(res, period, inverted, market=market)
    if pair is None:
        return None
    hs, as_ = pair
    score_txt = _format_score(hs, as_)

    if market == "RESULTAT_1N2":
        winner = "DOM" if hs > as_ else ("EXT" if as_ > hs else "NUL")
        return ("won" if outcome == winner else "lost"), score_txt
    if market in ("VAINQUEUR", "DRAW_NO_BET"):
        if hs == as_:
            return "void", score_txt
        winner = "DOM" if hs > as_ else "EXT"
        return ("won" if outcome == winner else "lost"), score_txt
    if market == "DOUBLE_CHANCE":
        if outcome in ("DOM_NUL", "1X", "1N"):
            return ("won" if hs >= as_ else "lost"), score_txt
        if outcome in ("EXT_NUL", "X2", "N2"):
            return ("won" if as_ >= hs else "lost"), score_txt
        if outcome in ("DOM_EXT", "12"):
            return ("won" if hs != as_ else "lost"), score_txt
        return None
    if market == "BOTH_TEAMS_TO_SCORE":
        btts = hs > 0 and as_ > 0
        if outcome in ("YES", "OUI"):
            return ("won" if btts else "lost"), score_txt
        if outcome in ("NO", "NON"):
            return ("won" if not btts else "lost"), score_txt
        return None
    if market in ("TOTAL", "SETS_TOTAL", "JEUX_TOTAL", "POINTS_TOTAL") and line is not None:
        tot = hs + as_
        fline = float(line)
        if abs(tot - fline) < 1e-9:
            return "void", score_txt
        if outcome == "PLUS":
            return ("won" if tot > fline else "lost"), score_txt
        if outcome == "MOINS":
            return ("won" if tot < fline else "lost"), score_txt
        return None
    if market == "TOTAL_DOM" and line is not None:
        fline = float(line)
        if abs(hs - fline) < 1e-9:
            return "void", score_txt
        if outcome == "PLUS":
            return ("won" if hs > fline else "lost"), score_txt
        if outcome == "MOINS":
            return ("won" if hs < fline else "lost"), score_txt
        return None
    if market == "TOTAL_EXT" and line is not None:
        fline = float(line)
        if abs(as_ - fline) < 1e-9:
            return "void", score_txt
        if outcome == "PLUS":
            return ("won" if as_ > fline else "lost"), score_txt
        if outcome == "MOINS":
            return ("won" if as_ < fline else "lost"), score_txt
        return None
    if market in ("HANDICAP", "SETS_HANDICAP", "JEUX_HANDICAP", "POINTS_HANDICAP") and line is not None:
        diff = (hs + float(line)) - as_
        if abs(diff) < 1e-9:
            return "void", score_txt
        if outcome == "DOM":
            return ("won" if diff > 0 else "lost"), score_txt
        if outcome == "EXT":
            return ("won" if diff < 0 else "lost"), score_txt
        return None
    return None


def _match_bet_to_result(bet: dict[str, Any], res: MatchScore, ko: datetime) -> tuple[float, bool] | None:
    sport = str(bet["sport"])
    home = str(bet["home"])
    away = str(bet["away"])
    bet_league = str(bet.get("league") or "")
    use_league = bool(res.league)
    la = bet_league if use_league else ""
    lb = res.league if use_league else ""

    pairs = [(res.home, res.away), *res.alt_names]
    best: tuple[float, bool] | None = None
    for rh, ra in pairs:
        m = match_pair_score(
            home,
            away,
            ko,
            rh,
            ra,
            res.kickoff,
            sport=sport,
            min_side=0.75,
            min_avg=0.82,
            league_a=la,
            league_b=lb,
        )
        if not m and sport == "tennis" and abs((ko - res.kickoff).total_seconds()) <= 12 * 3600:
            if extract_category_flags(home, away, la) == extract_category_flags(rh, ra, lb):
                sh_d = team_similarity(home, rh, sport="tennis")
                sa_d = team_similarity(away, ra, sport="tennis")
                avg_d = 0.5 * (sh_d + sa_d)
                sh_i = team_similarity(home, ra, sport="tennis")
                sa_i = team_similarity(away, rh, sport="tennis")
                avg_i = 0.5 * (sh_i + sa_i)
                if avg_d >= avg_i and sh_d >= 0.88 and sa_d >= 0.88 and avg_d >= 0.92:
                    m = (round(avg_d, 4), False)
                elif avg_i > avg_d and sh_i >= 0.88 and sa_i >= 0.88 and avg_i >= 0.92:
                    m = (round(avg_i, 4), True)
        if m and (best is None or m[0] > best[0]):
            best = m
    return best


def settle_bet_against_results(
    bet: dict[str, Any],
    results: list[MatchScore],
    now: datetime | None = None,
) -> tuple[str, str, str] | None:
    """Retourne `(status, score_text, source)` avec consensus multi-sources, sinon None."""
    ko = parse_utc_dt(bet.get("kickoff"))
    if not ko:
        return None
    sport = str(bet["sport"])

    # Garde la meilleure correspondance par source distincte
    matched_by_src: dict[str, tuple[float, MatchScore, bool]] = {}
    for res in results:
        if res.sport != sport:
            continue
        m = _match_bet_to_result(bet, res, ko)
        if not m:
            continue
        score_sim, inverted = m
        prev = matched_by_src.get(res.source)
        if prev is None or score_sim > prev[0]:
            matched_by_src[res.source] = (score_sim, res, inverted)

    if not matched_by_src:
        return None

    evals: list[tuple[str, str, str, MatchScore]] = []
    for src, (_sim, res, inverted) in matched_by_src.items():
        ev = _evaluate_bet_on_score(bet, res, inverted)
        if ev is not None:
            evals.append((src, ev[0], ev[1], res))

    if not evals:
        return None

    if len(evals) == 1:
        src, status, score_txt, res = evals[0]
        if src in _PRIMARY_SOURCES or now is None or res.cancelled:
            return status, score_txt, src
        if src in _WEB_SOURCES:
            elapsed_s = (now - ko).total_seconds()
            min_wait_s = (3 * 3600) if sport in _FAST_SINGLE_WEB_SPORTS else (6 * 3600)
            if elapsed_s >= min_wait_s:
                return status, score_txt, src
        return None

    # Plusieurs sources distinctes : consensus exact (unanimité ou super-majorité >= 3 et >= 3x les autres)
    buckets: dict[tuple[str, str], list[str]] = {}
    for src, status, score_txt, _res in evals:
        buckets.setdefault((status, score_txt), []).append(src)

    if len(buckets) == 1:
        (status, score_txt), srcs = next(iter(buckets.items()))
        return status, score_txt, "+".join(sorted(srcs))

    ranked = sorted(buckets.items(), key=lambda kv: len(kv[1]), reverse=True)
    top_key, top_srcs = ranked[0]
    other_cnt = len(evals) - len(top_srcs)
    if len(top_srcs) >= 3 and len(top_srcs) >= 3 * other_cnt:
        return top_key[0], top_key[1], "+".join(sorted(top_srcs))
    return None
