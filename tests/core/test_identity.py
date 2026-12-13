"""Matching plain-text @name players back to their user IDs."""

from builders import day, fixture_summaries

from wordbot.core.identity import latest_names, link_names, name_index
from wordbot.core.models import Player


def players(summary) -> list[Player]:
    return [r.player for r in summary.results]


def test_name_only_player_gets_the_id_that_used_that_name():
    history = [
        day("2026-09-01", {"111": 4}, display_names={"111": "Tobi T"}),
        day("2026-09-02", {"@tobi t": 3, "222": 5}),  # case doesn't matter
    ]
    linked = link_names(history)

    assert players(linked[1]) == [Player(user_id="111"), Player(user_id="222")]
    assert [(r.guesses, r.crowned) for r in linked[1].results] == [(3, True), (5, False)]


def test_a_name_seen_later_still_links():
    history = [
        day("2026-09-01", {"@kemi": None}),
        day("2026-09-05", {"333": 2}, display_names={"333": "kemi"}),
    ]
    assert players(link_names(history)[0]) == [Player(user_id="333")]


def test_unknown_name_stays_name_only():
    history = [day("2026-09-02", {"@ghost": 4}, display_names={})]
    assert players(link_names(history)[0]) == [Player(name="ghost")]


def test_name_used_by_two_ids_stays_name_only():
    history = [
        day("2026-09-01", {"111": 4}, display_names={"111": "Sam"}),
        day("2026-09-02", {"222": 4}, display_names={"222": "Sam"}),
        day("2026-09-03", {"@Sam": 5}),
    ]
    assert name_index(history)["sam"] == {"111", "222"}
    assert players(link_names(history)[2]) == [Player(name="Sam")]


def test_latest_names_prefers_the_newest_display_name():
    history = [
        day("2026-09-01", {"111": 4}, display_names={"111": "Old Name"}),
        day("2026-09-02", {"111": 4, "@ghost": 5}, display_names={"111": "New Name"}),
    ]
    assert latest_names(history) == {"id:111": "New Name", "name:ghost": "ghost"}


def test_real_fixtures_link_the_plain_names_on_4_september():
    """@player5 and @player2 are shown as names on 4 Sep, and as mentions on other days."""
    linked = link_names(fixture_summaries())
    sept_3 = next(s for s in linked if s.game_date.isoformat() == "2026-09-03")

    assert players(sept_3) == [
        Player(user_id="100000000000000005"),
        Player(user_id="100000000000000002"),
        Player(user_id="100000000000000007"),
    ]
