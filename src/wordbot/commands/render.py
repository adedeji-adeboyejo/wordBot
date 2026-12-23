"""Turn stats into Discord replies. Pure functions: no AWS and no Discord calls.

An embed is Discord's card format: a title, a grid of fields, and a footer. Every stats
embed says in its footer which dates it covers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from wordbot.core.analytics.players import PlayerStats

GREEN = 0x6AAA64  # the stripe down the embed's left side
BAR_WIDTH = 19  # longest bar, in characters; keeps the graph on one line on a phone
FAIL_NOTE = "a fail counts as 7"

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


def player_embed(stats: PlayerStats, start: date, end: date) -> dict:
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
        "footer": {"text": f"All time · {date_range(start, end)} · {FAIL_NOTE}"},
    }
