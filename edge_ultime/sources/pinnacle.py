"""Collecteur Pinnacle Guest API à 2 étages : Bulk Sport + Sniper Matchup temps réel."""
from __future__ import annotations

import math
import os
import statistics
import time
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from edge_ultime.config import HORIZON_HOURS, PINNACLE_FRESH_SNIPER_S
from edge_ultime.math.devig import market_margin, power_devig
from edge_ultime.models import SharpQuote
from edge_ultime.sources.base import FetchResult, parse_utc_dt

BASE = "https://guest.api.arcadia.pinnacle.com/0.1"
URL_CONFIG = "https://www.pinnacle.com/config/app.json"
DEFAULT_GUEST_KEY = "CmX2KcMrXuFmNg6YFbmTxE0y9CIrOi0R"

SPORTS: dict[int, str] = {
    29: "football",
    33: "tennis",
    4: "basket",
    19: "hockey",
    27: "rugby",
    18: "handball",
    34: "volley",
    15: "football_americain",
    3: "baseball",
}

PERIODS: dict[str, dict[int, str]] = {
    "football": {0: "MATCH", 1: "MT1"},
    "basket": {0: "MATCH", 1: "MT1", 2: "MT2", 3: "QT1", 4: "QT2", 5: "QT3", 6: "QT4"},
    "hockey": {0: "MATCH", 6: "TEMPS_REG", 1: "P1", 2: "P2", 3: "P3"},
    "tennis": {0: "MATCH", 1: "SET1", 2: "SET2"},
    "rugby": {0: "MATCH", 1: "MT1"},
    "handball": {0: "MATCH", 1: "MT1"},
    "volley": {0: "MATCH", 1: "SET1", 2: "SET2", 3: "SET3"},
    "football_americain": {0: "MATCH", 1: "MT1"},
    "baseball": {0: "MATCH"},
}

UNITS = {"Corners": "CORNERS_", "Bookings": "CARTONS_", "Games": "JEUX_", "Points": "POINTS_"}


def american_to_decimal(price: Any) -> float | None:
    if isinstance(price, bool) or price is None:
        return None
    try:
        p = float(price)
    except (TypeError, ValueError):
        return None
    if p == 0.0 or not math.isfinite(p):
        return None
    dec = 1.0 + p / 100.0 if p > 0 else 1.0 + 100.0 / abs(p)
    return round(dec, 4) if math.isfinite(dec) and dec > 1.0 else None


def extract_cache_age_s(headers: httpx.Headers) -> int | None:
    """Mesure l'âge exact du cache Cloudflare via `Age`, `CF-Cache-Status` ou `Date - last-modified`."""
    cf_status = (headers.get("cf-cache-status") or "").strip().upper()
    if cf_status in ("MISS", "EXPIRED", "DYNAMIC"):
        return 0
    raw_age = headers.get("age")
    if raw_age is not None:
        try:
            n = int(str(raw_age).strip())
            if n >= 0:
                return n
        except ValueError:
            pass
    date_hdr = headers.get("date")
    lm_hdr = headers.get("last-modified")
    if date_hdr and lm_hdr:
        try:
            dt_d = parsedate_to_datetime(date_hdr)
            dt_lm = parsedate_to_datetime(lm_hdr)
            return max(0, int((dt_d - dt_lm).total_seconds()))
        except Exception:
            pass
    return None


