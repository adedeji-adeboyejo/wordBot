"""Turn the Wordle app's daily summary message into structured results.

A summary looks like this (one line per score, best first):

    **Your group is on a 108 day streak!** 🔥🔥🔥 Here are yesterday's results:
    👑 3/6: <@111> <@222>
    4/6: <@333>
    X/6: @someone <@444>

The Wordle app also posts other messages, such as "player2 was playing".
Those are not summaries, and parse_summary() returns None for them.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from wordbot.core.models import DailySummary, Player, Result
from wordbot.core.puzzles import puzzle_number

DEFAULT_TIMEZONE = ZoneInfo("America/Toronto")

# "Here are yesterday's results" marks a summary (allowing a straight or curly apostrophe)
SUMMARY_MARKER = re.compile(r"Here are yesterday.s results", re.IGNORECASE)

# "Your group is on a 108 day streak"
STREAK = re.compile(r"on an? (\d+) day streak", re.IGNORECASE)

# One score line: an optional crown, the score (1-6 or X), "/6", a colon, then the players
RESULT_LINE = re.compile(r"^\s*(?P<crown>👑)?\s*(?P<score>[1-6X])/6\*?:\s*(?P<players>.+?)\s*$")

# One player on a score line: a mention <@123> (or <@!123>), or plain text @name.
# A plain name runs until the next player starts, so names with spaces still work.
PLAYER = re.compile(r"<@!?(?P<user_id>\d+)>|@(?P<name>.+?)(?=\s+<@|\s+@|$)")


class SummaryParseError(ValueError):
    """The message looks like a summary, but part of it couldn't be read."""


def is_summary(content: str) -> bool:
    return bool(SUMMARY_MARKER.search(content))


def parse_players(text: str) -> list[Player]:
    """Split the part after 'X/6:' into players."""
    players = []
    for match in PLAYER.finditer(text):
        if match.group("user_id"):
            players.append(Player(user_id=match.group("user_id")))
        else:
            players.append(Player(name=match.group("name").strip()))
    return players


def parse_content(content: str) -> tuple[int | None, list[Result]]:
    """Read the streak and every result from a summary's text."""
    streak_match = STREAK.search(content)
    streak = int(streak_match.group(1)) if streak_match else None

    results: list[Result] = []
    for line in content.splitlines():
        match = RESULT_LINE.match(line)
        if not match:
            if "/6" in line and not is_summary(line):
                # Looks like a score line but didn't match: the format may have changed
                raise SummaryParseError(f"Couldn't read score line: {line!r}")
            continue
        score = match.group("score")
        guesses = None if score == "X" else int(score)
        crowned = match.group("crown") is not None
        players = parse_players(match.group("players"))
        if not players:
            raise SummaryParseError(f"No players found on line: {line!r}")
        results.extend(Result(player=p, guesses=guesses, crowned=crowned) for p in players)
    return streak, results


def game_date_for(posted_at: datetime, timezone: ZoneInfo = DEFAULT_TIMEZONE) -> date:
    """The summary reports yesterday, so the game day is the day before it was posted.

    "Yesterday" depends on the timezone: 03:00 UTC on 2 Dec is still 1 Dec in Toronto.
    """
    return posted_at.astimezone(timezone).date() - timedelta(days=1)


def parse_summary(message: dict, timezone: ZoneInfo = DEFAULT_TIMEZONE) -> DailySummary | None:
    """Parse one Discord message. Returns None if it isn't a summary."""
    content = message.get("content") or ""
    if not is_summary(content):
        return None

    streak, results = parse_content(content)
    if not results:
        raise SummaryParseError(f"Summary {message.get('id')} has no score lines")

    posted_at = datetime.fromisoformat(message["timestamp"])
    mentions = message.get("mentions", [])
    game_date = game_date_for(posted_at, timezone)
    return DailySummary(
        message_id=message["id"],
        posted_at=posted_at,
        game_date=game_date,
        puzzle_number=puzzle_number(game_date),
        group_streak=streak,
        results=tuple(results),
        usernames={m["id"]: m.get("username", "") for m in mentions},
        display_names={m["id"]: m.get("global_name") or m.get("username", "") for m in mentions},
    )
