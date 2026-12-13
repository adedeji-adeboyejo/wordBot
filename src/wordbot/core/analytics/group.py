"""Group stats: leaderboards, the group streak, and participation.

Leaderboards and participation cover a calendar period (see history.period_bounds)
and carry its first and last day, so every reply can say which dates it covers.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from wordbot.core.analytics.history import (
    Period,
    latest_day,
    minimum_games,
    period_bounds,
    window,
)
from wordbot.core.analytics.players import display_name, player_stats
from wordbot.core.identity import latest_names
from wordbot.core.models import DailySummary


@dataclass(frozen=True)
class AverageRow:
    rank: int  # players with the same average share a rank: 1, 1, 3
    key: str
    name: str
    played: int
    average_guesses: float  # a fail counts as 7
    solve_rate: float


@dataclass(frozen=True)
class AverageLeaderboard:
    period: Period
    start: date | None  # first day covered (None when there's no data)
    end: date | None  # last day covered
    min_games: int  # games needed to be ranked
    rows: tuple[AverageRow, ...]
    not_ranked: tuple[tuple[str, int], ...]  # (name, games) of players below min_games


@dataclass(frozen=True)
class CrownRow:
    rank: int
    key: str
    name: str
    crowns: int
    played: int  # crowns are shown against this, e.g. 10/40


@dataclass(frozen=True)
class CrownLeaderboard:
    period: Period
    start: date | None
    end: date | None
    rows: tuple[CrownRow, ...]


@dataclass(frozen=True)
class StreakBreak:
    last_day: date  # the last day with a summary before it broke
    length: int  # how long it was when it broke
    restarted_on: date  # the first day of the next streak


@dataclass(frozen=True)
class GroupStreak:
    current: int  # 0 if there's no summary on as_of
    longest: int
    as_of: date | None
    breaks: tuple[StreakBreak, ...]  # oldest first


@dataclass(frozen=True)
class ActivityRow:
    key: str
    name: str
    games: int


@dataclass(frozen=True)
class Participation:
    period: Period
    start: date | None
    end: date | None
    days: int  # game days with a summary
    players_per_day: tuple[tuple[date, int], ...]
    average_players: float
    busiest_day: tuple[date, int] | None
    activity: tuple[ActivityRow, ...]  # everyone who played, most active first


def ranked(sort_values: list) -> list[int]:
    """Standard competition ranks (1, 1, 3) for values already sorted best first."""
    ranks = []
    for i, value in enumerate(sort_values):
        ranks.append(ranks[-1] if i and value == sort_values[i - 1] else i + 1)
    return ranks


def average_leaderboard(
    summaries: list[DailySummary],
    period: Period = "all",
    as_of: date | None = None,
    min_games: int | None = None,
) -> AverageLeaderboard:
    """Lowest average guesses first (fails count as 7), among players with enough games."""
    bounds = period_bounds(summaries, period, as_of)
    if bounds is None:
        return AverageLeaderboard(period, None, None, min_games or 1, (), ())
    start, end = bounds
    min_games = minimum_games(period, start, end) if min_games is None else min_games
    stats = player_stats(window(summaries, period, end), names=latest_names(summaries))
    qualified = [s for s in stats.values() if s.played >= min_games]
    qualified.sort(key=lambda s: (round(s.average_guesses, 9), -s.played, s.key))
    ranks = ranked([round(s.average_guesses, 9) for s in qualified])
    below = [s for s in stats.values() if s.played < min_games]
    below.sort(key=lambda s: (-s.played, s.key))
    return AverageLeaderboard(
        period=period,
        start=start,
        end=end,
        min_games=min_games,
        rows=tuple(
            AverageRow(rank, s.key, s.name, s.played, s.average_guesses, s.solve_rate)
            for rank, s in zip(ranks, qualified, strict=True)
        ),
        not_ranked=tuple((s.name, s.played) for s in below),
    )


def crown_leaderboard(
    summaries: list[DailySummary], period: Period = "all", as_of: date | None = None
) -> CrownLeaderboard:
    """Most crowns first; on a tie, fewer games played (a better crown rate) comes first."""
    bounds = period_bounds(summaries, period, as_of)
    if bounds is None:
        return CrownLeaderboard(period, None, None, ())
    start, end = bounds
    stats = player_stats(window(summaries, period, end), names=latest_names(summaries))
    crowned = [s for s in stats.values() if s.crowns]
    crowned.sort(key=lambda s: (-s.crowns, s.played, s.key))
    ranks = ranked([s.crowns for s in crowned])
    rows = tuple(
        CrownRow(rank, s.key, s.name, s.crowns, s.played)
        for rank, s in zip(ranks, crowned, strict=True)
    )
    return CrownLeaderboard(period, start, end, rows)


def group_streak(summaries: list[DailySummary], as_of: date | None = None) -> GroupStreak:
    """The group (channel) streak, read from the number the Wordle app posts each day.

    A break is where the number drops instead of rising by the days that passed.
    If days are missing from the archive but the number rose to match, the streak held.
    """
    as_of = as_of or latest_day(summaries)
    days = [s for s in window(summaries, "all", as_of) if s.group_streak is not None]
    breaks = []
    for previous, summary in zip(days, days[1:], strict=False):
        gap = (summary.game_date - previous.game_date).days
        if summary.group_streak < previous.group_streak + gap:
            breaks.append(
                StreakBreak(
                    last_day=previous.game_date,
                    length=previous.group_streak,
                    restarted_on=summary.game_date - timedelta(days=summary.group_streak - 1),
                )
            )
    current = days[-1].group_streak if days and days[-1].game_date == as_of else 0
    return GroupStreak(
        current=current,
        longest=max((s.group_streak for s in days), default=0),
        as_of=as_of,
        breaks=tuple(breaks),
    )


def participation(
    summaries: list[DailySummary], period: Period = "all", as_of: date | None = None
) -> Participation:
    """How many play each day, and everyone ranked from most to least active."""
    bounds = period_bounds(summaries, period, as_of)
    start, end = bounds if bounds else (None, None)
    in_period = window(summaries, period, end) if bounds else []
    per_day = tuple((s.game_date, len(s.results)) for s in in_period)
    counts = Counter(r.player.key for s in in_period for r in s.results)
    names = latest_names(summaries)
    return Participation(
        period=period,
        start=start,
        end=end,
        days=len(per_day),
        players_per_day=per_day,
        average_players=sum(n for _, n in per_day) / len(per_day) if per_day else 0.0,
        busiest_day=max(per_day, key=lambda d: d[1], default=None),
        activity=tuple(
            ActivityRow(key, display_name(key, names), games)
            for key, games in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ),
    )
