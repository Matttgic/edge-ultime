"""Routeur Pushover à 4 niveaux pour Edge Ultime (heures calmes 23h30–07h30, récap 07h45, TTL 90s Turf, 1-tap ANJ)."""
from __future__ import annotations

import html
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from edge_ultime.alertes.verif_unibet import verify_opportunity_live
from edge_ultime.config import (
    PARIS_TZ_NAME,
    PUSHOVER_TTL_MAX_S,
    PUSHOVER_TURF_TTL_S,
    QUIET_END,
    QUIET_START,
    RECAP_TIME,
    get_pushover_creds,
    get_turf_mode,
)
from edge_ultime.db import Database
from edge_ultime.models import EP2Opp, MiddleOpp, Opportunity, Surebet

PUSHOVER_API = "https://api.pushover.net/1/messages.json"
SITE_URL = "https://matttgic.github.io/edge-ultime/"
PARIS_TZ = ZoneInfo(PARIS_TZ_NAME)
JOURNAL_ACTIONS = (("joue", "Joué"), ("refuse", "Refusé"), ("plafonne", "Plafonné"), ("disparu", "Disparu"))


def is_quiet_hours(now: datetime | None = None) -> bool:
    """True entre 23h30 et 07h30 heure de Paris."""
    dt_paris = (now or datetime.now(UTC)).astimezone(PARIS_TZ)
    hm = (dt_paris.hour, dt_paris.minute)
    return hm >= QUIET_START or hm < QUIET_END


def _ttl_to_kickoff(kickoff: datetime, now: datetime) -> int:
    diff = int((kickoff - now).total_seconds())
    return max(60, min(PUSHOVER_TTL_MAX_S, diff))


def _journal_footer(bet_id: str, bookmaker: str, odds: float | None = None) -> str:
    q_odds = f"&cote={odds:.2f}" if odds is not None else ""
    links = " · ".join(
        f'<a href="{SITE_URL}?journal={html.escape(bet_id)}&book={html.escape(bookmaker)}&r={act}{q_odds}#chap-04">{lbl}</a>'
        for act, lbl in JOURNAL_ACTIONS
    )
    return links


