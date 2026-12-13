"""The shapes of wordbot's data: who played, how they did, and one day's summary.

These are plain dataclasses with no AWS or Discord code, so the parser, the stats
and (later) the database code can all share them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class Player:
    """One person in a summary.

    Discord shows a player as a mention (<@123...>) when it can link them, which gives
    a stable user ID. Sometimes it can't, for example after someone leaves the server,
    and the summary only shows plain text (@name). Exactly one of the two is set.
    """

    user_id: str | None = None
    name: str | None = None

    def __post_init__(self) -> None:
        if (self.user_id is None) == (self.name is None):
            raise ValueError("A Player needs exactly one of user_id or name")

    @property
    def key(self) -> str:
        """A string that identifies this player, for grouping and storage."""
        if self.user_id is not None:
            return f"id:{self.user_id}"
        return f"name:{self.name.casefold()}"


@dataclass(frozen=True)
class Result:
    """How one player did on one day."""

    player: Player
    guesses: int | None  # 1 to 6, or None for a fail (X/6)
    crowned: bool  # True for the day's best score (the crown line)

    @property
    def solved(self) -> bool:
        return self.guesses is not None


@dataclass(frozen=True)
class DailySummary:
    """Everything the parser gets out of one Wordle summary message."""

    message_id: str
    posted_at: datetime  # when Discord says it was posted, timezone-aware
    game_date: date  # the day being reported: the day before it was posted
    puzzle_number: int
    group_streak: int | None
    results: tuple[Result, ...]
    usernames: dict[str, str] = field(default_factory=dict)  # user ID -> username
    # user ID -> the name Discord shows (global_name, or the username if there is none).
    # A player who appears as plain text @name is shown by this name, so identity.py
    # uses it to match them back to their user ID.
    display_names: dict[str, str] = field(default_factory=dict)
