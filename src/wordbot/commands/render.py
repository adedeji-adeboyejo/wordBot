"""Turn stats into Discord replies. Pure functions: no AWS and no Discord calls.

An embed is Discord's card format: a title, a grid of fields, and a footer. Every stats
embed says in its footer which dates it covers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from wordbot.commands.definitions import DEFAULT_TIMEZONE, timezone_label
from wordbot.core.analytics.group import (
    AverageLeaderboard,
    CrownLeaderboard,
    GroupStreak,
    Participation,
)
from wordbot.core.analytics.players import PlayerStats

GREEN = 0x6AAA64  # the stripe down the embed's left side
BAR_WIDTH = 19  # longest bar, in characters; keeps the graph on one line on a phone
FAIL_NOTE = "a fail counts as 7"
MAX_ROWS = 15  # players listed on a leaderboard before "and N more"
GROUP_ROWS = 5  # players in each list on the group card
BREAKS_SHOWN = 3
PERIOD_NAMES = {"week": "this week", "month": "this month", "all": "all time"}

MARKDOWN = re.compile(r"([\\*_~`|<>\[\]#])")


@dataclass(frozen=True)
class Reply:
    """What a command answers with: plain text or an embed."""

    content: str | None = None
    embed: dict | None = None
    private: bool = False  # only the person who used the command sees it
    items: int | None = None  # rows read from DynamoDB, for the log line


def plain(name: str) -> str:
    """A display name with Discord's formatting switched off, so it shows as typed."""
    return MARKDOWN.sub(r"\\\1", " ".join(name.split()))


def date_range(start: date, end: date) -> str:
    """'Mon 14 Dec to Sat 19 Dec 2026'; the first year shows only when it differs."""
    last = f"{end:%a} {end.day} {end:%b %Y}"
    if start == end:
        return last
    first = f"{start:%a} {start.day} {start:%b}"
    if start.year != end.year:
        first += f" {start.year}"
    return f"{first} to {last}"


def distribution_bars(distribution: dict[str, int]) -> str:
    """The guess distribution as a text bar graph, one line per score.

    One block is one game until the longest bar would pass BAR_WIDTH; then all the bars
    shrink to fit. A score that happened at least once always gets a block.
    """
    scale = min(1, BAR_WIDTH / max(1, *distribution.values()))
    lines = []
    for label, count in distribution.items():
        blocks = max(1, round(count * scale)) if count else 0
        lines.append(f"{label}  {'█' * blocks:<{BAR_WIDTH}} {count}")
    return "\n".join(lines)


def field(name: str, value: str, inline: bool = True) -> dict:
    return {"name": name, "value": value, "inline": inline}


def footer(parts: list[str], timezone: str) -> dict:
    """The line under an embed. Names the server's timezone unless it's the default."""
    if timezone != DEFAULT_TIMEZONE:
        parts = [*parts, f"timezone: {timezone_label(timezone)}"]
    return {"text": " · ".join(parts)}


def player_embed(
    stats: PlayerStats, start: date, end: date, timezone: str = DEFAULT_TIMEZONE
) -> dict:
    """One player's all-time card. start and end are the days the server's history covers."""
    win_average = stats.average_win_guesses
    return {
        "title": f"{plain(stats.name)}'s Wordle stats",
        "color": GREEN,
        "fields": [  # Discord puts three inline fields on a row
            field("Games", str(stats.played)),
            field("Solved", f"{stats.solved} ({stats.solve_rate:.0%})"),
            field("Failed", f"{stats.failed} ({stats.fail_rate:.0%})"),
            field("Average", f"{stats.average_guesses:.2f}"),
            field("Win average", "-" if win_average is None else f"{win_average:.2f}"),
            field("Crowns", f"{stats.crowns}/{stats.played}"),
            field("Play streak", f"{stats.current_streak} now, {stats.longest_streak} longest"),
            field("Win streak", f"{stats.longest_win_streak} longest"),
            field(
                "Guess distribution",
                f"```\n{distribution_bars(stats.distribution)}\n```",
                inline=False,
            ),
        ],
        "footer": footer(["All time", date_range(start, end), FAIL_NOTE], timezone),
    }


