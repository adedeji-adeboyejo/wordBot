"""Parser tests, built on real (redacted) Wordle summaries in tests/fixtures/summaries/."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from wordbot.core.models import Player
from wordbot.core.parser import (
    SummaryParseError,
    game_date_for,
    parse_content,
    parse_players,
    parse_summary,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "summaries"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def uid(n: int) -> str:
    """The fake user ID make_fixtures.py gave the nth person."""
    return str(100000000000000000 + n)


def scores(summary) -> list[tuple[str, int | None, bool]]:
    return [(r.player.key, r.guesses, r.crowned) for r in summary.results]


def test_day_with_two_fails():
    summary = parse_summary(load("2026-08-17_7668.json"))

    assert summary.group_streak == 2
    assert summary.game_date == date(2026, 8, 16)
    assert summary.puzzle_number == 1884
    assert scores(summary) == [
        (f"id:{uid(5)}", 4, True),
        (f"id:{uid(4)}", 5, False),
        (f"id:{uid(2)}", 6, False),
        (f"id:{uid(3)}", None, False),
        (f"id:{uid(1)}", None, False),
    ]


def test_was_playing_message_is_not_a_summary():
    assert parse_summary(load("2026-08-15_4909.json")) is None


def test_players_shown_as_plain_names():
    summary = parse_summary(load("2026-09-04_9208.json"))

    assert summary.group_streak == 20
    assert summary.game_date == date(2026, 9, 3)
    assert [r.player for r in summary.results] == [
        Player(name="player5"),
        Player(name="player2"),
        Player(user_id=uid(7)),
    ]
    assert [r.guesses for r in summary.results] == [5, None, None]


def test_posted_just_after_midnight_reports_the_day_before():
    # 04:25 UTC on 1 Nov is 00:25 in Toronto, so the results are for 31 Oct
    summary = parse_summary(load("2026-11-01_7133.json"))

    assert summary.game_date == date(2026, 10, 31)
    assert summary.puzzle_number == 1960
    assert summary.group_streak == 78
    assert summary.usernames == {uid(2): "player2", uid(5): "player5"}
    assert summary.display_names == {uid(2): "player2", uid(5): "player5"}


def test_display_name_is_global_name_or_else_username():
    message = {
        "id": "1",
        "timestamp": "2026-12-02T15:00:00+00:00",
        "content": "On a 1 day streak! Here are yesterday's results:\n👑 3/6: <@1> <@2>",
        "mentions": [
            {"id": "1", "username": "tobi_t", "global_name": "Tobi T"},
            {"id": "2", "username": "kemi", "global_name": None},
        ],
    }
    assert parse_summary(message).display_names == {"1": "Tobi T", "2": "kemi"}


def test_two_players_share_the_crown():
    summary = parse_summary(load("2026-12-01_1099.json"))

    assert summary.group_streak == 108
    assert summary.game_date == date(2026, 11, 30)
    assert len(summary.results) == 9
    crowned = [r for r in summary.results if r.crowned]
    assert [(r.player.user_id, r.guesses) for r in crowned] == [(uid(11), 3), (uid(1), 3)]
    assert sum(not r.solved for r in summary.results) == 1


def test_timezone_decides_which_day_yesterday_is():
    posted = datetime(2026, 12, 2, 3, 0, tzinfo=UTC)  # 22:00 on 1 Dec in Toronto
    assert game_date_for(posted) == date(2026, 11, 30)
    assert game_date_for(posted, ZoneInfo("UTC")) == date(2026, 12, 1)


def test_changed_score_format_raises_instead_of_guessing():
    content = "**Your group is on a 3 day streak!** Here are yesterday's results:\n👑 4/6 - <@1>"
    with pytest.raises(SummaryParseError):
        parse_content(content)


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.name)
def test_every_fixture(path):
    """Whatever fixtures you add, these rules must hold."""
    summary = parse_summary(json.loads(path.read_text(encoding="utf-8")))
    if summary is None:
        return  # not a summary, e.g. "was playing"

    assert summary.results, "a summary has at least one result"
    solved = [r.guesses for r in summary.results if r.solved]
    crowned = {r.guesses for r in summary.results if r.crowned}
    if solved:
        assert crowned == {min(solved)}, "the crown goes to the best score"
    assert summary.puzzle_number > 1000


def test_player_names_with_spaces_and_old_style_mentions():
    assert parse_players("@Tobi T <@!123> @kemi") == [
        Player(name="Tobi T"),
        Player(user_id="123"),
        Player(name="kemi"),
    ]