class PushoverRouter:
    """Gère le routage à 4 niveaux (`priority=1`, `0`, `0/90s`, `-1`), dédup 72h et heures calmes."""

    def __init__(
        self,
        db: Database,
        http_post: Callable[[str, dict[str, Any]], int] | None = None,
        unibet_verifier: Callable[[Opportunity], tuple[str, float | None]] | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.db = db
        self._http_post = http_post
        self._unibet_verifier = unibet_verifier or verify_opportunity_live
        self._env = env

    def _creds(self) -> tuple[str, str]:
        return get_pushover_creds(self._env)

    def _send_raw(self, payload: dict[str, Any]) -> bool:
        token, user = self._creds()
        if not token or not user:
            return False
        body = {"token": token, "user": user, **payload}
        if self._http_post is not None:
            try:
                status = self._http_post(PUSHOVER_API, body)
                return 200 <= int(status) < 300
            except Exception:
                return False
        try:
            with httpx.Client(timeout=8.0) as client:
                r = client.post(PUSHOVER_API, data=body)
                return 200 <= r.status_code < 300
        except Exception:
            return False

    def send_test(self) -> tuple[bool, str]:
        token, user = self._creds()
        if not token or not user:
            return False, "Clés Pushover absentes (PUSHOVER_APP_TOKEN / PUSHOVER_USER_KEY)."
        ok = self._send_raw(
            {
                "title": "Edge Ultime · Test Contabo OK",
                "message": "Votre bot unifié Edge Ultime est bien relié à Pushover.",
                "priority": 0,
                "sound": "pushover",
                "url": SITE_URL,
                "url_title": "Ouvrir Edge Ultime",
            }
        )
        return (True, "Message test Pushover envoyé avec succès.") if ok else (False, "Échec de l'appel API Pushover.")

    def _is_level1_opportunity(self, opp: Opportunity) -> bool:
        non_poly = [s for s in opp.sharp_sources if s != "polymarket"]
        is_fresh = opp.freshness_tier == "LIVE_EXCHANGE" or (
            opp.sharp_age_s is not None and opp.sharp_age_s <= 60
        )
        return bool(is_fresh and (opp.raw_edge >= 0.10 or len(non_poly) >= 2))

    def dispatch_cycle(
        self,
        opportunities: list[Opportunity],
        middles: list[MiddleOpp] | None = None,
        surebets: list[Surebet] | None = None,
        ep2_opps: list[EP2Opp] | None = None,
        now: datetime | None = None,
        max_per_cycle: int = 6,
    ) -> dict[str, int]:
        """Route toutes les détections selon la matrice à 4 niveaux."""
        ref_now = now or datetime.now(UTC)
        quiet = is_quiet_hours(ref_now)
        sent = 0
        queued = 0
        skipped_live = 0

        # --- NIVEAU 1 : Freerolls Euria, Surebets garantis >= 0.5 %, Values prioritaires <= 60s ---
        for m in middles or []:
            if not m.is_freeroll:
                continue
            dkey = f"push|mid_freeroll|{m.id}"
            if self.db.is_alert_deduped(dkey, ref_now):
                continue
            title = f"FREEROLL MILIEU +{m.middle_win_pct:.1f}% | {m.home} – {m.away}"
            txt = (
                f"Jambe 1 : Over {m.over_line} @ {m.over_odds:.2f} ({m.over_bookmaker_label} · {m.stake_over_eur:.0f} €)\n"
                f"Jambe 2 : Under {m.under_line} @ {m.under_odds:.2f} ({m.under_bookmaker_label} · {m.stake_under_eur:.0f} €)\n"
                f"Hors milieu : +{m.worst_loss_eur:.2f} € garanti · Si tombe : +{m.middle_win_pct:.1f}%"
            )
            payload = {
                "title": title[:250],
                "message": html.escape(txt, quote=False),
                "html": 1,
                "priority": 1,
                "sound": "cashregister",
                "ttl": _ttl_to_kickoff(m.kickoff, ref_now),
                "url": m.over_url,
                "url_title": f"Ouvrir {m.over_bookmaker_label}",
            }
            if sent < max_per_cycle and self._send_raw(payload):
                self.db.mark_alert_sent(dkey, ref_now)
                sent += 1

        for sb in surebets or []:
            if sb.roi_pct < 0.50:
                continue
            dkey = f"push|surebet|{sb.id}"
            if self.db.is_alert_deduped(dkey, ref_now):
                continue
            legs_txt = "\n".join(
                f"• {lg.outcome} : {lg.bookmaker_label} @ {lg.odds:.2f} ({lg.stake_pct:.1f}%)" for lg in sb.legs
            )
            title = f"SUREBET +{sb.roi_pct:.2f}% | {sb.home} – {sb.away}"
            payload = {
                "title": title[:250],
                "message": html.escape(f"{sb.market} ({sb.period})\n{legs_txt}", quote=False),
                "html": 1,
                "priority": 1,
                "sound": "cashregister",
                "ttl": _ttl_to_kickoff(sb.kickoff, ref_now),
                "url": sb.legs[0].url if sb.legs else SITE_URL,
                "url_title": f"Ouvrir {sb.legs[0].bookmaker_label}" if sb.legs else "Ouvrir Edge Ultime",
            }
            if sent < max_per_cycle and self._send_raw(payload):
                self.db.mark_alert_sent(dkey, ref_now)
                sent += 1

        # Values JOUER (Niveau 1 prioritaire vs Niveau 2 standard)
        jouer_opps = sorted(
            [o for o in opportunities if o.verdict == "JOUER"],
            key=lambda o: (not self._is_level1_opportunity(o), -o.raw_edge),
        )
        for opp in jouer_opps:
            if sent >= max_per_cycle:
                break
            dkey = f"push|val|{opp.id}"
            if self.db.is_alert_deduped(dkey, ref_now):
                continue

            is_lvl1 = self._is_level1_opportunity(opp)
            if not is_lvl1 and quiet:
                self.db.queue_recap_item(
                    dedup_key=dkey,
                    category="Value Sports",
                    title=f"{opp.bookmaker_label} +{opp.raw_edge*100:.1f}% · {opp.home} – {opp.away}",
                    summary_line=(
                        f"{opp.bookmaker_label} @ {opp.book_odds:.2f} (min {opp.min_odds:.2f}) · "
                        f"{opp.market} {opp.outcome} · mise {opp.kelly_stake_eur:.0f} €"
                    ),
                    kickoff=opp.kickoff,
                    url=opp.url,
                    now=ref_now,
                )
                queued += 1
                continue

            # Vérification live Unibet juste avant Pushover pour éviter pages 410 / chutes
            if opp.bookmaker == "unibet_psel":
                v_status, _live_odds = self._unibet_verifier(opp)
                if v_status in ("match_retire", "cote_retiree", "cote_baissee"):
                    skipped_live += 1
                    continue

            edge_pct = opp.raw_edge * 100.0
            sel_str = f"{opp.market} · {opp.outcome}" + (f" ({opp.line})" if opp.line is not None else "")
            body_txt = (
                f"{opp.bookmaker_label} @ {opp.book_odds:.2f} (min {opp.min_odds:.2f})\n"
                f"Sélection : {sel_str} [{opp.period}]\n"
                f"Réf juste : {opp.fair_odds:.2f} ({', '.join(opp.sharp_sources)} · {opp.sharp_age_s if opp.sharp_age_s is not None else '?'}s)\n"
                f"Mise Kelly : {opp.kelly_stake_eur:.0f} € ({opp.kelly_stake_pct*100:.1f}%)"
            )
            msg_html = html.escape(body_txt, quote=False) + "\n" + _journal_footer(opp.id, opp.bookmaker, opp.book_odds)
            payload = {
                "title": f"{'PRIORITÉ' if is_lvl1 else 'JOUER'} +{edge_pct:.1f}% | {opp.home} – {opp.away}"[:250],
                "message": msg_html,
                "html": 1,
                "priority": 1 if is_lvl1 else 0,
                "sound": "cashregister" if is_lvl1 else "pushover",
                "ttl": _ttl_to_kickoff(opp.kickoff, ref_now),
                "url": opp.url,
                "url_title": f"Ouvrir {opp.bookmaker_label}"[:100],
            }
            if self._send_raw(payload):
                self.db.mark_alert_sent(dkey, ref_now)
                sent += 1

        # --- NIVEAU 2 : Milieux Euria Phase A non freeroll & Football EP+2 ---
        for m in middles or []:
            if m.is_freeroll or m.ev_pct < 1.5 or sent >= max_per_cycle:
                continue
            dkey = f"push|mid|{m.id}"
            if self.db.is_alert_deduped(dkey, ref_now):
                continue
            if quiet:
                self.db.queue_recap_item(
                    dedup_key=dkey,
                    category="Milieu Euria",
                    title=f"Milieu +{m.ev_pct:.1f}% · {m.home} – {m.away}",
                    summary_line=f"O{m.over_line}@{m.over_odds:.2f} ({m.over_bookmaker_label}) / U{m.under_line}@{m.under_odds:.2f} ({m.under_bookmaker_label})",
                    kickoff=m.kickoff,
                    url=m.over_url,
                    now=ref_now,
                )
                queued += 1
                continue
            txt = (
                f"{m.estimated_model} · Prob {m.middle_prob*100:.1f}% · EV +{m.ev_pct:.1f}%\n"
                f"Over {m.over_line} @ {m.over_odds:.2f} ({m.over_bookmaker_label} · {m.stake_over_eur:.0f} €)\n"
                f"Under {m.under_line} @ {m.under_odds:.2f} ({m.under_bookmaker_label} · {m.stake_under_eur:.0f} €)\n"
                f"Risque hors milieu : {m.worst_loss_eur:.2f} € ({m.worst_loss_pct:.2f}%)"
            )
            payload = {
                "title": f"MILIEU +{m.ev_pct:.1f}% | {m.home} – {m.away}"[:250],
                "message": html.escape(txt, quote=False),
                "html": 1,
                "priority": 0,
                "sound": "pushover",
                "ttl": _ttl_to_kickoff(m.kickoff, ref_now),
                "url": m.over_url,
                "url_title": f"Ouvrir {m.over_bookmaker_label}"[:100],
            }
            if self._send_raw(payload):
                self.db.mark_alert_sent(dkey, ref_now)
                sent += 1

        for ep in ep2_opps or []:
            if ep.ev < 0.025 or sent >= max_per_cycle:
                continue
            dkey = f"push|ep2|{ep.id}"
            if self.db.is_alert_deduped(dkey, ref_now):
                continue
            if quiet:
                self.db.queue_recap_item(
                    dedup_key=dkey,
                    category="Football EP+2",
                    title=f"EP+2 +{ep.ev*100:.1f}% · {ep.team_name}",
                    summary_line=f"{ep.bookmaker_label} @ {ep.book_odds:.2f} · P(EP+2)={ep.p_ep2*100:.1f}% · {ep.kelly_stake_eur:.0f} €",
                    kickoff=ep.kickoff,
                    url=ep.url,
                    now=ref_now,
                )
                queued += 1
                continue
            txt = (
                f"{ep.bookmaker_label} @ {ep.book_odds:.2f} (EV +{ep.ev*100:.1f}%)\n"
                f"Équipe : {ep.team_name} ({ep.home} – {ep.away})\n"
                f"P(win)={ep.p_win*100:.1f}% → P(EP+2)={ep.p_ep2*100:.1f}% (+{ep.bonus_ep*100:.2f} pts gratuits)\n"
                f"Mise conseillée : {ep.kelly_stake_eur:.0f} €"
            )
            payload = {
                "title": f"EP+2 +{ep.ev*100:.1f}% | {ep.team_name}"[:250],
                "message": html.escape(txt, quote=False),
                "html": 1,
                "priority": 0,
                "sound": "pushover",
                "ttl": _ttl_to_kickoff(ep.kickoff, ref_now),
                "url": ep.url,
                "url_title": f"Ouvrir {ep.bookmaker_label}"[:100],
            }
            if self._send_raw(payload):
                self.db.mark_alert_sent(dkey, ref_now)
                sent += 1

        return {"sent": sent, "queued": queued, "skipped_live": skipped_live}

    def send_turf_signal(
        self,
        signal: dict[str, Any],
        course: dict[str, Any],
        now: datetime | None = None,
    ) -> bool:
        """Niveau 3 (priority=0, sound='bike', ttl=90s).Strictement désactivé si TURF_MODE != 'live'."""
        if get_turf_mode(self._env) != "live":
            return False
        ref_now = now or datetime.now(UTC)
        if is_quiet_hours(ref_now):
            return False
        cid = str(course.get("course_id") or signal.get("course_id") or "")
        strat = str(signal.get("strategie") or "")
        sel = str(signal.get("nom") or "")
        dkey = f"push|turf|{cid}|{strat}|{sel}"
        if self.db.is_alert_deduped(dkey, ref_now, ttl_hours=24):
            return False

        r_num = course.get("reunion", "?")
        c_num = course.get("course", "?")
        hippo = course.get("hippodrome") or ""
        dep = str(course.get("depart") or "")[11:16]
        pari = str(signal.get("pari") or "")
        cote = float(signal.get("cote_vue") or 0.0)
        ev = float(signal.get("ev") or 0.0)
        mise = float(signal.get("mise_eur") or 2.0)
        fen = str(signal.get("releve") or signal.get("fenetre") or "T-2")

        url = f"https://www.pmu.fr/turf/{course.get('date_pmu', '')}/R{r_num}/C{c_num}"
        txt = (
            f"R{r_num}C{c_num} {hippo} (départ {dep})\n"
            f"Pari {pari} : {sel} @ {cote:.2f} · EV +{ev*100:.1f}%\n"
            f"Stratégie : {strat} · Mise plate : {mise:.0f} € (TTL 90s)"
        )
        ok = self._send_raw(
            {
                "title": f"TURF {fen} · R{r_num}C{c_num} {pari} {sel}"[:250],
                "message": html.escape(txt, quote=False),
                "html": 1,
                "priority": 0,
                "sound": "bike",
                "ttl": PUSHOVER_TURF_TTL_S,
                "url": url,
                "url_title": "Ouvrir PMU Turf",
            }
        )
        if ok:
            self.db.mark_alert_sent(dkey, ref_now)
        return ok

    def send_morning_recap(self, now: datetime | None = None, force: bool = False) -> bool:
        """Niveau 4 (priority=-1, sans son) : envoie le récap matinal à >= 07h45 Europe/Paris (1 fois/jour)."""
        ref_now = now or datetime.now(UTC)
        dt_paris = ref_now.astimezone(PARIS_TZ)
        today_str = dt_paris.date().isoformat()
        if not force:
            if (dt_paris.hour, dt_paris.minute) < RECAP_TIME:
                return False
            if self.db.get_meta("last_morning_recap_date") == today_str:
                return False

        items = self.db.pop_pending_recap(now=ref_now)
        self.db.set_meta("last_morning_recap_date", today_str, now=ref_now)
        if not items:
            return False

        lines = [f"Opportunités nocturnes encore avant coup d'envoi ({len(items)}) :"]
        for it in items[:12]:
            lines.append(f"• [{it['category']}] {it['title']} — {it['summary_line']}")
        if len(items) > 12:
            lines.append(f"… +{len(items) - 12} autres sur le dashboard")

        return self._send_raw(
            {
                "title": f"Récap Matinal {dt_paris.strftime('%d/%m')} · {len(items)} opportunités",
                "message": html.escape("\n".join(lines)[:950], quote=False),
                "html": 1,
                "priority": -1,
                "sound": "none",
                "url": SITE_URL,
                "url_title": "Voir Edge Ultime",
            }
        )

    def send_limitation_alert(self, bookmaker: str, stats: dict[str, Any], now: datetime | None = None) -> bool:
        if not stats.get("limited"):
            return False
        ref_now = now or datetime.now(UTC)
        day_str = ref_now.astimezone(PARIS_TZ).date().isoformat()
        dkey = f"push|lim|{bookmaker}|{day_str}"
        if self.db.is_alert_deduped(dkey, ref_now, ttl_hours=24):
            return False
        txt = (
            f"{bookmaker} a plafonné {stats['plafonnes']}/{stats['total']} paris récents "
            f"({stats['ratio']*100:.0f}% >= 30%).\n"
            f"Action recommandée : relever le seuil edge sur {bookmaker} et délester vers Winamax/PMU/Turf."
        )
        ok = self._send_raw(
            {
                "title": f"Alerte Limitation ANJ · {bookmaker}",
                "message": html.escape(txt, quote=False),
                "html": 1,
                "priority": -1,
                "sound": "none",
            }
        )
        if ok:
            self.db.mark_alert_sent(dkey, ref_now)
        return ok

    def send_health_alert(self, source_name: str, error_msg: str, now: datetime | None = None) -> bool:
        ref_now = now or datetime.now(UTC)
        dkey = f"push|health|{source_name}|{ref_now.strftime('%Y-%m-%d-%H')}"
        if self.db.is_alert_deduped(dkey, ref_now, ttl_hours=4):
            return False
        ok = self._send_raw(
            {
                "title": f"Santé Contabo · Source {source_name} en échec",
                "message": f"Panne répétée détectée sur {source_name} : {error_msg[:300]}",
                "priority": -1,
                "sound": "none",
            }
        )
        if ok:
            self.db.mark_alert_sent(dkey, ref_now)
        return ok
