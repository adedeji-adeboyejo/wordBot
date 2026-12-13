"""Per-player stats: games, solves, fails, averages, distribution, crowns, streaks."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from wordbot.core.analytics.history import latest_day, score, window
from wordbot.core.identity import latest_names
from wordbot.core.models import DailySummary, Result

DISTRIBUTION_KEYS = ("1", "2", "3", "4", "5", "6", "X")
ONE_DAY = timedelta(days=1)


@dataclass(frozen=True)
class PlayerStats:
    key: str  # Player.key, e.g. "id:123..." or "name:kemi"
    name: str  # their newest display name (or @name, or user ID if no name is known)
    played: int
    solved: int
    solve_rate: float  # 0 to 1
    failed: int
    fail_rate: float  # 0 to 1
    average_guesses: float  # every game; a fail counts as 7
    average_win_guesses: float | None  # solved games only; None if never solved
    distribution: dict[str, int]  # "1" to "6" and "X" -> number of games
    crowns: int  # shown against games played, e.g. 10/40
    current_streak: int  # days played in a row, ending on as_of (0 if they missed it)
    longest_streak: int
    longest_win_streak: int  # days in a row played AND solved; a fail or a missed day ends it
    first_played: date
    last_played: date


def play_streaks(days: list[date], as_of: date) -> tuple[int, int]:
    """(current, longest) runs of consecutive days in a sorted list of days played."""
    longest = run = 0
    previous = None
    for day in days:
        run = run + 1 if previous is not None and day - previous == ONE_DAY else 1
        longest = max(longest, run)
        previous = day
    current = run if previous == as_of else 0
    return current, longest


def longest_win_streak(games: list[tuple[date, Result]]) -> int:
    """Longest run of consecutive days solved, the way NYT Wordle counts its streak."""
    longest = run = 0
    previous = None  # the last solved day in the current run
    for day, result in games:
        if result.guesses is None:
            run, previous = 0, None
            continue
        run = run + 1 if previous is not None and day - previous == ONE_DAY else 1
        longest = max(longest, run)
        previous = day
    return longest


def stats_for(key: str, name: str, games: list[tuple[date, Result]], as_of: date) -> PlayerStats:
    results = [r for _, r in games]
    played = len(results)
    solved = [r.guesses for r in results if r.guesses is not None]
    distribution = dict.fromkeys(DISTRIBUTION_KEYS, 0)
    for r in results:
        distribution["X" if r.guesses is None else str(r.guesses)] += 1
    days = [d for d, _ in games]
    current, longest = play_streaks(days, as_of)
    return PlayerStats(
        key=key,
        name=name,
        played=played,
        solved=len(solved),
        solve_rate=len(solved) / played,
        failed=played - len(solved),
        fail_rate=(played - len(solved)) / played,
        average_guesses=sum(score(r.guesses) for r in results) / played,
        average_win_guesses=sum(solved) / len(solved) if solved else None,
        distribution=distribution,
        crowns=sum(r.crowned for r in results),
        current_streak=current,
        longest_streak=longest,
        longest_win_streak=longest_win_streak(games),
        first_played=days[0],
        last_played=days[-1],
    )


def games_by_player(summaries: list[DailySummary]) -> dict[str, list[tuple[date, Result]]]:
    """Player key -> every (day, result) they have, oldest first."""
    games: dict[str, list[tuple[date, Result]]] = defaultdict(list)
    for summary in summaries:
        for result in summary.results:
            games[result.player.key].append((summary.game_date, result))
    return games


def display_name(key: str, names: dict[str, str]) -> str:
    """The name to show for a player key; falls back to the ID or name inside the key."""
    return names.get(key) or key.split(":", 1)[1]


def player_stats(
    summaries: list[DailySummary],
    as_of: date | None = None,
    names: dict[str, str] | None = None,
) -> dict[str, PlayerStats]:
    """Stats for every player, from prepared summaries up to as_of (default: latest day).

    names (key -> display name) defaults to the newest names in these summaries.
    """
    as_of = as_of or latest_day(summaries)
    if as_of is None:
        return {}
    names = latest_names(summaries) if names is None else names
    games = games_by_player(window(summaries, "all", as_of))
    return {
        key: stats_for(key, display_name(key, names), player_games, as_of)
        for key, player_games in games.items()
    }
