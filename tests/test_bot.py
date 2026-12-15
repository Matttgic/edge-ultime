"""Tests complets du bot unifié Edge Ultime (zéro appel réseau externe)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from edge_ultime.alertes.pushover import PushoverRouter, is_quiet_hours
from edge_ultime.alertes.verif_unibet import extract_events_from_html, verify_opportunity_live
from edge_ultime.cli import main as cli_main
from edge_ultime.config import (
    get_bankroll,
    get_periode_s,
    get_publication_s,
    get_pushover_creds,
    get_turf_max_bets_day,
    get_turf_mode,
    get_turf_stake_eur,
)
from edge_ultime.db import Database
from edge_ultime.engine import turf_daemon
from edge_ultime.engine.ep2 import detect_ep2_opportunities
from edge_ultime.engine.ledger import LedgerService
from edge_ultime.engine.scanner import EdgeScanner
from edge_ultime.math.arbitrage import find_anj_middles
from edge_ultime.math.harville import harville_place_probs
from edge_ultime.models import BookQuote, MiddleOpp, Opportunity, SharpQuote, Surebet, SurebetLeg
from edge_ultime.sources.base import FetchResult
from edge_ultime.sources.unibet_psel import parse_relay_token_payload
from edge_ultime.turf import live
from edge_ultime.turf.store import Store

PARIS_TZ = ZoneInfo("Europe/Paris")


def _make_opp(**overrides) -> Opportunity:
    now = overrides.pop("detected_at", datetime(2026, 12, 14, 13, 0, tzinfo=UTC))
    base = {
        "id": "opp1234567890",
        "match_key": "football|2026-12-14|psg|lyon",
        "sport": "football",
        "league": "Ligue 1",
        "home": "PSG",
        "away": "Lyon",
        "kickoff": now + timedelta(hours=4),
        "market": "RESULTAT_1N2",
        "period": "MATCH",
        "line": None,
        "outcome": "DOM",
        "bookmaker": "pmu",
        "bookmaker_label": "PMU",
        "book_odds": 2.20,
        "fair_prob": 0.50,
        "fair_odds": 2.00,
        "raw_edge": 0.10,
        "eff_edge": 0.06,
        "min_odds": 2.07,
        "verdict": "JOUER",
        "confidence": 85,
        "kelly_stake_pct": 0.015,
        "kelly_stake_eur": 15.0,
        "sharp_sources": ["pinnacle"],
        "sharp_details": [],
        "primary_sharp": "pinnacle",
        "sharp_age_s": 25,
        "freshness_tier": "PINNACLE_SNIPER",
        "steam_warning": False,
        "url": "https://www.pmu.fr/sport/",
        "detected_at": now,
    }
    base.update(overrides)
    return Opportunity(**base)


# ---------------------------------------------------------------------------
# 1. Config & compatibilité double .env (Edge Ultime / cotes-value)
# ---------------------------------------------------------------------------
def test_config_dual_env_and_defaults():
    # Compatibilité clés cotes-value historiques
    env_cv = {
        "PUSHOVER_APP_TOKEN": "tok_cv_12345",
        "PUSHOVER_USER_KEY": "usr_cv_67890",
        "PUSHOVER_BANKROLL": "1500",
        "PERIODE_S": "45",
        "PUBLICATION_S": "240",
    }
    assert get_pushover_creds(env_cv) == ("tok_cv_12345", "usr_cv_67890")
    assert get_bankroll(env_cv) == 1500.0
    assert get_turf_mode(env_cv) == "paper"  # Porte 1 verrouillée par défaut
    assert get_turf_stake_eur(env_cv) == 2.0
    assert get_turf_max_bets_day(env_cv) == 22
    assert get_periode_s(env_cv) == 45
    assert get_publication_s(env_cv) == 240

    # Priorité clés EDGE_* + bornes de sécurité
    env_edge = {
        **env_cv,
        "EDGE_PUSHOVER_TOKEN": "tok_edge",
        "EDGE_PUSHOVER_USER": "usr_edge",
        "EDGE_BANKROLL": "2000",
        "TURF_MODE": "live",
        "TURF_STAKE_EUR": "99",
    }
    assert get_pushover_creds(env_edge) == ("tok_edge", "usr_edge")
    assert get_bankroll(env_edge) == 2000.0
    assert get_turf_mode(env_edge) == "live"
    assert get_turf_stake_eur(env_edge) == 5.0  # Plafonné à 5 € max

    assert get_turf_stake_eur({"TURF_STAKE_EUR": "0.2"}) == 1.0  # Plancher 1 €
    assert get_periode_s({"PERIODE_S": "5"}) == 20
    assert get_publication_s({"PUBLICATION_S": "10"}) == 60


# ---------------------------------------------------------------------------
# 2. Pushover 4 niveaux, heures calmes, récap 07h45, dédup 72h & limitation ANJ
# ---------------------------------------------------------------------------
def test_pushover_4_tiers_quiet_hours_recap_and_limitation(tmp_path: Path):
    db = Database(tmp_path / "push.db")
    sent_payloads: list[dict] = []

    def fake_post(_url: str, body: dict) -> int:
        sent_payloads.append(body)
        return 200

    env = {"PUSHOVER_APP_TOKEN": "tok_test", "PUSHOVER_USER_KEY": "usr_test", "TURF_MODE": "paper"}
    router = PushoverRouter(db, http_post=fake_post, unibet_verifier=lambda _o: ("ok", 2.25), env=env)

    # Heures calmes Europe/Paris
    night_paris = datetime(2026, 12, 14, 2, 15, tzinfo=PARIS_TZ).astimezone(UTC)
    day_paris = datetime(2026, 12, 14, 14, 0, tzinfo=PARIS_TZ).astimezone(UTC)
    assert is_quiet_hours(datetime(2026, 12, 14, 23, 35, tzinfo=PARIS_TZ))
    assert is_quiet_hours(night_paris)
    assert not is_quiet_hours(day_paris)

    # Nuit : Level 1 passe, Level 2 est mis en file récap 07h45
    opp_lvl2 = _make_opp(
        id="lvl2_night",
        raw_edge=0.05,
        sharp_sources=["pinnacle"],
        sharp_age_s=20,
        detected_at=night_paris,
        kickoff=night_paris + timedelta(hours=12),
    )
    opp_lvl1 = _make_opp(id="lvl1_night", raw_edge=0.11, sharp_sources=["pinnacle"], sharp_age_s=20, detected_at=night_paris)
    sb = Surebet(
        id="sb_1",
        match_key="tennis|2026-12-14|a|b",
        sport="tennis",
        league="ATP",
        home="Alcaraz",
        away="Sinner",
        kickoff=night_paris + timedelta(hours=6),
        market="VAINQUEUR",
        period="MATCH",
        inv_sum=0.985,
        roi_pct=1.52,
        legs=[
            SurebetLeg(outcome="DOM", bookmaker="pmu", bookmaker_label="PMU", odds=2.1, stake_pct=48.0, url="https://www.pmu.fr"),
            SurebetLeg(outcome="EXT", bookmaker="winamax", bookmaker_label="Winamax", odds=1.96, stake_pct=52.0, url="https://www.winamax.fr"),
        ],
        detected_at=night_paris,
    )
    mid_freeroll = MiddleOpp(
        id="mid_free",
        match_key="football|2026-12-14|x|y",
        sport="football",
        league="L1",
        home="Nice",
        away="Lens",
        kickoff=night_paris + timedelta(hours=5),
        market="TOTAL",
        period="MATCH",
        over_bookmaker="pmu",
        over_bookmaker_label="PMU",
        over_line=1.5,
        over_odds=2.05,
        over_url="https://www.pmu.fr",
        under_bookmaker="winamax",
        under_bookmaker_label="Winamax",
        under_line=2.5,
        under_odds=2.05,
        under_url="https://www.winamax.fr",
        middle_prob=0.22,
        ev_pct=12.0,
        worst_loss_pct=2.5,
        middle_win_pct=105.0,
        estimated_model="Référence exacte",
        stake_over_eur=50.0,
        stake_under_eur=50.0,
        worst_loss_eur=2.5,
        is_freeroll=True,
        detected_at=night_paris,
    )

    res_nuit = router.dispatch_cycle([opp_lvl2, opp_lvl1], middles=[mid_freeroll], surebets=[sb], now=night_paris)
    assert res_nuit["sent"] == 3  # freeroll + surebet + lvl1
    assert res_nuit["queued"] == 1  # lvl2 en file d'attente récap
    assert all(p["priority"] == 1 and p["sound"] == "cashregister" for p in sent_payloads)

    # Récap matinal : bloqué avant 07h45, envoyé 1 seule fois après 07h45
    early = datetime(2026, 12, 14, 7, 35, tzinfo=PARIS_TZ).astimezone(UTC)
    recap_time = datetime(2026, 12, 14, 7, 48, tzinfo=PARIS_TZ).astimezone(UTC)
    assert router.send_morning_recap(now=early) is False
    assert router.send_morning_recap(now=recap_time) is True
    assert sent_payloads[-1]["priority"] == -1
    assert "récap matinal" in sent_payloads[-1]["title"].lower()
    assert router.send_morning_recap(now=recap_time + timedelta(minutes=10)) is False  # 1 fois/jour max

    # Jour : Level 2 envoie avec pied 1-tap + dédup 72h
    sent_payloads.clear()
    opp_day = _make_opp(id="day_lvl2", raw_edge=0.055, sharp_sources=["pinnacle"], sharp_age_s=25, detected_at=day_paris)
    res_day = router.dispatch_cycle([opp_day], now=day_paris)
    assert res_day["sent"] == 1
    assert sent_payloads[0]["priority"] == 0
    assert sent_payloads[0]["sound"] == "pushover"
    assert "r=joue" in sent_payloads[0]["message"]
    assert "r=refuse" in sent_payloads[0]["message"]
    assert "r=plafonne" in sent_payloads[0]["message"]
    assert "r=disparu" in sent_payloads[0]["message"]

    # Déduplication 72h sur la même opportunité
    res_dup = router.dispatch_cycle([opp_day], now=day_paris + timedelta(hours=2))
    assert res_dup["sent"] == 0

    # Level 3 Turf verrouillé en TURF_MODE=paper
    turf_sig = {"releve": "T-2", "strategie": "placemod_P_trot", "pari": "P", "nom": "Eclair", "cote_vue": 3.4, "ev": 0.14, "mise_eur": 2.0}
    turf_course = {"course_id": "2026-12-14_R1C2", "reunion": 1, "course": 2, "hippodrome": "VINCENNES", "depart": "2026-12-14T15:20+01:00", "date_pmu": "14122026"}
    assert router.send_turf_signal(turf_sig, turf_course, now=day_paris) is False

    # Level 3 Turf actif en TURF_MODE=live avec ttl=90 et sound=bike
    router_live = PushoverRouter(db, http_post=fake_post, env={**env, "TURF_MODE": "live"})
    assert router_live.send_turf_signal(turf_sig, turf_course, now=day_paris) is True
    assert sent_payloads[-1]["ttl"] == 90
    assert sent_payloads[-1]["sound"] == "bike"

    # Détecteur de limitation ANJ (>= 3 plafonds ET >= 30% récents)
    for i in range(7):
        db.record_journal_action(f"b{i}", "winamax", "joue", odds=2.1, now=day_paris)
    for i in range(3):
        db.record_journal_action(f"p{i}", "winamax", "plafonne", odds=2.1, now=day_paris)
    stats = db.check_anj_limitation("winamax", now=day_paris)
    assert stats["limited"] is True
    assert stats["ratio"] >= 0.30
    assert router.send_limitation_alert("winamax", stats, now=day_paris) is True
    assert router.send_limitation_alert("winamax", stats, now=day_paris) is False  # dédup 24h


# ---------------------------------------------------------------------------
# 3. Revérification live Unibet avant Pushover
# ---------------------------------------------------------------------------
def test_verif_unibet_live_and_pushover_skip(tmp_path: Path):
    assert extract_events_from_html(410, "") == []
    state = {
        "EventsDetail": {
            "events": [
                {
                    "id": 999111,
                    "opponentA": {"label": "PSG"},
                    "opponentB": {"label": "Lyon"},
                    "groupedMarkets": [
                        {
                            "markets": [
                                {
                                    "description": "Résultat du match",
                                    "style": "THREE_WAY",
                                    "outcomes": [
                                        {"description": "1", "price": "1.82", "hidden": False, "suspended": False},
                                        {"description": "N", "price": "3.70", "hidden": False, "suspended": False},
                                        {"description": "2", "price": "4.20", "hidden": False, "suspended": False},
                                    ],
                                }
                            ]
                        }
                    ],
                }
            ]
        }
    }
    html_page = f'<script id="serverApp-state">{json.dumps(state)}</script>'
    opp_uni = _make_opp(
        bookmaker="unibet_psel",
        bookmaker_label="Unibet / PSEL",
        book_odds=2.20,
        min_odds=2.05,
        url="https://www.unibet.fr/paris-football/ligue-1/999111/psg-lyon",
    )
    status_drop, odds_drop = verify_opportunity_live(opp_uni, reader=lambda _u: (200, html_page))
    assert status_drop == "cote_baissee"
    assert odds_drop == pytest.approx(1.82)

    opp_uni_ok = opp_uni.model_copy(update={"min_odds": 1.75})
    status_ok, odds_ok = verify_opportunity_live(opp_uni_ok, reader=lambda _u: (200, html_page))
    assert status_ok == "ok" and odds_ok == pytest.approx(1.82)

    status_410, _ = verify_opportunity_live(opp_uni, reader=lambda _u: (410, ""))
    assert status_410 == "match_retire"

    # Pushover saute l'envoi si verif_unibet indique cote_baissee
    db = Database(tmp_path / "uni.db")
    posts: list[dict] = []
    router = PushoverRouter(
        db,
        http_post=lambda _u, b: posts.append(b) or 200,
        unibet_verifier=lambda o: verify_opportunity_live(o, reader=lambda _u: (200, html_page)),
        env={"PUSHOVER_APP_TOKEN": "t", "PUSHOVER_USER_KEY": "u"},
    )
    day_t = datetime(2026, 12, 14, 15, 0, tzinfo=PARIS_TZ).astimezone(UTC)
    res = router.dispatch_cycle([opp_uni.model_copy(update={"detected_at": day_t, "kickoff": day_t + timedelta(hours=3)})], now=day_t)
    assert res["skipped_live"] == 1
    assert res["sent"] == 0 and len(posts) == 0


# ---------------------------------------------------------------------------
# 4. Euria Phase A strict (jamais Hockey Poisson, legs >= 1.35, 1/match)
# ---------------------------------------------------------------------------
def test_euria_phase_a_strict():
    ko = datetime(2026, 12, 15, 20, 0, tzinfo=UTC)
    now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

    def bq(sport, book, line, outcome, odds, home="Alpha", away="Beta"):
        return BookQuote(
            bookmaker=book,
            bookmaker_label=book.upper(),
            sport=sport,
            league="Ligue Test",
            match_id=f"{sport}_{book}",
            home=home,
            away=away,
            kickoff=ko,
            market="TOTAL",
            period="MATCH",
            line=line,
            outcome=outcome,
            odds=odds,
            collected_at=now,
            url=f"https://www.{book}.fr",
        )

    # Football Poisson autorisé + 1 meilleur milieu par match + cotes < 1.35 rejetées
    foot_quotes = [
        bq("football", "pmu", 1.5, "PLUS", 1.50),
        bq("football", "winamax", 3.5, "MOINS", 1.45),
        bq("football", "betclic", 2.5, "MOINS", 1.72),
        # Jambe < 1.35 doit être rejetée même si énorme
        bq("football", "netbet", 0.5, "PLUS", 1.18),
    ]
    foot_sharp = {
        next(iter({f"football|2026-12-15|alpha|beta"})): {
            ("TOTAL", "MATCH", 2.5, "PLUS"): 0.54,
        }
    }
    mids = find_anj_middles(foot_quotes, foot_sharp, min_ev_pct=-50.0, bankroll=1000.0)
    assert len(mids) <= 1  # Au plus 1 milieu par match_key
    if mids:
        assert mids[0].over_odds >= 1.35 and mids[0].under_odds >= 1.35
        assert mids[0].estimated_model == "Poisson Foot ajusté"

    # Freeroll exact sur Football avec 2 lignes sharp explicites
    exact_quotes = [
        bq("football", "pmu", 1.5, "PLUS", 2.10, home="Lyon", away="Lille"),
        bq("football", "winamax", 2.5, "MOINS", 2.10, home="Lyon", away="Lille"),
    ]
    exact_sharp = {
        "football|2026-12-15|lyon|lille": {
            ("TOTAL", "MATCH", 1.5, "PLUS"): 0.72,
            ("TOTAL", "MATCH", 2.5, "MOINS"): 0.55,
        }
    }
    exact_mids = find_anj_middles(exact_quotes, exact_sharp, min_ev_pct=1.0, bankroll=1000.0)
    assert len(exact_mids) == 1
    assert exact_mids[0].is_freeroll is True
    assert exact_mids[0].stake_over_eur > 0 and exact_mids[0].stake_under_eur > 0

    # Hockey Poisson STRICTEMENT BANNI si une ligne manque
    hockey_quotes = [
        bq("hockey", "pmu", 4.5, "PLUS", 1.65, home="Rangers", away="Bruins"),
        bq("hockey", "winamax", 6.5, "MOINS", 1.75, home="Rangers", away="Bruins"),
    ]
    hockey_sharp = {
        "hockey|2026-12-15|rangers|bruins": {
            ("TOTAL", "MATCH", 5.5, "PLUS"): 0.52,
        }
    }
    assert find_anj_middles(hockey_quotes, hockey_sharp, min_ev_pct=-100.0) == []


# ---------------------------------------------------------------------------
# 5. Football EP+2 via Dixon-Coles
# ---------------------------------------------------------------------------
def test_ep2_football_dixon_coles_only():
    ko = datetime(2026, 12, 15, 21, 0, tzinfo=UTC)
    now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)

    sharps = [
        SharpQuote(source="pinnacle", sport="football", league="L1", match_id="1", home="Monaco", away="Nantes", kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="DOM", raw_odds=2.0, fair_prob=0.49, fair_odds=2.04, age_s=15, freshness="PINNACLE_SNIPER", collected_at=now),
        SharpQuote(source="pinnacle", sport="football", league="L1", match_id="1", home="Monaco", away="Nantes", kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="NUL", raw_odds=3.6, fair_prob=0.26, fair_odds=3.85, age_s=15, freshness="PINNACLE_SNIPER", collected_at=now),
        SharpQuote(source="pinnacle", sport="football", league="L1", match_id="1", home="Monaco", away="Nantes", kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="EXT", raw_odds=3.9, fair_prob=0.25, fair_odds=4.0, age_s=15, freshness="PINNACLE_SNIPER", collected_at=now),
        SharpQuote(source="pinnacle", sport="football", league="L1", match_id="1", home="Monaco", away="Nantes", kickoff=ko, market="TOTAL", period="MATCH", line=2.5, outcome="PLUS", raw_odds=1.80, fair_prob=0.56, fair_odds=1.79, age_s=15, freshness="PINNACLE_SNIPER", collected_at=now),
    ]
    books = [
        BookQuote(bookmaker="winamax", bookmaker_label="Winamax", sport="football", league="L1", match_id="w1", home="Monaco", away="Nantes", kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="DOM", odds=2.08, collected_at=now, url="https://www.winamax.fr", ep_included=True),
        BookQuote(bookmaker="pmu", bookmaker_label="PMU", sport="football", league="L1", match_id="p1", home="Monaco", away="Nantes", kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="DOM", odds=2.20, collected_at=now, url="https://www.pmu.fr", ep_included=False),
        BookQuote(bookmaker="winamax", bookmaker_label="Winamax", sport="tennis", league="ATP", match_id="t1", home="Monaco", away="Nantes", kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="DOM", odds=2.20, collected_at=now, url="https://www.winamax.fr", ep_included=True),
    ]
    opps = detect_ep2_opportunities(sharps, books, bankroll=1000.0, min_ev=0.02, min_bonus=0.01)
    assert len(opps) == 1
    assert opps[0].bookmaker == "winamax"
    assert opps[0].sport == "football"
    assert opps[0].p_ep2 > opps[0].p_win
    assert opps[0].ev >= 0.02


# ---------------------------------------------------------------------------
# 6. Harville escompté : 1ère place intacte
# ---------------------------------------------------------------------------
def test_harville_first_place_intact():
    probs = [0.40, 0.25, 0.15, 0.12, 0.08]
    p1 = harville_place_probs(probs, places=1)
    assert p1 == [pytest.approx(x, abs=1e-6) for x in probs]

    p3 = harville_place_probs(probs, places=3)
    assert sum(p3) == pytest.approx(3.0, abs=1e-4)
    p3_naive = harville_place_probs(probs, places=3, l2=1.0, l3=1.0)
    # En Lo & Bacon-Shone (l2=0.76, l3=0.62), le favori a légèrement moins de probabilité aux rangs 2/3 que Harville naïf
    assert p3[0] < p3_naive[0]


# ---------------------------------------------------------------------------
# 7. Parseur relais Unibet Supabase
# ---------------------------------------------------------------------------
def test_unibet_relay_payload_parser():
    ok = parse_relay_token_payload({"jeton": "tok_supabase_xyz", "noeuds": {"FOOT": 100, "TENN": 200, "BAD": 999}})
    assert ok == ("tok_supabase_xyz", {"FOOT": 100, "TENN": 200})
    assert parse_relay_token_payload(None) is None
    assert parse_relay_token_payload({"jeton": "", "noeuds": {"FOOT": 100}}) is None
    assert parse_relay_token_payload({"jeton": "abc", "noeuds": {"INVALID": 1}}) is None
    assert parse_relay_token_payload({"jeton": "abc", "noeuds": "bad"}) is None


# ---------------------------------------------------------------------------
# 8. Scanner end-to-end (Sniper, Anti-Steam, Ledger +3m / clôture figée) & Turf Daemon (22/j & paper)
# ---------------------------------------------------------------------------
def test_scanner_e2e_and_turf_daemon_limits(tmp_path: Path):
    db = Database(tmp_path / "scan.db")
    t0 = datetime(2026, 12, 14, 14, 0, tzinfo=PARIS_TZ).astimezone(UTC)
    ko = t0 + timedelta(hours=5)

    stale_pin = SharpQuote(
        source="pinnacle",
        sport="football",
        league="Premier League",
        match_id="9001",
        home="Arsenal",
        away="Chelsea",
        kickoff=ko,
        market="RESULTAT_1N2",
        period="MATCH",
        outcome="DOM",
        raw_odds=2.04,
        fair_prob=0.50,
        fair_odds=2.00,
        age_s=180,
        freshness="PINNACLE_CACHE",
        collected_at=t0,
        is_sniper=False,
        raw_matchup_id="9001",
    )
    pmu_q = BookQuote(
        bookmaker="pmu",
        bookmaker_label="PMU",
        sport="football",
        league="Premier League",
        match_id="pmu9001",
        home="Arsenal",
        away="Chelsea",
        kickoff=ko,
        market="RESULTAT_1N2",
        period="MATCH",
        outcome="DOM",
        odds=2.16,
        collected_at=t0,
        url="https://www.pmu.fr/sport/",
    )

    pushed: list[dict] = []
    router = PushoverRouter(db, http_post=lambda _u, b: pushed.append(b) or 200, env={"PUSHOVER_APP_TOKEN": "t", "PUSHOVER_USER_KEY": "u"})

    sniper_calls: list[list[tuple[str, str]]] = []

    def fake_sniper(pairs, _cache, _key, _hor):
        sniper_calls.append(pairs)
        return {
            "9001": [
                stale_pin.model_copy(
                    update={"age_s": 8, "freshness": "PINNACLE_SNIPER", "is_sniper": True, "fair_prob": 0.505, "fair_odds": 1.98}
                )
            ]
        }

    cols = {
        "pinnacle": lambda: FetchResult("pinnacle", "Pinnacle", "sharp", True, sharp_quotes=[stale_pin], matches_count=1, age_median_s=180, meta={"api_key": "k", "matchups_cache": {"9001": {"id": 9001}}}),
        "pmu": lambda: FetchResult("pmu", "PMU", "bookmaker", True, book_quotes=[pmu_q], matches_count=1),
    }

    scanner = EdgeScanner(db, pushover=router, collectors=cols, sniper_fn=fake_sniper)
    summary = scanner.run_cycle(mode="fast", now=t0)
    assert summary.sniper_refreshed == 1
    assert len(sniper_calls) == 1
    assert summary.opportunities_jouer == 1
    assert summary.pushover_sent == 1

    # Ledger +190s : remplit playable_odds et détecte clôture figée (< 20 min & écart < 0.1%)
    t_3m = t0 + timedelta(minutes=4)
    ledger = LedgerService(db)
    fresh_same = stale_pin.model_copy(update={"fair_prob": 0.505, "age_s": 10, "freshness": "PINNACLE_SNIPER", "collected_at": t_3m})
    upd = ledger.record_cycle_opportunities([], sharp_quotes=[fresh_same], book_quotes=[pmu_q.model_copy(update={"odds": 2.14, "collected_at": t_3m})], now=t_3m)
    assert upd["playable_updated"] == 1
    assert upd["closing_updated"] == 1
    with db.connect() as conn:
        row = conn.execute("SELECT playable_odds, closing_frozen FROM paper_bets").fetchone()
    assert row["playable_odds"] == pytest.approx(2.14)
    assert row["closing_frozen"] == 1

    # Anti-Steam : hausse brutale +6 % -> rétrogradé en PIEGE
    t_steam = t0 + timedelta(minutes=3)
    pmu_jump = pmu_q.model_copy(update={"odds": 2.30, "collected_at": t_steam})
    cols_steam = {
        "pinnacle": lambda: FetchResult("pinnacle", "Pinnacle", "sharp", True, sharp_quotes=[stale_pin.model_copy(update={"age_s": 5, "freshness": "PINNACLE_SNIPER", "is_sniper": True})], matches_count=1),
        "pmu": lambda: FetchResult("pmu", "PMU", "bookmaker", True, book_quotes=[pmu_jump], matches_count=1),
    }
    scanner2 = EdgeScanner(db, pushover=router, collectors=cols_steam, sniper_fn=fake_sniper)
    summary2 = scanner2.run_cycle(mode="fast", now=t_steam)
    assert summary2.opportunities_jouer == 0
    assert summary2.opportunities_piege >= 1

    # Turf Daemon : plafond 22 paris/jour + verrou TURF_MODE=paper (0 Pushover Turf)
    class FakePmuClient:
        def __init__(self, target_ts_ms: int):
            self.ts = target_ts_ms

        def programme(self, d):
            return {
                "programme": {
                    "reunions": [
                        {
                            "numReunion": 1,
                            "pays": {"code": "FRA"},
                            "hippodrome": {"libelleCourt": "VINCENNES", "code": "VIN"},
                            "courses": [
                                {
                                    "numReunion": 1,
                                    "numOrdre": idx,
                                    "libelle": f"Prix {idx}",
                                    "heureDepart": self.ts,
                                    "timezoneOffset": 3600000,
                                    "discipline": "ATTELE",
                                    "specialite": "TROT",
                                    "distance": 2700,
                                    "nombreDeclaresPartants": 12,
                                    "statut": "PROGRAMMEE",
                                    "paris": [{"codePari": "E_SIMPLE_GAGNANT"}, {"codePari": "E_SIMPLE_PLACE"}],
                                }
                                for idx in range(1, 11)
                            ],
                        }
                    ]
                }
            }

        def participants(self, d, r, c):
            return {"participants": [{"numPmu": n, "nom": f"Cheval{n}", "statut": "PARTANT", "dernierRapportDirect": {"rapport": 3.0 + n * 0.5}} for n in range(1, 9)]}

        def rapports_definitifs(self, d, r, c):
            return {}

        def _get(self, _p):
            return {}

    ref_t = datetime(2026, 12, 14, 14, 0, tzinfo=UTC)
    today_d = ref_t.date()
    t2_ms = int((ref_t + timedelta(minutes=2)).timestamp() * 1000)

    store = Store(tmp_path / "turf_store")
    db_turf = Database(tmp_path / "turf.db")
    db_turf.set_meta(f"turf_settled|{(today_d - timedelta(days=1)).isoformat()}", "1")
    turf_pushes: list[dict] = []
    router_t = PushoverRouter(db_turf, http_post=lambda _u, b: turf_pushes.append(b) or 200, env={"PUSHOVER_APP_TOKEN": "t", "PUSHOVER_USER_KEY": "u", "TURF_MODE": "paper"})

    orig_releve = live.releve_course
    orig_sig = live.signaux_course
    try:
        live.releve_course = lambda _cl, _d, crs: (
            pd.DataFrame([{"course_id": crs["course_id"], "num": 1, "cote": 4.2}]),
            pd.DataFrame([{"course_id": crs["course_id"], "num": 1, "nom": "Eclair", "cote": 4.2}]),
        )
        # 3 signaux par course × 10 courses = 30 candidats -> doit plafonner à 22 !
        live.signaux_course = lambda prep, _ctx, _mise: pd.DataFrame(
            [
                {"strategie": "couple_CP_1.30", "pari": "CP", "course_id": prep["course_id"].iloc[0], "num": k, "nom": f"C{k}", "cote_vue": 3.5, "p_mkt": 0.28, "p_mod": 0.34, "ev": 0.15}
                for k in (1, 2, 3)
            ]
        )
        stats_turf = turf_daemon.process_turf_cycle(
            FakePmuClient(t2_ms),
            store,
            db_turf,
            router_t,
            ctx=live.Contexte(pd.DataFrame(), 1.0, 0.873, 0.895, None, None),
            env={"TURF_MODE": "paper", "TURF_MAX_BETS_DAY": "22", "TURF_STAKE_EUR": "2"},
            now=ref_t,
            today_override=today_d,
        )
    finally:
        live.releve_course = orig_releve
        live.signaux_course = orig_sig

    assert stats_turf["daily_bets"] == 22
    assert stats_turf["signals_recorded"] == 22
    assert stats_turf["push_sent"] == 0
    assert len(turf_pushes) == 0


# ---------------------------------------------------------------------------
# 9. CLI doctor/status + migration silencieuse serveur/installer.sh
# ---------------------------------------------------------------------------
def test_cli_and_installer_migration(tmp_path: Path, capsys):
    repo_root = Path(__file__).resolve().parent.parent
    src_env = tmp_path / "cotes-value.env"
    dst_env = tmp_path / "edge-ultime.env"
    example_env = repo_root / "serveur" / "env.exemple"

    secret_tok = "SECRET_PO_TOKEN_987654321"
    secret_usr = "SECRET_PO_USER_123456789"
    secret_pf = "SECRET_PF_KEY_ABCDEF"
    src_env.write_text(
        f'PUSHOVER_APP_TOKEN="{secret_tok}"\n'
        f"PUSHOVER_USER_KEY={secret_usr}\n"
        f"PUSHOVER_BANKROLL=1500\n"
        f"PINNFEED_KEY={secret_pf}\n"
        f"PERIODE_S=45\n",
        encoding="utf-8",
    )

    proc = subprocess.run(
        ["bash", str(repo_root / "serveur" / "installer.sh"), "--migrate-only", str(src_env), str(dst_env), str(example_env)],
        capture_output=True,
        text=True,
        check=True,
    )
    # Ne jamais afficher un secret en clair dans stdout / stderr
    combined_out = proc.stdout + proc.stderr
    assert secret_tok not in combined_out
    assert secret_usr not in combined_out
    assert secret_pf not in combined_out
    assert "PUSHOVER_APP_TOKEN" in proc.stdout

    migrated = dst_env.read_text(encoding="utf-8")
    assert f"PUSHOVER_APP_TOKEN={secret_tok}" in migrated
    assert f"PUSHOVER_USER_KEY={secret_usr}" in migrated
    assert f"PINNFEED_KEY={secret_pf}" in migrated
    assert "EDGE_BANKROLL=1500" in migrated
    assert "PERIODE_S=45" in migrated
    assert "TURF_MODE=paper" in migrated

    # CLI doctor & status
    ddir = tmp_path / "cli_data"
    assert cli_main(["--data-dir", str(ddir), "doctor"]) == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert doc_out["db_ok"] is True
    assert doc_out["turf_mode"] == "paper"

    assert cli_main(["--data-dir", str(ddir), "status"]) == 0
    st_out = json.loads(capsys.readouterr().out)
    assert "cycles_done" in st_out
    assert st_out["turf_mode"] == "paper"


# ---------------------------------------------------------------------------
# 10. Améliorations Contabo : PinnFeed cache replay, Sniper alt, EP+2 fuzzy, santé
# ---------------------------------------------------------------------------
def test_pinnfeed_cache_replay_and_error_handling():
    from edge_ultime.sources import pinnacle as pin_mod

    class FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    now = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
    ko = now + timedelta(hours=3)
    calls: list[str] = []

    def fake_get(_url, params=None, headers=None):
        sport_slug = (params or {}).get("sport")
        calls.append(sport_slug)
        if sport_slug == "tennis":
            return FakeResp(403, {"error": {"code": "sport_not_in_plan"}})
        return FakeResp(
            200,
            {
                "asOf": (now - timedelta(seconds=20)).isoformat(),
                "events": [
                    {
                        "id": 777001,
                        "home": "Lens",
                        "away": "Rennes",
                        "startTime": ko.isoformat(),
                        "league": {"name": "Ligue 1"},
                        "markets": [
                            {
                                "type": "moneyline",
                                "period": 0,
                                "outcomes": [
                                    {"name": "home", "decimal": 2.05},
                                    {"name": "draw", "decimal": 3.45},
                                    {"name": "away", "decimal": 3.80},
                                ],
                            }
                        ],
                    }
                ],
            },
        )

    saved_state = dict(pin_mod._PINNFEED_STATE)
    pin_mod._PINNFEED_STATE.update({"jour": "", "requetes": 0, "lus": {}, "cache": {}, "skip": set(), "blocked_until": None})
    try:
        env = {"PINNFEED_KEY": "pf_test_key", "PINNFEED_SPORTS": "football,tennis", "PINNFEED_PAUSE_S": "90", "PINNFEED_ESPACEMENT_S": "0"}
        mu_cache: dict = {}
        qs1, meta1 = pin_mod._collect_pinnfeed_fresh(now, 48.0, matchups_cache=mu_cache, http_get=fake_get, env=env)
        assert len(qs1) == 3
        assert qs1[0].freshness == "PINNACLE_SNIPER"
        assert qs1[0].age_s == 20
        assert "777001" in mu_cache
        assert meta1["requetes"] == 2
        assert "tennis" in pin_mod._PINNFEED_STATE["skip"]

        # Cycle suivant +60s (< pause 90s) : doit rejouer le cache sans appel HTTP, et vieillir age_s (20 -> 80s)
        calls.clear()
        later = now + timedelta(seconds=60)
        qs2, meta2 = pin_mod._collect_pinnfeed_fresh(later, 48.0, http_get=fake_get, env=env)
        assert len(calls) == 0
        assert len(qs2) == 3
        assert qs2[0].age_s == 80
        assert qs2[0].freshness == "PINNACLE_CACHE"
        assert meta2["age_s"] == 80
    finally:
        pin_mod._PINNFEED_STATE.clear()
        pin_mod._PINNFEED_STATE.update(saved_state)


def test_sniper_triggers_on_stale_alt_market_even_when_main_is_fresh(tmp_path: Path):
    db = Database(tmp_path / "alt_sniper.db")
    t0 = datetime(2026, 12, 14, 15, 0, tzinfo=PARIS_TZ).astimezone(UTC)
    ko = t0 + timedelta(hours=4)

    # Match avec 1N2 frais PinnFeed (age_s=15) MAIS Total 2.5 ancien Guest API (age_s=450)
    pin_main_fresh = SharpQuote(
        source="pinnacle", sport="football", league="Ligue 1", match_id="8801", home="Nice", away="Metz",
        kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="DOM", raw_odds=1.80, fair_prob=0.55,
        fair_odds=1.82, age_s=15, freshness="PINNACLE_SNIPER", collected_at=t0, is_sniper=True, raw_matchup_id="8801",
    )
    pin_total_stale = SharpQuote(
        source="pinnacle", sport="football", league="Ligue 1", match_id="8801", home="Nice", away="Metz",
        kickoff=ko, market="TOTAL", period="MATCH", line=2.5, outcome="PLUS", raw_odds=1.95, fair_prob=0.51,
        fair_odds=1.96, age_s=450, freshness="STALE", collected_at=t0, is_sniper=False, raw_matchup_id="8801",
    )
    pmu_total = BookQuote(
        bookmaker="pmu", bookmaker_label="PMU", sport="football", league="Ligue 1", match_id="pmu88",
        home="Nice", away="Metz", kickoff=ko, market="TOTAL", period="MATCH", line=2.5, outcome="PLUS",
        odds=2.12, collected_at=t0, url="https://www.pmu.fr/sport/",
    )

    sniper_calls: list[list[tuple[str, str]]] = []

    def fake_sniper(pairs, _cache, _key, _hor):
        sniper_calls.append(pairs)
        return {"8801": [pin_total_stale.model_copy(update={"age_s": 5, "freshness": "PINNACLE_SNIPER", "is_sniper": True, "fair_prob": 0.515})]}

    cols = {
        "pinnacle": lambda: FetchResult(
            "pinnacle", "Pinnacle", "sharp", True, sharp_quotes=[pin_main_fresh, pin_total_stale],
            matches_count=1, age_median_s=15, meta={"api_key": "k", "matchups_cache": {"8801": {"id": 8801}}, "pinnfeed": {"enabled": True, "quotes": 1}},
        ),
        "pmu": lambda: FetchResult("pmu", "PMU", "bookmaker", True, book_quotes=[pmu_total], matches_count=1),
    }
    router = PushoverRouter(db, http_post=lambda _u, _b: 200, env={"PUSHOVER_APP_TOKEN": "t", "PUSHOVER_USER_KEY": "u"})
    scanner = EdgeScanner(db, pushover=router, collectors=cols, sniper_fn=fake_sniper)
    summary = scanner.run_cycle(mode="fast", now=t0)
    assert summary.sniper_refreshed == 1
    assert sniper_calls == [[("8801", "football")]]
    assert summary.extra.get("pinnfeed") == {"enabled": True, "quotes": 1}


def test_ep2_fuzzy_matched_names_via_sharp_probs():
    ko = datetime(2026, 12, 15, 21, 0, tzinfo=UTC)
    now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
    # Book écrit "PSG" vs Pinnacle "Paris Saint Germain" : sharp_probs_by_match utilise la clé canonique du bookmaker
    wina_ep = BookQuote(
        bookmaker="winamax", bookmaker_label="Winamax", sport="football", league="Ligue 1", match_id="w9",
        home="PSG", away="OM", kickoff=ko, market="RESULTAT_1N2", period="MATCH", outcome="DOM",
        odds=2.05, collected_at=now, url="https://www.winamax.fr", ep_included=True,
    )
    sharp_probs = {
        "football|2026-12-15|psg|om": {
            ("RESULTAT_1N2", "MATCH", None, "DOM"): 0.50,
            ("RESULTAT_1N2", "MATCH", None, "NUL"): 0.25,
            ("RESULTAT_1N2", "MATCH", None, "EXT"): 0.25,
            ("TOTAL", "MATCH", 2.5, "PLUS"): 0.58,
        }
    }
    opps = detect_ep2_opportunities([], [wina_ep], bankroll=1000.0, min_ev=0.02, min_bonus=0.01, sharp_probs_by_match=sharp_probs)
    assert len(opps) == 1
    assert opps[0].team_name == "PSG"
    assert opps[0].p_ep2 > 0.50


def test_health_alert_core_only_and_streak_5(tmp_path: Path):
    db = Database(tmp_path / "health.db")
    alerts: list[dict] = []
    router = PushoverRouter(db, http_post=lambda _u, b: alerts.append(b) or 200, env={"PUSHOVER_APP_TOKEN": "t", "PUSHOVER_USER_KEY": "u"})
    scanner = EdgeScanner(db, pushover=router)
    now = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)

    # Secondary bookmaker (netbet) : jamais d'alerte même à 6 échecs consécutifs
    for i in range(6):
        scanner._record_source_health(FetchResult("netbet", "NetBet", "bookmaker", False, error="HTTP 403"), now + timedelta(minutes=i))
    assert len(alerts) == 0

    # Core source (pinnacle) : pas d'alerte avant 5 échecs, exactement 1 alerte au 5e
    for i in range(4):
        scanner._record_source_health(FetchResult("pinnacle", "Pinnacle", "sharp", False, error="timeout"), now + timedelta(minutes=i))
    assert len(alerts) == 0
    scanner._record_source_health(FetchResult("pinnacle", "Pinnacle", "sharp", False, error="timeout"), now + timedelta(minutes=4))
    assert len(alerts) == 1
    assert "Pinnacle" in alerts[0]["title"]


def test_live_publisher_payload_turf_gate1_and_github_mock(tmp_path: Path, monkeypatch, capsys):
    from types import SimpleNamespace
    from edge_ultime.publisher import build_live_payload, export_and_publish, publish_to_github, write_live_snapshot

    ddir = tmp_path / "live_data"
    ddir.mkdir()
    db = Database(ddir / "edge_ultime.db")
    now = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)

    # Seed cycles, sources, sports paper bets, user bets, alert log
    opp = _make_opp(detected_at=now)
    ledger = LedgerService(db)
    ledger.record_cycle_opportunities([opp], now=now)
    ledger.settle_paper_manual(1, "won", "2-1")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO cycles(started_at, finished_at, mode, duration_s, sharp_quotes, book_quotes, matched_matches, opportunities_count, status) VALUES (?, ?, 'complete', 12.4, 5000, 8000, 120, 1, 'done')",
            (now.isoformat(), now.isoformat()),
        )
        conn.execute(
            "INSERT INTO current_opportunities(id, payload_json, updated_at) VALUES (?, ?, ?)",
            (opp.id, json.dumps(opp.model_dump(mode="json")), now.isoformat()),
        )
    db.upsert_source_health(
        {"source_name": "pinnacle", "display_name": "Pinnacle", "role": "sharp", "ok": True, "quotes_count": 5000, "matches_count": 90, "latency_ms": 210, "last_ok_at": now.isoformat(), "last_error": None, "age_median_s": 12, "updated_at": now.isoformat()}
    )
    db.mark_alert_sent("push|val|opp1", now)

    # Turf Store with T-1 settled bets (+10 % ROI) & T-2 pending
    store = Store(ddir / "turf")
    today_d = now.date()
    df_turf = pd.DataFrame(
        [
            {"ts": 1000, "date": today_d.isoformat(), "course_id": "R1C1", "fenetre": "T-1", "strategie": "couple_CG_1.30", "pari": "CG", "num": 4, "nom": "4-9", "cote_vue": 5.0, "ev": 1.25, "mise_eur": 2.0, "regle": True, "gain": 0.15, "mode": "paper"},
            {"ts": 2000, "date": today_d.isoformat(), "course_id": "R1C2", "fenetre": "T-1", "strategie": "sp_P_1.05", "pari": "P", "num": 2, "nom": "A", "cote_vue": 2.1, "ev": 1.12, "mise_eur": 2.0, "regle": True, "gain": 0.05, "mode": "paper"},
            {"ts": 3000, "date": today_d.isoformat(), "course_id": "R1C3", "fenetre": "T-2", "strategie": "couple_CP_1.30", "pari": "CP", "num": 1, "nom": "1-3", "cote_vue": 3.4, "ev": 1.18, "mise_eur": 2.0, "regle": False, "gain": float("nan"), "mode": "paper"},
        ]
    )
    store.write("paper", today_d, df_turf)

    # CLI add-bet + bilan
    rc_bet = cli_main(["--data-dir", str(ddir), "add-bet", "--sport", "tennis", "--match", "Sinner vs Alcaraz", "--bookmaker", "pmu", "--selection", "Sinner", "--odds", "2.10", "--stake", "15"])
    assert rc_bet == 0
    capsys.readouterr()

    payload = build_live_payload(ddir, db, env={"EDGE_BANKROLL": "1000", "EDGE_GITHUB_TOKEN": "secret-should-not-leak"}, now=now)
    raw_txt = json.dumps(payload)
    assert "secret-should-not-leak" not in raw_txt
    assert payload["status"] == "live"
    assert payload["server"]["cycles_done"] == 1
    assert len(payload["current_opportunities"]) == 1
    assert payload["sports_ledger"]["all"]["kpis"]["won"] == 1
    assert payload["user_bets"]["kpis"]["total"] == 1
    assert payload["turf_ledger"]["gate1"]["current_settled"] == 2
    assert payload["turf_ledger"]["gate1"]["current_roi_t1_pct"] == 10.0
    assert payload["turf_ledger"]["gate1"]["passed"] is False  # < 100 paris réglés

    snap = write_live_snapshot(ddir, payload)
    assert snap.exists()

    # Mock GitHub GET 200 -> PUT 200
    calls: list[tuple[str, str, dict]] = []

    def fake_gh_ok(method, url, **kwargs):
        calls.append((method, url, kwargs))
        if method == "GET":
            return SimpleNamespace(status_code=200, json=lambda: {"sha": "deadbeef123"})
        return SimpleNamespace(status_code=200, json=lambda: {"commit": {"sha": "newsha"}})

    pub_ok = export_and_publish(ddir, db, env={"EDGE_GITHUB_TOKEN": "tok", "EDGE_GITHUB_BRANCH": "donnees"}, http_request=fake_gh_ok, now=now)
    assert pub_ok["published"] is True
    assert len(calls) == 2
    assert calls[1][0] == "PUT"
    assert calls[1][2]["json"]["sha"] == "deadbeef123"
    assert calls[1][2]["json"]["branch"] == "donnees"

    # Mock GitHub 403 ne doit jamais planter
    def fake_gh_403(_method, _url, **_kwargs):
        return SimpleNamespace(status_code=403, json=lambda: {})

    pub_err = publish_to_github(payload, env={"EDGE_GITHUB_TOKEN": "tok"}, http_request=fake_gh_403)
    assert pub_err["published"] is False
    assert "403" in pub_err["reason"]

    # CLI bilan & publish
    assert cli_main(["--data-dir", str(ddir), "bilan"]) == 0
    out_bilan = json.loads(capsys.readouterr().out)
    assert out_bilan["status"] == "live"
    assert out_bilan["user_bets_kpis"]["total"] == 1

    monkeypatch.delenv("EDGE_GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert cli_main(["--data-dir", str(ddir), "publish"]) == 0
    out_pub = json.loads(capsys.readouterr().out)
    assert out_pub["detail"]["skipped"] is True


def test_turf_per_window_quota_disjoint_windows_and_banned_filter(tmp_path: Path):
    # 1) Fenêtres strictement disjointes (aucune course vue simultanément T-2 et T-1)
    assert turf_daemon._active_window(1.25) == "T-1"
    assert turf_daemon._active_window(1.45) == "T-1"
    assert turf_daemon._active_window(1.46) == "T-2"
    assert turf_daemon._active_window(2.00) == "T-2"
    assert turf_daemon._active_window(2.65) == "T-2"
    assert turf_daemon._active_window(2.90) is None
    assert turf_daemon._active_window(4.00) == "T-4"

    now = datetime(2026, 12, 14, 14, 0, tzinfo=UTC)
    now_ms = int(now.timestamp() * 1000)
    today_d = now.astimezone(PARIS_TZ).date()

    # 3 courses en fenêtre T-4 et 2 courses en fenêtre T-1
    departs = [
        (1, now_ms + int(4.0 * 60_000)),
        (2, now_ms + int(4.2 * 60_000)),
        (3, now_ms + int(4.4 * 60_000)),
        (4, now_ms + int(1.0 * 60_000)),
        (5, now_ms + int(1.2 * 60_000)),
    ]

    class _MockTurfClient:
        def programme(self, _d):
            return {
                "programme": {
                    "reunions": [
                        {
                            "pays": {"code": "FRA"},
                            "hippodrome": {"code": "VIN", "libelleCourt": "Vincennes"},
                            "courses": [
                                {
                                    "numReunion": 1,
                                    "numOrdre": idx,
                                    "libelle": f"Prix {idx}",
                                    "heureDepart": ms,
                                    "timezoneOffset": 3600000,
                                    "discipline": "TROT",
                                    "specialite": "ATTELE",
                                    "distance": 2700,
                                    "nombreDeclaresPartants": 12,
                                    "statut": "PROGRAMMEE",
                                    "paris": [
                                        {"codePari": "E_SIMPLE_GAGNANT"},
                                        {"codePari": "E_SIMPLE_PLACE"},
                                    ],
                                }
                                for idx, ms in departs
                            ],
                        }
                    ]
                }
            }

    store = Store(tmp_path / "turf_store")
    db_turf = Database(tmp_path / "turf.db")
    pushes: list[dict] = []
    router_t = PushoverRouter(
        db_turf,
        http_post=lambda _url, body: pushes.append(body) or 200,
        env={"PUSHOVER_APP_TOKEN": "tok", "PUSHOVER_USER_KEY": "usr", "TURF_MODE": "paper"},
    )

    orig_releve = live.releve_course
    orig_sig = live.signaux_course
    try:
        live.releve_course = lambda _cl, _d, crs: (
            pd.DataFrame([{"course_id": crs["course_id"], "num": 1, "cote": 4.2}]),
            pd.DataFrame([{"course_id": crs["course_id"], "num": 1, "nom": "Eclair", "cote": 4.2}]),
        )
        live.signaux_course = lambda prep, _ctx, _mise: pd.DataFrame(
            [
                # Stratégies bannies à EV gonflée : doivent être ignorées malgré EV = 0.99
                {"strategie": "favori_G", "pari": "G", "course_id": prep["course_id"].iloc[0], "num": 1, "nom": "C1", "cote_vue": 2.1, "p_mkt": 0.45, "p_mod": 0.50, "ev": 0.99},
                {"strategie": "steam_G", "pari": "G", "course_id": prep["course_id"].iloc[0], "num": 2, "nom": "C2", "cote_vue": 3.0, "p_mkt": 0.30, "p_mod": 0.35, "ev": 0.95},
                {"strategie": "placemod_P_trot", "pari": "P", "course_id": prep["course_id"].iloc[0], "num": 3, "nom": "C3", "cote_vue": 3.5, "p_mkt": 0.28, "p_mod": 0.34, "ev": 0.90},
                # Stratégies valides Holdout 2024-25
                {"strategie": "sp_P_1.05", "pari": "P", "course_id": prep["course_id"].iloc[0], "num": 4, "nom": "C4", "cote_vue": 4.5, "p_mkt": 0.22, "p_mod": 0.27, "ev": 0.12},
                {"strategie": "couple_CG_1.30", "pari": "CG", "course_id": prep["course_id"].iloc[0], "num": 5, "nom": "C5", "cote_vue": 8.0, "p_mkt": 0.12, "p_mod": 0.17, "ev": 0.30},
            ]
        )
        stats = turf_daemon.process_turf_cycle(
            _MockTurfClient(),
            store,
            db_turf,
            router_t,
            ctx=live.Contexte(pd.DataFrame(), 1.0, 0.873, 0.895, None, None),
            env={"TURF_MODE": "paper", "TURF_MAX_BETS_DAY": "2", "TURF_STAKE_EUR": "2"},
            now=now,
            today_override=today_d,
        )
    finally:
        live.releve_course = orig_releve
        live.signaux_course = orig_sig

    # Chaque fenêtre dispose de son propre plafond (= 2) : T-4 ne bloque pas T-1
    assert stats["daily_bets_by_window"]["T-4"] == 2
    assert stats["daily_bets_by_window"]["T-1"] == 2
    assert stats["daily_bets"] == 4
    assert stats["signals_recorded"] == 4
    assert stats["push_sent"] == 0
    assert len(pushes) == 0

    paper_df = store.read("paper", today_d)
    assert paper_df is not None and len(paper_df) == 4
    assert set(paper_df["strategie"]).isdisjoint(turf_daemon._BANNED_STRATS)
    assert set(paper_df["releve"]) == {"T-4", "T-1"}
    # couple_CG_1.30 (prio 0) est retenu en priorité avant sp_P_1.05
    assert "couple_CG_1.30" in set(paper_df["strategie"])


def test_results_parsers_livescore_flashscore_365scores_and_espn():
    from edge_ultime.sources import results as res_mod

    now = datetime(2026, 12, 14, 23, 0, tzinfo=UTC)
    pending = [
        {"sport": "football", "kickoff": "2026-12-14T18:30:00+00:00"},
        {"sport": "volley", "kickoff": "2026-12-14T19:30:00+00:00"},
        {"sport": "hockey", "kickoff": "2026-12-14T01:00:00+00:00"},
        {"sport": "tennis", "kickoff": "2026-12-14T14:00:00+00:00"},
    ]
    needed = res_mod._build_needed_map(4, pending, now)
    assert set(needed) == {"football", "volley", "hockey", "tennis"}
    assert "2026-12-14" in needed["football"]
    assert "2026-12-13" in needed["football"]
    assert "2026-12-15" not in needed["football"]  # futur ignoré
    assert "basket" not in needed

    class _Resp:
        def __init__(self, status_code: int, payload=None, text: str = ""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self):
            return self._payload

    ko_ts = int(datetime(2026, 12, 14, 19, 30, tzinfo=UTC).timestamp())
    ko_foot_ts = int(datetime(2026, 12, 14, 18, 30, tzinfo=UTC).timestamp())
    ko_ten_ts = int(datetime(2026, 12, 14, 14, 0, tzinfo=UTC).timestamp())

    class _FakeHttp:
        def __init__(self):
            self.calls: list[str] = []

        def get(self, url: str, params=None, headers=None):
            self.calls.append(url)
            if "site.api.espn.com" in url and "hockey/nhl" in url and (params or {}).get("dates") == "20261214":
                return _Resp(
                    200,
                    {
                        "leagues": [{"name": "NHL"}],
                        "events": [
                            {
                                "competitions": [
                                    {
                                        "date": "2026-12-14T01:00Z",
                                        "status": {"type": {"name": "STATUS_FINAL"}},
                                        "competitors": [
                                            {
                                                "homeAway": "home",
                                                "score": "4",
                                                "team": {"displayName": "Toronto Maple Leafs"},
                                                "linescores": [{"value": 1}, {"value": 1}, {"value": 1}, {"value": 1}],
                                            },
                                            {
                                                "homeAway": "away",
                                                "score": "3",
                                                "team": {"displayName": "Montreal Canadiens"},
                                                "linescores": [{"value": 1}, {"value": 1}, {"value": 1}, {"value": 0}],
                                            },
                                        ],
                                    }
                                ]
                            }
                        ],
                    },
                )
            if "prod-public-api.livescore.com" in url and "/soccer/20261214/" in url:
                return _Resp(
                    200,
                    {
                        "Stages": [
                            {
                                "Snm": "NB I",
                                "Events": [
                                    {
                                        "Eps": "FT",
                                        "Esd": "20261214183000",
                                        "T1": [{"Nm": "Ferencvaros", "NmEn": "Ferencvaros TC"}],
                                        "T2": [{"Nm": "Puskas Academy", "NmEn": "Puskas Akademia"}],
                                        "Tr1": "2",
                                        "Tr2": "1",
                                        "Trh1": "1",
                                        "Trh2": "0",
                                    },
                                    {
                                        "Eps": "AET",
                                        "Esd": "20261214150000",
                                        "T1": [{"Nm": "Club Alpha"}],
                                        "T2": [{"Nm": "Club Beta"}],
                                        "Tr1": "3",
                                        "Tr2": "2",
                                        "Tr1OR": "1",
                                        "Tr2OR": "1",
                                    },
                                ],
                            }
                        ]
                    },
                )
            if "prod-public-api.livescore.com" in url and "/hockey/20261214/" in url:
                return _Resp(
                    200,
                    {
                        "Stages": [
                            {
                                "Snm": "NHL",
                                "Events": [
                                    {
                                        "Eps": "OT",
                                        "Esd": "20261214010000",
                                        "T1": [{"Nm": "Toronto Maple Leafs"}],
                                        "T2": [{"Nm": "Montreal Canadiens"}],
                                        "Tr1": "4",
                                        "Tr2": "3",
                                        "Tr1Pe1": "1",
                                        "Tr2Pe1": "1",
                                        "Tr1Pe2": "1",
                                        "Tr2Pe2": "1",
                                        "Tr1Pe3": "1",
                                        "Tr2Pe3": "1",
                                        "Tr1OT": "1",
                                        "Tr2OT": "0",
                                    }
                                ],
                            }
                        ]
                    },
                )
            if "flashscore.fr/x/feed/f_12_0_" in url:
                txt = (
                    f"~ZA÷POLAND: Tauron Liga¬"
                    f"~AA÷v1¬AD÷{ko_ts}¬AB÷3¬AC÷3¬AE÷Stilon Gorzow¬AF÷GKS Katowice¬AG÷3¬AH÷1"
                    f"¬BA÷25¬BB÷20¬BC÷22¬BD÷25¬BE÷25¬BF÷18¬BG÷25¬BH÷19~"
                )
                return _Resp(200, text=txt)
            if "flashscore.fr/x/feed/f_1_0_" in url:
                txt = f"~ZA÷AZERBAIJAN: Premier League¬~AA÷f1¬AD÷{ko_foot_ts}¬AB÷3¬AC÷3¬AE÷Turan Tovuz¬AF÷Araz¬AG÷2¬AH÷1¬BC÷1¬BD÷0~"
                return _Resp(200, text=txt)
            if "flashscore.fr/x/feed/f_2_0_" in url:
                txt = f"~ZA÷ATP¬~AA÷t1¬AD÷{ko_ten_ts}¬AB÷3¬AC÷9¬AE÷Player A¬AF÷Player B¬AM÷Forfait~"
                return _Resp(200, text=txt)
            if "webws.365scores.com" in url and (params or {}).get("sports") == 8 and (params or {}).get("startDate") == "14/12/2026":
                return _Resp(
                    200,
                    {
                        "games": [
                            {
                                "id": 9001,
                                "statusText": "Ended",
                                "startTime": "2026-12-14T19:30:00Z",
                                "competitionDisplayName": "Tauron Liga",
                                "isHomeAwayInverted": True,
                                "homeCompetitor": {"name": "GKS Katowice", "score": 1},
                                "awayCompetitor": {"name": "Stilon Gorzow", "score": 3},
                            }
                        ]
                    },
                )
            return _Resp(200, {})

    fake_http = _FakeHttp()
    scores = res_mod.fetch_recent_results(days_back=4, pending_bets=pending, now=now, http_client=fake_http)

    # LiveScore : Ferenvcaros + AET 90 min + NHL OT
    ls_foot = [s for s in scores if s.source == "livescore" and s.sport == "football"]
    assert len(ls_foot) == 2
    fer = next(s for s in ls_foot if s.home == "Ferencvaros")
    assert (fer.reg_home_score, fer.reg_away_score) == (2.0, 1.0)
    assert fer.periods == [(1, 0), (1, 1)]
    assert ("Ferencvaros TC", "Puskas Akademia") in fer.alt_names
    aet = next(s for s in ls_foot if s.home == "Club Alpha")
    assert (aet.home_score, aet.away_score, aet.reg_home_score, aet.reg_away_score) == (1.0, 1.0, 1.0, 1.0)

    ls_nhl = next(s for s in scores if s.source == "livescore" and s.sport == "hockey")
    assert (ls_nhl.home_score, ls_nhl.away_score) == (4.0, 3.0)
    assert (ls_nhl.reg_home_score, ls_nhl.reg_away_score) == (3.0, 3.0)
    assert ls_nhl.periods == [(1, 1), (1, 1), (1, 1), (1, 0)]

    # ESPN Hockey avec linescores 60 min
    espn_nhl = next(s for s in scores if s.source == "espn" and s.sport == "hockey")
    assert (espn_nhl.home_score, espn_nhl.away_score) == (4.0, 3.0)
    assert (espn_nhl.reg_home_score, espn_nhl.reg_away_score) == (3.0, 3.0)

    # Flashscore : Volley (sets + points + ligue), Foot (1re MT déduite via BC/BD), Tennis forfait
    fs_vol = next(s for s in scores if s.source == "flashscore" and s.sport == "volley")
    assert fs_vol.league == "POLAND: Tauron Liga"
    assert (fs_vol.home_score, fs_vol.away_score) == (3.0, 1.0)
    assert fs_vol.periods == [(25, 20), (22, 25), (25, 18), (25, 19)]
    fs_foot = next(s for s in scores if s.source == "flashscore" and s.sport == "football")
    assert fs_foot.periods == [(1, 1), (1, 0)]
    fs_ten = next(s for s in scores if s.source == "flashscore" and s.sport == "tennis")
    assert fs_ten.cancelled is True

    # 365Scores avec isHomeAwayInverted=True remet Stilon Gorzow à domicile (3-1)
    s365 = next(s for s in scores if s.source == "365scores" and s.sport == "volley")
    assert (s365.home, s365.away, s365.home_score, s365.away_score) == ("Stilon Gorzow", "GKS Katowice", 3.0, 1.0)


def test_settlement_markets_consensus_temps_reg_guard_and_cli_settle(monkeypatch, tmp_path: Path, capsys):
    from edge_ultime.engine import ledger as ledger_mod
    from edge_ultime.sources.results import MatchScore, settle_bet_against_results

    ko = datetime(2026, 12, 14, 18, 30, tzinfo=UTC)
    foot_res = MatchScore(
        sport="football",
        home="Ferencváros",
        away="Puskás Academy",
        kickoff=ko,
        home_score=2.0,
        away_score=1.0,
        reg_home_score=2.0,
        reg_away_score=1.0,
        source="livescore",
        periods=[(1, 0), (1, 1)],
        period_labels=["1", "2"],
    )

    def _fbet(**kw):
        b = {
            "sport": "football",
            "home": "Ferencváros",
            "away": "Puskás Academy",
            "league": "NB 1",
            "kickoff": ko.isoformat(),
            "market": "RESULTAT_1N2",
            "period": "MATCH",
            "outcome": "DOM",
            "line": None,
        }
        b.update(kw)
        return b

    assert settle_bet_against_results(_fbet(market="RESULTAT_1N2", outcome="DOM"), [foot_res]) == ("won", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="DRAW_NO_BET", outcome="EXT"), [foot_res]) == ("lost", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="DOUBLE_CHANCE", outcome="DOM_NUL"), [foot_res]) == ("won", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="DOUBLE_CHANCE", outcome="X2"), [foot_res]) == ("lost", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="BOTH_TEAMS_TO_SCORE", outcome="YES"), [foot_res]) == ("won", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="BOTH_TEAMS_TO_SCORE", outcome="NO"), [foot_res]) == ("lost", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="TOTAL", outcome="MOINS", line=3.5), [foot_res]) == ("won", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="TOTAL", outcome="PLUS", line=3.0), [foot_res]) == ("void", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="TOTAL_DOM", outcome="PLUS", line=1.5), [foot_res]) == ("won", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="TOTAL_EXT", outcome="MOINS", line=1.5), [foot_res]) == ("won", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="HANDICAP", outcome="DOM", line=-0.5), [foot_res]) == ("won", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="HANDICAP", outcome="DOM", line=-1.0), [foot_res]) == ("void", "2-1", "livescore")
    assert settle_bet_against_results(_fbet(market="RESULTAT_1N2", period="MT1", outcome="DOM"), [foot_res]) == ("won", "1-0", "livescore")

    # Inversion domicile/extérieur + handicap positif côté DOM parié
    inv_res = MatchScore(
        sport="football",
        home="Puskás Academy",
        away="Ferencváros",
        kickoff=ko,
        home_score=1.0,
        away_score=2.0,
        reg_home_score=1.0,
        reg_away_score=2.0,
        source="livescore",
    )
    assert settle_bet_against_results(_fbet(market="HANDICAP", outcome="DOM", line=-0.5), [inv_res]) == ("won", "2-1", "livescore")

    # Garde-fou strict TEMPS_REG au hockey : refus sans reg_home_score/reg_away_score
    hockey_no_reg = MatchScore(
        sport="hockey",
        home="Boston Bruins",
        away="Toronto Maple Leafs",
        kickoff=ko,
        home_score=4.0,
        away_score=3.0,
        reg_home_score=None,
        reg_away_score=None,
        source="espn",
    )
    hk_bet = _fbet(sport="hockey", home="Boston Bruins", away="Toronto Maple Leafs", market="RESULTAT_1N2", period="TEMPS_REG", outcome="NUL")
    assert settle_bet_against_results(hk_bet, [hockey_no_reg]) is None
    hk_with_reg = MatchScore(
        sport="hockey",
        home="Boston Bruins",
        away="Toronto Maple Leafs",
        kickoff=ko,
        home_score=4.0,
        away_score=3.0,
        reg_home_score=3.0,
        reg_away_score=3.0,
        source="nhl_official",
    )
    assert settle_bet_against_results(hk_bet, [hk_with_reg]) == ("won", "3-3", "nhl_official")

    # Consensus 2 sources web + délai source unique Flashscore + rejet en cas de désaccord
    vol_bet = _fbet(sport="volley", home="Stilon Gorzow", away="GKS Katowice", league="Tauron Liga", market="POINTS_TOTAL", outcome="PLUS", line=175.5)
    vol_fs = MatchScore(
        sport="volley",
        home="Stilon Gorzow",
        away="GKS Katowice",
        kickoff=ko,
        home_score=3.0,
        away_score=1.0,
        source="flashscore",
        periods=[(25, 20), (22, 25), (25, 18), (25, 19)],
    )
    vol_365_ok = MatchScore(
        sport="volley",
        home="Stilon Gorzow",
        away="GKS Katowice",
        kickoff=ko,
        home_score=3.0,
        away_score=1.0,
        source="365scores",
    )
    vol_fs_vainq = {**vol_bet, "market": "VAINQUEUR", "outcome": "DOM", "line": None}
    # Single web source (Flashscore) : bloqué à +2h, autorisé à +3h10
    assert settle_bet_against_results(vol_fs_vainq, [vol_fs], now=ko + timedelta(hours=2)) is None
    assert settle_bet_against_results(vol_fs_vainq, [vol_fs], now=ko + timedelta(hours=3, minutes=10)) == ("won", "3-1", "flashscore")
    # Foot single web source : bloqué à +4h, autorisé à +6h10
    foot_fs = MatchScore(sport="football", home="Turan Tovuz", away="Araz", kickoff=ko, home_score=2.0, away_score=0.0, reg_home_score=2.0, reg_away_score=0.0, source="flashscore")
    foot_fs_bet = _fbet(home="Turan Tovuz", away="Araz", outcome="DOM")
    assert settle_bet_against_results(foot_fs_bet, [foot_fs], now=ko + timedelta(hours=4)) is None
    assert settle_bet_against_results(foot_fs_bet, [foot_fs], now=ko + timedelta(hours=6, minutes=10)) == ("won", "2-0", "flashscore")
    # 2 sources d'accord règlent immédiatement + POINTS_TOTAL volley réglé sur les 4 sets (179 > 175.5)
    assert settle_bet_against_results(vol_fs_vainq, [vol_fs, vol_365_ok], now=ko + timedelta(hours=2)) == ("won", "3-1", "365scores+flashscore")
    assert settle_bet_against_results(vol_bet, [vol_fs]) == ("won", "97-82", "flashscore")
    # Désaccord entre 2 sources -> refus de régler
    vol_365_diff = MatchScore(sport="volley", home="Stilon Gorzow", away="GKS Katowice", kickoff=ko, home_score=2.0, away_score=3.0, source="365scores")
    assert settle_bet_against_results(vol_fs_vainq, [vol_fs, vol_365_diff], now=ko + timedelta(hours=4)) is None

    # End-to-end LedgerService + CLI `edge-ultime settle --no-publish`
    ddir = tmp_path / "edge_data"
    db = Database(ddir / "edge_ultime.db")
    ledger = LedgerService(db)
    past_ko = datetime.now(UTC) - timedelta(hours=7)
    opp_past = _make_opp(
        id="opp_settle_1",
        sport="volley",
        league="Tauron Liga",
        home="Stilon Gorzow",
        away="GKS Katowice",
        kickoff=past_ko,
        market="VAINQUEUR",
        period="MATCH",
        outcome="DOM",
        book_odds=1.85,
        kelly_stake_pct=0.02,
        detected_at=past_ko - timedelta(hours=1),
    )
    ledger.record_cycle_opportunities([opp_past], now=past_ko - timedelta(hours=1))

    monkeypatch.setattr(
        ledger_mod,
        "fetch_recent_results",
        lambda days_back=4, pending_bets=None, now=None: [
            MatchScore(
                sport="volley",
                home="Stilon Gorzow",
                away="GKS Katowice",
                kickoff=past_ko,
                home_score=3.0,
                away_score=1.0,
                source="flashscore",
            )
        ],
    )
    assert cli_main(["--data-dir", str(ddir), "settle", "--days-back", "4", "--no-publish"]) == 0
    out_settle = json.loads(capsys.readouterr().out)
    assert out_settle["settled"] == 1
    assert out_settle["kpis"]["won"] == 1
    assert out_settle["kpis"]["pending"] == 0
    assert out_settle["published"]["detail"]["skipped"] is True

    # Vérifie que la ligne en DB contient le score et la source
    summary = ledger.get_paper_ledger_summary()
    assert summary["bets"][0]["score_text"] == "3-1"
    assert summary["bets"][0]["result_source"] == "flashscore"




