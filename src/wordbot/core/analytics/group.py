"""Group stats: leaderboards, the group streak, and participation."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from wordbot.core.analytics.history import Period, latest_day, window
from wordbot.core.analytics.players import player_stats
from wordbot.core.models import DailySummary

# Fewest games needed to appear on the average leaderboard, so one lucky 2/6 can't top it.
# Starting guesses: tune them once the real history is in (scripts/stats_report.py).
DEFAULT_MIN_GAMES = {"week": 4, "month": 12, "all": 20}


@dataclass(frozen=True)
class AverageRow:
    rank: int  # players with the same average share a rank: 1, 1, 3
    key: str
    played: int
    average_guesses: float
    solve_rate: float


@dataclass(frozen=True)
class CrownRow:
    rank: int
    key: str
    crowns: int
    played: int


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
class Participation:
    days: int  # game days with a summary
    players_per_day: tuple[tuple[date, int], ...]
    average_players: float
    busiest_day: tuple[date, int] | None
    games_by_player: tuple[tuple[str, int], ...]  # most active first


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
) -> list[AverageRow]:
    """Lowest average guesses first (fails count as 7), among players with enough games."""
    min_games = DEFAULT_MIN_GAMES[period] if min_games is None else min_games
    in_period = window(summaries, period, as_of)
    stats = [s for s in player_stats(in_period).values() if s.played >= min_games]
    stats.sort(key=lambda s: (round(s.average_guesses, 9), -s.played, s.key))
    ranks = ranked([round(s.average_guesses, 9) for s in stats])
    return [
        AverageRow(rank, s.key, s.played, s.average_guesses, s.solve_rate)
        for rank, s in zip(ranks, stats, strict=True)
    ]


def crown_leaderboard(
    summaries: list[DailySummary], period: Period = "all", as_of: date | None = None
) -> list[CrownRow]:
    """Most crowns first; on a tie, fewer games played (a better crown rate) comes first."""
    stats = [s for s in player_stats(window(summaries, period, as_of)).values() if s.crowns]
    stats.sort(key=lambda s: (-s.crowns, s.played, s.key))
    ranks = ranked([s.crowns for s in stats])
    return [CrownRow(rank, s.key, s.crowns, s.played) for rank, s in zip(ranks, stats, strict=True)]


def group_streak(summaries: list[DailySummary], as_of: date | None = None) -> GroupStreak:
    """The group streak, read from the number the Wordle app posts each day.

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
    """How many play each day, and who plays most and least."""
    in_period = window(summaries, period, as_of)
    per_day = tuple((s.game_date, len(s.results)) for s in in_period)
    counts = Counter(r.player.key for s in in_period for r in s.results)
    return Participation(
        days=len(per_day),
        players_per_day=per_day,
        average_players=sum(n for _, n in per_day) / len(per_day) if per_day else 0.0,
        busiest_day=max(per_day, key=lambda d: d[1], default=None),
        games_by_player=tuple(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))),
    )