def count(n: int, thing: str) -> str:
    """'1 game', '2 games'."""
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"


def leaderboard_embed(board: AverageLeaderboard, timezone: str = DEFAULT_TIMEZONE) -> dict:
    """Players ranked by average guesses, then who hasn't played enough to be ranked.

    The ranks are bold because Discord turns lines starting "1." into a list of its own
    and renumbers it, which would undo shared places (1, 2, 2, 4).
    """
    lines = [
        f"**{row.rank}.** {plain(row.name)} · **{row.average_guesses:.2f}** "
        f"over {count(row.played, 'game')} · {row.solve_rate:.0%} solved"
        for row in board.rows[:MAX_ROWS]
    ]
    if len(board.rows) > MAX_ROWS:
        lines.append(f"and {len(board.rows) - MAX_ROWS} more")
    if not lines:
        when = "" if board.period == "all" else f" {PERIOD_NAMES[board.period]}"
        lines.append(f"Nobody has enough games yet{when}.")

    if board.not_ranked:
        waiting = [f"{plain(name)} ({count(n, 'game')})" for name, n in board.not_ranked[:MAX_ROWS]]
        if len(board.not_ranked) > MAX_ROWS:
            waiting.append(f"and {len(board.not_ranked) - MAX_ROWS} more")
        lines += ["", f"Not ranked yet: {', '.join(waiting)}"]

    notes = [f"{count(board.min_games, 'game')} to rank", FAIL_NOTE]
    if board.start and board.end:  # None when the server has no summaries at all
        notes.insert(0, date_range(board.start, board.end))
    return {
        "title": f"Average leaderboard · {PERIOD_NAMES[board.period]}",
        "color": GREEN,
        "description": "\n".join(lines),
        "footer": footer(notes, timezone),
    }


def top(lines: list[str]) -> str:
    """The first GROUP_ROWS lines, then how many were left out."""
    shown = lines[:GROUP_ROWS]
    if len(lines) > GROUP_ROWS:
        shown.append(f"and {len(lines) - GROUP_ROWS} more")
    return "\n".join(shown)


def streak_text(streak: GroupStreak) -> str:
    """Current and longest, then the latest breaks, newest first."""
    lines = [f"**{count(streak.current, 'day')}** now, {count(streak.longest, 'day')} longest"]
    for b in reversed(streak.breaks[-BREAKS_SHOWN:]):
        lines.append(
            f"Broke at {count(b.length, 'day')} after {date_range(b.last_day, b.last_day)}, "
            f"restarted {date_range(b.restarted_on, b.restarted_on)}"
        )
    if not streak.breaks:
        lines.append("No breaks on record")
    return "\n".join(lines)


def group_embed(
    streak: GroupStreak,
    crowns: CrownLeaderboard,
    players: Participation,
    timezone: str = DEFAULT_TIMEZONE,
) -> dict:
    """The whole group's card. The streak is all time; the rest covers the chosen period."""
    crown_lines = [f"**{r.rank}.** {plain(r.name)} · {r.crowns}/{r.played}" for r in crowns.rows]
    active_lines = [f"{plain(r.name)} · {count(r.games, 'game')}" for r in players.activity]
    busiest, most = players.busiest_day
    dates = date_range(players.start, players.end)
    return {
        "title": f"Group stats · {PERIOD_NAMES[players.period]}",
        "color": GREEN,
        "fields": [
            field("Channel streak (all time)", streak_text(streak), inline=False),
            field("Crowns", top(crown_lines) or "No crowns yet"),
            field("Most active", top(active_lines) or "Nobody yet"),
            field(
                "Players",
                f"{players.average_players:.1f} a day on average\n"
                f"Busiest: {date_range(busiest, busiest)}, {count(most, 'player')}",
                inline=False,
            ),
        ],
        "footer": footer([PERIOD_NAMES[players.period].capitalize(), dates], timezone),
    }