def _resolve_api_key(client: httpx.Client) -> str:
    env_key = os.environ.get("PINNACLE_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        r = client.get(URL_CONFIG, timeout=5.0)
        if r.status_code == 200:
            doc = r.json()
            k = ((doc.get("api") or {}).get("haywire") or {}).get("apiKey")
            if isinstance(k, str) and k.strip():
                return k.strip()
    except Exception:
        pass
    return DEFAULT_GUEST_KEY


def _parse_markets_for_matchups(
    matchups: list[dict[str, Any]],
    markets: list[dict[str, Any]],
    sport: str,
    age_s: int | None,
    now: datetime,
    horizon_h: float,
    is_sniper: bool = False,
) -> list[SharpQuote]:
    horizon_dt = now + timedelta(hours=horizon_h)
    by_id: dict[int, dict[str, Any]] = {
        m["id"]: m for m in matchups if isinstance(m, dict) and isinstance(m.get("id"), int)
    }
    period_map = PERIODS.get(sport, {0: "MATCH"})
    freshness = (
        "PINNACLE_SNIPER"
        if (age_s is not None and age_s <= PINNACLE_FRESH_SNIPER_S)
        else ("PINNACLE_CACHE" if (age_s is not None and age_s <= 300) else "STALE")
    )

    quotes: list[SharpQuote] = []
    for mk in markets:
        if not isinstance(mk, dict):
            continue
        status = mk.get("status")
        if status is not None and status != "open":
            continue
        mid = mk.get("matchupId")
        mu = by_id.get(mid)
        if not mu or mu.get("isLive") or mu.get("type") != "matchup":
            continue

        parent = by_id.get(mu.get("parentId")) if mu.get("parentId") else mu
        if not parent or parent.get("isLive"):
            continue
        if mu.get("parentId") and mu.get("units") not in UNITS:
            continue
        unit_prefix = UNITS.get(mu.get("units"), "") if mu.get("parentId") else ""
        if unit_prefix in ("CORNERS_", "CARTONS_"):
            continue  # hors périmètre ANJ

        period = period_map.get(mk.get("period", 0))
        if not period:
            continue
        kickoff = parse_utc_dt(parent.get("startTime"))
        if not kickoff or kickoff <= now or kickoff > horizon_dt:
            continue

        parts = {p.get("alignment"): p.get("name") for p in (parent.get("participants") or []) if isinstance(p, dict)}
        home, away = parts.get("home"), parts.get("away")
        if not home or not away or home == away:
            continue

        prices = mk.get("prices")
        if not isinstance(prices, list) or len(prices) < 2:
            continue

        typ = mk.get("type")
        if sport == "tennis" and not unit_prefix and typ in ("spread", "total"):
            unit_prefix = "SETS_"

        parsed_rows: list[tuple[str, str, float | None, float]] = []
        valid = True
        for p in prices:
            dec = american_to_decimal(p.get("price"))
            if dec is None:
                valid = False
                break
            desig = p.get("designation")
            if typ == "moneyline":
                if len(prices) not in (2, 3):
                    valid = False
                    break
                mname = "RESULTAT_1N2" if len(prices) == 3 else "VAINQUEUR"
                oc = {"home": "DOM", "away": "EXT", "draw": "NUL"}.get(desig)
                ln = None
            elif typ == "spread":
                mname = f"{unit_prefix}HANDICAP"
                oc = {"home": "DOM", "away": "EXT"}.get(desig)
                pts = p.get("points")
                if pts is None:
                    valid = False
                    break
                ln = float(pts) if desig == "home" else -float(pts)
            elif typ == "total":
                mname = f"{unit_prefix}TOTAL"
                oc = {"over": "PLUS", "under": "MOINS"}.get(desig)
                pts = p.get("points")
                if pts is None:
                    valid = False
                    break
                ln = float(pts)
            elif typ == "team_total":
                side = mk.get("side")
                if side not in ("home", "away"):
                    valid = False
                    break
                mname = "TOTAL_DOM" if side == "home" else "TOTAL_EXT"
                oc = {"over": "PLUS", "under": "MOINS"}.get(desig)
                pts = p.get("points")
                if pts is None:
                    valid = False
                    break
                ln = float(pts)
            else:
                valid = False
                break
            if not oc:
                valid = False
                break
            parsed_rows.append((mname, oc, ln, dec))

        if not valid or len(parsed_rows) < 2:
            continue
        odds_list = [r[3] for r in parsed_rows]
        probs = power_devig(odds_list, complete=True)
        marg = market_margin(odds_list)
        if not probs:
            continue

        league = str((parent.get("league") or {}).get("name") or "")
        for (mname, oc, ln, dec), prob in zip(parsed_rows, probs):
            quotes.append(
                SharpQuote(
                    source="pinnacle",
                    sport=sport,
                    league=league,
                    match_id=str(parent["id"]),
                    home=str(home),
                    away=str(away),
                    kickoff=kickoff,
                    market=mname,
                    period=period,
                    line=ln,
                    outcome=oc,
                    raw_odds=dec,
                    fair_prob=round(prob, 6),
                    fair_odds=round(1.0 / prob, 4),
                    margin=round(marg, 4) if marg is not None else None,
                    age_s=age_s,
                    freshness=freshness,
                    collected_at=now,
                    is_sniper=is_sniper,
                    raw_matchup_id=str(parent["id"]),
                )
            )
    return quotes


def collect_pinnacle(horizon_h: float = HORIZON_HOURS, timeout_s: float = 28.0) -> FetchResult:
    """Stage 1 Bulk : collecte tous les sports actifs en parallèle sur Pinnacle Guest API + PinnFeed."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    t0 = time.monotonic()
    now = datetime.now(UTC)
    all_quotes: list[SharpQuote] = []
    match_ids: set[str] = set()
    matchups_cache: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept": "application/json",
        "Referer": "https://www.pinnacle.com/",
    }

    with httpx.Client(
        headers=headers,
        timeout=8.0,
        follow_redirects=True,
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=8),
    ) as client:
        api_key = _resolve_api_key(client)
        headers["X-API-Key"] = api_key
        client.headers.update({"X-API-Key": api_key})

        def _fetch_sport(item: tuple[int, str]) -> tuple[str, list[dict[str, Any]], list[SharpQuote], str | None]:
            sid, sp = item
            if time.monotonic() - t0 > timeout_s:
                return sp, [], [], f"budget dépassé ({sp})"
            r_mu = client.get(f"{BASE}/sports/{sid}/matchups?brandId=0")
            if r_mu.status_code != 200:
                return sp, [], [], f"{sp} matchups HTTP {r_mu.status_code}"
            r_mk = client.get(f"{BASE}/sports/{sid}/markets/straight")
            if r_mk.status_code != 200:
                return sp, [], [], f"{sp} markets HTTP {r_mk.status_code}"
            mu_list = r_mu.json()
            mk_list = r_mk.json()
            if not isinstance(mu_list, list) or not isinstance(mk_list, list):
                return sp, [], [], None
            age_s = extract_cache_age_s(r_mk.headers)
            qs = _parse_markets_for_matchups(mu_list, mk_list, sp, age_s, now, horizon_h, is_sniper=False)
            return sp, mu_list, qs, None

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {pool.submit(_fetch_sport, item): item[1] for item in SPORTS.items()}
            for fut in as_completed(futs):
                sp = futs[fut]
                try:
                    _sp, mu_list, qs, err = fut.result()
                except Exception as exc:
                    errors.append(f"{sp}: {type(exc).__name__}")
                    continue
                if err:
                    errors.append(err)
                for m in mu_list:
                    if isinstance(m, dict) and isinstance(m.get("id"), int):
                        matchups_cache[str(m["id"])] = m
                for q in qs:
                    match_ids.add(q.match_id)
                all_quotes.extend(qs)

    pf_quotes, pf_meta = _collect_pinnfeed_fresh(now=now, horizon_h=horizon_h, matchups_cache=matchups_cache)
    if pf_quotes:
        best_by_key: dict[tuple[str, str, str, float | None, str], SharpQuote] = {}
        for q in all_quotes + pf_quotes:
            k = (q.match_id, q.market, q.period, q.line, q.outcome)
            prev = best_by_key.get(k)
            prev_age = prev.age_s if (prev and prev.age_s is not None) else 999999
            cur_age = q.age_s if q.age_s is not None else 999999
            if prev is None or cur_age < prev_age:
                best_by_key[k] = q
        all_quotes = list(best_by_key.values())
        for q in pf_quotes:
            match_ids.add(q.match_id)

    latency = int((time.monotonic() - t0) * 1000)
    merged_ages = [q.age_s for q in all_quotes if q.age_s is not None]
    age_med = int(statistics.median(merged_ages)) if merged_ages else None
    return FetchResult(
        source_name="pinnacle",
        display_name="Pinnacle",
        role="sharp",
        ok=len(all_quotes) > 0,
        sharp_quotes=all_quotes,
        matches_count=len(match_ids),
        latency_ms=latency,
        error="; ".join(errors[:3]) if errors and not all_quotes else None,
        age_median_s=age_med,
        meta={"api_key": api_key, "matchups_cache": matchups_cache, "pinnfeed": pf_meta},
    )


_PINNFEED_SLUGS = {
    "football": "soccer",
    "tennis": "tennis",
    "basket": "basketball",
    "hockey": "hockey",
    "rugby": "rugby",
    "football_americain": "american-football",
    "baseball": "baseball",
}
_PINNFEED_STATE: dict[str, Any] = {
    "jour": "",
    "requetes": 0,
    "lus": {},
    "cache": {},
    "skip": set(),
    "blocked_until": None,
}


def _decimal_to_american(dec: float) -> float | None:
    if dec <= 1.0:
        return None
    return round((dec - 1.0) * 100.0, 2) if dec >= 2.0 else round(-100.0 / (dec - 1.0), 2)


def _collect_pinnfeed_fresh(
    now: datetime,
    horizon_h: float,
    timeout_s: float = 15.0,
    matchups_cache: dict[str, dict[str, Any]] | None = None,
    http_get: Any = None,
    env: dict[str, str] | None = None,
) -> tuple[list[SharpQuote], dict[str, Any]]:
    """Lit PinnFeed si `PINNFEED_KEY` est défini (espacement >= 1.1s, cache replay <= 1h, gestion quotas)."""
    from edge_ultime.config import env_float, env_int, env_str

    key = env_str(env, "PINNFEED_KEY", "PINNFEED_API_KEY")
    if not key:
        return [], {"enabled": False}

    jour = now.date().isoformat()
    if _PINNFEED_STATE.get("jour") != jour:
        blocked = _PINNFEED_STATE.get("blocked_until")
        _PINNFEED_STATE.update(
            {
                "jour": jour,
                "requetes": 0,
                "lus": {},
                "cache": {},
                "skip": set(),
                "blocked_until": blocked if (isinstance(blocked, datetime) and now < blocked) else None,
            }
        )

    pause_s = env_float(env, "PINNFEED_PAUSE_S", default=92.0)
    espacement_s = env_float(env, "PINNFEED_ESPACEMENT_S", default=1.1)
    limite = env_int(env, "PINNFEED_LIMITE_JOUR", default=950)
    sports_cfg = [s.strip().lower() for s in env_str(env, "PINNFEED_SPORTS", default="football").split(",") if s.strip()]
    sid_by_sport = {v: k for k, v in SPORTS.items()}

    out: list[SharpQuote] = []
    pf_ages: list[int] = []
    last_err: str | None = None
    http_calls = 0

    def _replay_cached(slug: str, sp_name: str) -> None:
        entry = _PINNFEED_STATE["cache"].get(slug)
        if not isinstance(entry, dict):
            return
        as_of_dt = entry.get("as_of")
        if not isinstance(as_of_dt, datetime):
            return
        age_s = max(0, int((now - as_of_dt).total_seconds()))
        if age_s > 3600:
            return
        mus = entry.get("mus") or []
        mks = entry.get("mks") or []
        if matchups_cache is not None:
            for m in mus:
                mid_s = str(m.get("id"))
                if mid_s not in matchups_cache:
                    matchups_cache[mid_s] = m
        qs = _parse_markets_for_matchups(mus, mks, sp_name, age_s, now, horizon_h, is_sniper=True)
        out.extend(qs)
        if qs:
            pf_ages.append(age_s)

    client_ctx = None if http_get is not None else httpx.Client(
        headers={"x-api-key": key, "Accept": "application/json"},
        timeout=timeout_s,
    )
    try:
        for sp_name in sports_cfg:
            slug = _PINNFEED_SLUGS.get(sp_name)
            sid = sid_by_sport.get(sp_name)
            if not slug or not sid:
                continue
            if slug in _PINNFEED_STATE["skip"]:
                continue

            blocked_until = _PINNFEED_STATE.get("blocked_until")
            last_dt = _PINNFEED_STATE["lus"].get(slug)
            can_fetch = (
                (not isinstance(blocked_until, datetime) or now >= blocked_until)
                and (not limite or _PINNFEED_STATE["requetes"] < limite)
                and (not isinstance(last_dt, datetime) or (now - last_dt).total_seconds() >= pause_s)
            )
            if not can_fetch:
                _replay_cached(slug, sp_name)
                continue

            if http_calls > 0 and espacement_s > 0:
                time.sleep(espacement_s)
            try:
                req_params = {"sport": slug, "main": "true", "live": "prematch", "limit": 1000, "offset": 0}
                if http_get is not None:
                    r = http_get(
                        "https://pinnfeed.io/v1/odds",
                        params=req_params,
                        headers={"x-api-key": key, "Accept": "application/json"},
                    )
                else:
                    assert client_ctx is not None
                    r = client_ctx.get("https://pinnfeed.io/v1/odds", params=req_params)
                http_calls += 1
                _PINNFEED_STATE["requetes"] += 1
                _PINNFEED_STATE["lus"][slug] = now

                if r.status_code != 200:
                    code = None
                    retry_ms = None
                    try:
                        err_obj = (r.json() or {}).get("error")
                        if isinstance(err_obj, dict):
                            code = str(err_obj.get("code") or "") or None
                            retry_ms = err_obj.get("retryAfterMs")
                        elif isinstance(err_obj, str) and err_obj:
                            code = err_obj
                    except Exception:
                        pass
                    last_err = f"{slug}: HTTP {r.status_code}" + (f" ({code})" if code else "")
                    if code == "sport_not_in_plan":
                        _PINNFEED_STATE["skip"].add(slug)
                    if isinstance(retry_ms, (int, float)) and not isinstance(retry_ms, bool) and retry_ms > 0:
                        _PINNFEED_STATE["blocked_until"] = now + timedelta(milliseconds=float(retry_ms))
                    _replay_cached(slug, sp_name)
                    continue

                doc = r.json()
                as_of_dt = parse_utc_dt(doc.get("asOf")) if isinstance(doc, dict) else None
                eff_as_of = as_of_dt or now
                age_s = max(0, int((now - eff_as_of).total_seconds()))
                mus: list[dict[str, Any]] = []
                mks: list[dict[str, Any]] = []
                for ev in (doc.get("events") or []):
                    if not isinstance(ev, dict) or ev.get("special") or ev.get("live") or not isinstance(ev.get("id"), int):
                        continue
                    lig = ev.get("league") if isinstance(ev.get("league"), dict) else {}
                    mu_obj = {
                        "id": ev["id"],
                        "type": "matchup",
                        "parentId": ev.get("parentId"),
                        "units": ev.get("units"),
                        "participants": [
                            {"alignment": "home", "name": ev.get("home")},
                            {"alignment": "away", "name": ev.get("away")},
                        ],
                        "startTime": ev.get("startTime"),
                        "league": {"name": lig.get("name")},
                        "isLive": False,
                    }
                    mus.append(mu_obj)
                    if matchups_cache is not None:
                        mid_s = str(ev["id"])
                        if mid_s not in matchups_cache:
                            matchups_cache[mid_s] = mu_obj
                    for m in ev.get("markets") or []:
                        if not isinstance(m, dict) or m.get("live"):
                            continue
                        prices = []
                        for o in m.get("outcomes") or []:
                            if not isinstance(o, dict):
                                continue
                            ap = o.get("american")
                            if not isinstance(ap, (int, float)) or isinstance(ap, bool) or ap == 0:
                                dval = o.get("decimal")
                                ap = _decimal_to_american(float(dval)) if isinstance(dval, (int, float)) and not isinstance(dval, bool) else None
                            if ap is not None:
                                prices.append({"designation": o.get("name"), "points": o.get("points"), "price": ap})
                        if len(prices) >= 2:
                            mks.append(
                                {
                                    "matchupId": ev["id"],
                                    "type": m.get("type"),
                                    "period": m.get("period", 0),
                                    "side": m.get("side"),
                                    "prices": prices,
                                }
                            )
                _PINNFEED_STATE["cache"][slug] = {"as_of": eff_as_of, "mus": mus, "mks": mks, "sport": sp_name}
                qs = _parse_markets_for_matchups(mus, mks, sp_name, age_s, now, horizon_h, is_sniper=True)
                out.extend(qs)
                if qs:
                    pf_ages.append(age_s)
            except Exception as exc:
                last_err = f"{slug}: {type(exc).__name__}"
                _replay_cached(slug, sp_name)
                continue
    finally:
        if client_ctx is not None:
            client_ctx.close()

    return out, {
        "enabled": True,
        "quotes": len(out),
        "age_s": min(pf_ages) if pf_ages else None,
        "error": last_err,
        "requetes": _PINNFEED_STATE["requetes"],
    }


def fetch_single_matchup_fresh(
    matchup_ids: list[tuple[str, str]],
    matchups_cache: dict[str, dict[str, Any]],
    api_key: str,
    horizon_h: float = HORIZON_HOURS,
) -> dict[str, list[SharpQuote]]:
    """Stage 2 Sniper : re-interroge /matchups/{id}/markets/straight en parallèle (0–30s)."""
    if not matchup_ids:
        return {}
    from concurrent.futures import ThreadPoolExecutor, as_completed

    now = datetime.now(UTC)
    refreshed: dict[str, list[SharpQuote]] = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36",
        "Accept": "application/json",
        "Referer": "https://www.pinnacle.com/",
        "X-API-Key": api_key,
    }

    with httpx.Client(
        headers=headers,
        timeout=5.0,
        limits=httpx.Limits(max_connections=8, max_keepalive_connections=6),
    ) as client:
        def _fetch_one(item: tuple[str, str]) -> tuple[str, list[SharpQuote]]:
            mid, sport = item
            parent = matchups_cache.get(mid)
            if not parent:
                return mid, []
            r = client.get(f"{BASE}/matchups/{mid}/markets/straight")
            if r.status_code != 200:
                return mid, []
            mk_list = r.json()
            if not isinstance(mk_list, list):
                return mid, []
            age_s = extract_cache_age_s(r.headers)
            rel_mu = [m for m in matchups_cache.values() if str(m.get("id")) == mid or str(m.get("parentId")) == mid]
            return mid, _parse_markets_for_matchups(rel_mu, mk_list, sport, age_s, now, horizon_h, is_sniper=True)

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_fetch_one, item) for item in matchup_ids[:60]]
            for fut in as_completed(futs):
                try:
                    mid, qs = fut.result()
                    if qs:
                        refreshed[mid] = qs
                except Exception:
                    continue
    return refreshed
