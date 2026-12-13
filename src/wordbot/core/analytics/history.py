"""Getting a list of summaries ready for the stats, and cutting it to a time period."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from math import ceil
from typing import Literal

from wordbot.core.identity import link_names
from wordbot.core.models import DailySummary

FAIL_SCORE = 7  # a fail (X/6) counts as 7 guesses in averages, one worse than 6/6

# Calendar periods: "week" is Monday to Sunday, "month" starts on the 1st, "all" is everything.
# Each runs up to as_of, so early in a week or month it covers only the days so far.
Period = Literal["week", "month", "all"]

# Fewest games needed to be ranked: half the days so far in the period, rounded up,
# but never more than these caps (a full week needs 4, a full month 12, all time 20).
MIN_GAMES_CAP = {"week": 4, "month": 12, "all": 20}


def prepare(summaries: Iterable[DailySummary]) -> list[DailySummary]:
    """Sort oldest first, keep one summary per game day, and link plain-name players.

    If two summaries cover the same day (say a re-post), the one posted last wins.
    Every stats function expects a list like this; prepare() once, then reuse it.
    """
    by_day: dict[date, DailySummary] = {}
    for summary in sorted(summaries, key=lambda s: s.posted_at):
        by_day[summary.game_date] = summary
    return link_names(by_day[d] for d in sorted(by_day))


def latest_day(summaries: list[DailySummary]) -> date | None:
    return max((s.game_date for s in summaries), default=None)


def period_bounds(
    summaries: list[DailySummary], period: Period = "all", as_of: date | None = None
) -> tuple[date, date] | None:
    """(first day, last day) a period covers, ending on as_of (default: the latest day).

    None when there's no data at all.
    """
    as_of = as_of or latest_day(summaries)
    if as_of is None:
        return None
    if period == "week":
        start = as_of - timedelta(days=as_of.weekday())  # back to Monday
    elif period == "month":
        start = as_of.replace(day=1)
    else:
        start = min((s.game_date for s in summaries if s.game_date <= as_of), default=as_of)
    return start, as_of


def window(
    summaries: list[DailySummary], period: Period = "all", as_of: date | None = None
) -> list[DailySummary]:
    """The summaries inside a period (see period_bounds)."""
    bounds = period_bounds(summaries, period, as_of)
    if bounds is None:
        return []
    start, end = bounds
    return [s for s in summaries if start <= s.game_date <= end]


def minimum_games(period: Period, start: date, end: date) -> int:
    """Games needed to be ranked in a period running from start to end (see MIN_GAMES_CAP)."""
    days_so_far = (end - start).days + 1
    return min(MIN_GAMES_CAP[period], max(1, ceil(days_so_far / 2)))


def score(guesses: int | None) -> int:
    """The number a result adds to an average: its guesses, or 7 for a fail."""
    return FAIL_SCORE if guesses is None else guesses
