"""Revérification live Unibet juste avant Pushover Niveau 1 (évite pages 410 et cotes chutées)."""
from __future__ import annotations

import html as html_lib
import json
import re
from collections.abc import Callable
from typing import Any

from edge_ultime.models import Opportunity
from edge_ultime.sources.base import safe_float, safe_odds
from edge_ultime.sources.unibet_psel import _classify_market, _norm

_RE_STATE = re.compile(r'<script[^>]*id=["\']serverApp-state["\'][^>]*>(.*?)</script>', re.S)
_RE_NUM = re.compile(r"[-+]?\d+(?:[.,]\d+)?")

_DEFAULT_HEADERS = {"Accept": "text/html", "Accept-Language": "fr-FR,fr;q=0.9"}


def extract_events_from_html(status_code: int, raw_html: str) -> list[dict[str, Any]] | None:
    """Extrait `EventsDetail.events` de `serverApp-state` ; `[]` si 404/410, `None` si illisible."""
    if status_code in (404, 410):
        return []
    if status_code != 200 or not raw_html:
        return None
    m = _RE_STATE.search(raw_html)
    if not m:
        return None
    payload_str = html_lib.unescape(m.group(1)).replace("&q;", '"')
    try:
        doc = json.loads(payload_str)
    except ValueError:
        return None
    detail = doc.get("EventsDetail") if isinstance(doc, dict) else None
    if not isinstance(detail, dict):
        return None
    evs = detail.get("events")
    return [e for e in evs if isinstance(e, dict)] if isinstance(evs, list) else None


def _default_reader(url: str) -> tuple[int, str]:
    from curl_cffi.requests import Session

    sess = Session(impersonate="chrome")
    r = sess.get(url, headers=_DEFAULT_HEADERS, timeout=10)
    return r.status_code, r.text


def _outcome_matches(opp: Opportunity, odesc: str, home: str, away: str) -> tuple[bool, float | None]:
    olow = _norm(odesc)
    home_n = _norm(home)
    away_n = _norm(away)
    mk = opp.market
    oc = None
    ln: float | None = None

    if mk == "RESULTAT_1N2":
        if olow == "1" or olow == home_n or olow.startswith(home_n + " "):
            oc = "DOM"
        elif olow in ("x", "n", "nul", "match nul", "draw"):
            oc = "NUL"
        elif olow == "2" or olow == away_n or olow.startswith(away_n + " "):
            oc = "EXT"
    elif mk in ("VAINQUEUR", "DRAW_NO_BET"):
        if olow == "1" or olow == home_n or olow.startswith(home_n + " "):
            oc = "DOM"
        elif olow == "2" or olow == away_n or olow.startswith(away_n + " "):
            oc = "EXT"
    elif mk == "BOTH_TEAMS_TO_SCORE":
        oc = "YES" if olow in ("oui", "yes") else ("NO" if olow in ("non", "no") else None)
    elif mk.endswith("TOTAL") or mk in ("TOTAL_DOM", "TOTAL_EXT"):
        if olow.startswith("plus"):
            oc = "PLUS"
        elif olow.startswith("moins"):
            oc = "MOINS"
        m_ln = _RE_NUM.search(odesc)
        if m_ln:
            ln = safe_float(m_ln.group(0))
    elif mk.endswith("HANDICAP"):
        if olow == home_n or olow.startswith(home_n + " ") or olow.startswith(home_n + "("):
            oc = "DOM"
        elif olow == away_n or olow.startswith(away_n + " ") or olow.startswith(away_n + "("):
            oc = "EXT"
        m_ln = re.search(r"\(([+-]?\d+(?:[.,]\d+)?)\)", odesc) or _RE_NUM.search(
            odesc.replace(home, "").replace(away, "")
        )
        if m_ln:
            val = safe_float(m_ln.group(1) if m_ln.lastindex else m_ln.group(0))
            if val is not None:
                ln = val if oc == "DOM" else -val

    if oc != opp.outcome:
        return False, None
    if opp.line is not None and ln is not None and abs(opp.line - ln) > 0.05:
        return False, None
    return True, ln


def verify_opportunity_live(
    opp: Opportunity,
    reader: Callable[[str], tuple[int, str]] | None = None,
) -> tuple[str, float | None]:
    """Relit la page Unibet de l'événement avant alerte Pushover.

    Retourne `(verdict, cote_relue)` avec `verdict` dans :
    - `"ok"` : sélection présente, active et `>= opp.min_odds`
    - `"match_retire"` : page 404/410 ou événement absent
    - `"cote_retiree"` : marché/issue absent, caché ou suspendu
    - `"cote_baissee"` : cote retombée sous `opp.min_odds`
    - `"non_verifiee"` : URL non unitaire / erreur réseau / blocage 403 (dans le doute, on n'empêche pas)
    """
    url = opp.url or ""
    if opp.bookmaker != "unibet_psel" or not url.startswith("https://www.unibet.fr/paris-"):
        return "non_verifiee", None

    fetch_fn = reader or _default_reader
    try:
        status_code, html_text = fetch_fn(url)
    except Exception:
        return "non_verifiee", None

    events = extract_events_from_html(status_code, html_text)
    if events is None:
        return "non_verifiee", None
    if not events:
        return "match_retire", None

    raw_id_m = re.search(r"/(\d+)/[^/]+$", url)
    target_ev = None
    if raw_id_m:
        tid = raw_id_m.group(1)
        target_ev = next((e for e in events if str(e.get("id")) == tid), None)
    if target_ev is None:
        target_ev = events[0]

    home = str((target_ev.get("opponentA") or {}).get("label") or opp.home)
    away = str((target_ev.get("opponentB") or {}).get("label") or opp.away)
    found_odds: list[float] = []

    for grp in target_ev.get("groupedMarkets") or []:
        if not isinstance(grp, dict):
            continue
        for mk in grp.get("markets") or []:
            if not isinstance(mk, dict):
                continue
            cls = _classify_market(
                str(mk.get("description") or ""),
                str(mk.get("style") or ""),
                opp.sport,
                home,
                away,
            )
            if not cls:
                continue
            market_code, period = cls
            if market_code != opp.market or period != opp.period:
                continue
            for o in mk.get("outcomes") or []:
                if not isinstance(o, dict) or o.get("hidden") or o.get("suspended"):
                    continue
                ok, _ln = _outcome_matches(opp, str(o.get("description") or ""), home, away)
                if not ok:
                    continue
                odds = safe_odds(o.get("price"))
                if odds:
                    found_odds.append(odds)

    if not found_odds:
        return "cote_retiree", None
    best_live = max(found_odds)
    if best_live < opp.min_odds:
        return "cote_baissee", best_live
    return "ok", best_live
