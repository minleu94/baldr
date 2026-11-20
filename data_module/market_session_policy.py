"""Shared clock policy for the project's completed daily market session."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


TAIPEI = ZoneInfo("Asia/Taipei")
PACIFIC = ZoneInfo("America/Los_Angeles")
_PUBLICATION_CUTOFF = time(20, 20)


@dataclass(frozen=True, slots=True)
class ProjectMarketSessionBoundary:
    """The project cutoff and latest calendar date eligible at one clock."""

    taipei_date: date
    publication_cutoff: datetime
    calendar_end_date: date


def project_market_publication_cutoff(taipei_date: date) -> datetime:
    """Return Taipei 20:20 in Pacific time, respecting Pacific DST.

    This is an eligibility boundary, not proof that any source was captured;
    callers must still verify actual source availability and its timestamps.
    """

    if type(taipei_date) is not date:
        raise TypeError("taipei_date must be a date")
    return datetime.combine(taipei_date, _PUBLICATION_CUTOFF, TAIPEI).astimezone(PACIFIC)


def resolve_project_market_session_boundary(
    observed_at: datetime,
) -> ProjectMarketSessionBoundary:
    """Resolve the daily cutoff's calendar endpoint at an aware clock.

    This helper does not guess exchange holidays. Callers must still resolve
    the most recent official trading date on or before ``calendar_end_date``
    through their verified offline calendar source.
    """

    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("market-session clock must be timezone-aware")
    local_now = observed_at.astimezone(TAIPEI)
    cutoff = project_market_publication_cutoff(local_now.date())
    pacific_now = observed_at.astimezone(PACIFIC)
    end_date = (
        local_now.date()
        if pacific_now >= cutoff
        else local_now.date() - timedelta(days=1)
    )
    return ProjectMarketSessionBoundary(
        taipei_date=local_now.date(),
        publication_cutoff=cutoff,
        calendar_end_date=end_date,
    )
