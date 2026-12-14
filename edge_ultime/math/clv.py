"""Calcul scientifique de la CLV, détection de clôture figée et horodatage UTC."""
from __future__ import annotations

from datetime import UTC, datetime

from edge_ultime.config import CLOSING_FROZEN_WINDOW_S


def compute_clv(odds: float, closing_fair_prob: float | None) -> float | None:
    """CLV = odds * closing_fair_prob - 1.0."""
    if closing_fair_prob is None or odds <= 1.0 or not (0.0 < closing_fair_prob < 1.0):
        return None
    return round(odds * closing_fair_prob - 1.0, 5)


def is_closing_frozen(
    detected_at: datetime,
    closing_ts: datetime,
    detect_fair_prob: float,
    closing_fair_prob: float,
    closing_source: str,
) -> bool:
    """Une clôture Pinnacle < 20 min après détection avec écart < 0,1 % provient du même instantané figé."""
    if closing_source != "pinnacle":
        return False
    dt_s = (closing_ts - detected_at).total_seconds()
    if dt_s < 0 or dt_s >= CLOSING_FROZEN_WINDOW_S:
        return False
    if detect_fair_prob <= 0.0:
        return False
    rel_diff = abs(closing_fair_prob - detect_fair_prob) / detect_fair_prob
    return rel_diff < 0.001


def parse_utc(ts: str | datetime | None) -> datetime | None:
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return None
