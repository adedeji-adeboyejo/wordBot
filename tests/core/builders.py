"""Build small DailySummary objects by hand, for tests that need exact control.

    day("2026-11-03", {"ada": 3, "bo": 5, "@cy": None}, streak=12)

gives the summary for 3 Nov 2026: ada solved in 3 (and gets the crown), bo in 5,
and a name-only player "cy" failed. Keys starting with @ are plain-text names;
any other key is a user ID. fixture_summaries() loads the real fixtures instead.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from wordbot.core.models import DailySummary, Player, Result
from wordbot.core.parser import parse_summary
from wordbot.core.puzzles import puzzle_number

FIXTURES = Path(__file__).parent.parent / "fixtures" / "summaries"


def fixture_summaries() -> list[DailySummary]:
    """Every real (redacted) summary in tests/fixtures/summaries/, oldest first."""
    parsed = [parse_summary(json.loads(p.read_text(encoding="utf-8"))) for p in FIXTURES.glob("*")]
    return sorted((s for s in parsed if s is not None), key=lambda s: s.game_date)


def player(token: str) -> Player:
    if token.startswith("@"):
        return Player(name=token[1:])
    return Player(user_id=token)


def day(
    when: str,
    scores: dict[str, int | None],
    streak: int | None = None,
    display_names: dict[str, str] | None = None,
) -> DailySummary:
    game_date = date.fromisoformat(when)
    solved = [g for g in scores.values() if g is not None]
    best = min(solved) if solved else None
    results = tuple(
        Result(player=player(token), guesses=g, crowned=g is not None and g == best)
        for token, g in scores.items()
    )
    return DailySummary(
        message_id=f"msg-{when}",
        posted_at=datetime.combine(game_date + timedelta(days=1), time(14, 0), tzinfo=UTC),
        game_date=game_date,
        puzzle_number=puzzle_number(game_date),
        group_streak=streak,
        results=results,
        display_names=display_names or {},
    )
