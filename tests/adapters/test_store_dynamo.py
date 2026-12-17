"""Saving summaries to DynamoDB and reading them back (DynamoDB faked by moto)."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from wordbot.adapters.store_dynamo import (
    get_config,
    guild_pk,
    items_to_summaries,
    load_summaries,
    query_items,
    save_summary,
    summary_to_items,
)
from wordbot.core.models import Player, Result
from wordbot.core.parser import parse_summary

GUILD = "123456789012345678"
FIXTURES = Path(__file__).parent.parent / "fixtures" / "summaries"


def fixture_summaries():
    """Every real (redacted) summary in the fixtures, oldest first."""
    parsed = [parse_summary(json.loads(p.read_text(encoding="utf-8"))) for p in FIXTURES.glob("*")]
    return sorted((s for s in parsed if s is not None), key=lambda s: s.game_date)


def as_stored(summary):
    """What a summary looks like after a round trip: usernames aren't stored."""
    return replace(summary, usernames={})


def biggest():
    return max(fixture_summaries(), key=lambda s: len(s.results))


# --- Converting, no AWS ---


@pytest.mark.parametrize("summary", fixture_summaries(), ids=lambda s: str(s.game_date))
def test_items_convert_back_to_the_same_summary(summary):
    day, results = summary_to_items(GUILD, summary)
    assert items_to_summaries([day, *results]) == [as_stored(summary)]


def test_a_fail_has_no_guess_count():
    summary = biggest()
    _, results = summary_to_items(GUILD, summary)
    fails = [r for r in results if not r["solved"]]
    assert fails
    assert all("guesses" not in r for r in fails)


def test_keys_follow_the_data_model():
    summary = biggest()
    day, results = summary_to_items(GUILD, summary)
    assert day["PK"] == f"GUILD#{GUILD}"
    assert day["SK"] == f"DAY#{summary.game_date.isoformat()}"
    assert results[0]["SK"] == f"RESULT#{summary.game_date.isoformat()}#id:100000000000000011"
    assert day["player_count"] == len(summary.results)


def test_times_are_stored_in_utc_with_microseconds():
    summary = replace(biggest(), posted_at=datetime.fromisoformat("2026-11-30T22:30:00-05:00"))
    day, results = summary_to_items(GUILD, summary)
    assert day["posted_at"] == "2026-12-01T03:30:00.000000+00:00"
    assert items_to_summaries([day, *results])[0].posted_at == summary.posted_at


def test_a_plain_name_keeps_how_it_was_written():
    summary = replace(
        biggest(), results=(Result(player=Player(name="Ada Lovelace"), guesses=3, crowned=True),)
    )
    day, results = summary_to_items(GUILD, summary)
    assert results[0]["SK"].endswith("#name:ada lovelace")
    assert results[0]["name"] == "Ada Lovelace"
    assert items_to_summaries([day, *results])[0].results[0].player.name == "Ada Lovelace"


def test_a_player_listed_twice_keeps_their_first_score():
    first = Result(player=Player(user_id="111111111111111111"), guesses=3, crowned=True)
    again = Result(player=Player(user_id="111111111111111111"), guesses=5, crowned=False)
    _, results = summary_to_items(GUILD, replace(biggest(), results=(first, again)))
    assert [r["guesses"] for r in results] == [3]


# --- Reading and writing ---


def test_every_fixture_survives_a_save_and_load(table):
    summaries = fixture_summaries()
    for summary in summaries:
        assert save_summary(table, GUILD, summary)
    assert load_summaries(table, GUILD) == [as_stored(s) for s in summaries]


def test_saving_twice_adds_nothing(table):
    summary = biggest()
    save_summary(table, GUILD, summary)
    before = query_items(table, GUILD)
    assert save_summary(table, GUILD, summary)
    assert query_items(table, GUILD) == before


def test_servers_are_kept_apart(table):
    save_summary(table, GUILD, biggest())
    assert load_summaries(table, "999999999999999999") == []


def later_post(summary):
    """Another post for the same day, an hour later, with only the first two players."""
    return replace(
        summary,
        message_id="1577213517625569999",
        posted_at=summary.posted_at + timedelta(hours=1),
        results=summary.results[:2],
    )


def test_the_later_post_of_a_day_wins(table):
    original = biggest()
    repost = later_post(original)
    save_summary(table, GUILD, original)
    assert save_summary(table, GUILD, repost)
    # The original's other result rows are still there, but are ignored when reading
    assert load_summaries(table, GUILD) == [as_stored(repost)]


def test_an_older_post_never_replaces_a_newer_one(table):
    original = biggest()
    repost = later_post(original)
    save_summary(table, GUILD, repost)
    assert save_summary(table, GUILD, original) is False  # arrived late: skipped
    assert load_summaries(table, GUILD) == [as_stored(repost)]


def test_config_is_none_until_set_up(table):
    assert get_config(table, GUILD) is None
    table.put_item(Item={"PK": guild_pk(GUILD), "SK": "CONFIG", "timezone": "UTC"})
    assert get_config(table, GUILD)["timezone"] == "UTC"
