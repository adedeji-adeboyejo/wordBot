"""Getting a list of summaries ready for the stats, and cutting it to a time period."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Literal

from wordbot.core.identity import link_names
from wordbot.core.models import DailySummary

FAIL_SCORE = 7  # a fail (X/6) counts as 7 guesses in averages, one worse than 6/6

Period = Literal["week", "month", "all"]
PERIOD_DAYS = {"week": 7, "month": 30}  # rolling: the last 7 or 30 game days up to as_of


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


def window(
    summaries: list[DailySummary], period: Period = "all", as_of: date | None = None
) -> list[DailySummary]:
    """The summaries in a period ending on as_of (default: the latest day there is)."""
    as_of = as_of or latest_day(summaries)
    if as_of is None:
        return []
    start = as_of - timedelta(days=PERIOD_DAYS[period] - 1) if period != "all" else date.min
    return [s for s in summaries if start <= s.game_date <= as_of]


def score(guesses: int | None) -> int:
    """The number a result adds to an average: its guesses, or 7 for a fail."""
    return FAIL_SCORE if guesses is None else guesses
