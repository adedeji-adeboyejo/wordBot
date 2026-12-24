"""Saving summaries to DynamoDB and reading them back (DynamoDB faked by moto)."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from wordbot.adapters.store_dynamo import (
    advance_last_message_id,
    delete_history,
    forget_player,
    get_config,
    guild_pk,
    items_to_summaries,
    load_summaries,
    opt_back_in,
    opt_out,
    opted_out,
    put_config,
    query_items,
    registered_guilds,
    save_summary,
    summary_to_items,
    without_players,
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


# --- Server config ---


def test_put_config_writes_the_whole_row(table):
    put_config(table, GUILD, "223456789012345678", last_message_id=1577213517625561099)
    config = get_config(table, GUILD)
    assert config["channel_id"] == "223456789012345678"
    assert config["last_message_id"] == 1577213517625561099
    assert config["timezone"] == "America/Toronto"
    assert config["backfill_done"] is False
    assert config["registered"] == "guild"


def test_registered_guilds_lists_only_config_rows(table):
    put_config(table, GUILD, "1", last_message_id=10)
    put_config(table, "999999999999999999", "2", last_message_id=20)
    save_summary(table, GUILD, biggest())  # day and result rows aren't in the index
    configs = registered_guilds(table)
    assert sorted(c["PK"] for c in configs) == [f"GUILD#{GUILD}", "GUILD#999999999999999999"]


def test_last_message_id_only_moves_forward(table):
    put_config(table, GUILD, "1", last_message_id=100)
    assert advance_last_message_id(table, GUILD, 200)
    assert advance_last_message_id(table, GUILD, 150) is False
    assert advance_last_message_id(table, GUILD, 200) is False
    assert get_config(table, GUILD)["last_message_id"] == 200


def test_advancing_a_server_that_was_never_set_up_does_nothing(table):
    assert advance_last_message_id(table, GUILD, 200) is False
    assert get_config(table, GUILD) is None


def test_delete_history_keeps_the_config_row_and_other_servers(table):
    other = "999999999999999999"
    for guild_id in (GUILD, other):
        put_config(table, guild_id, "1", last_message_id=100, timezone="UTC")
        for summary in fixture_summaries():
            save_summary(table, guild_id, summary)
    config, theirs = get_config(table, GUILD), query_items(table, other)

    assert delete_history(table, GUILD) == 23  # 4 days and 19 results
    assert query_items(table, GUILD) == [config]
    assert query_items(table, other) == theirs
    assert delete_history(table, GUILD) == 0


def test_delete_history_clears_more_than_one_batch(table):
    summary = biggest()
    for days in range(12):
        later = summary.game_date + timedelta(days=days)
        save_summary(table, GUILD, replace(summary, game_date=later))
    assert delete_history(table, GUILD) == 12 * 10  # DynamoDB deletes 25 at a time
    assert query_items(table, GUILD) == []


# --- forget-me (Phase 5d) ---------------------------------------------------------

PLAYER_1 = "100000000000000001"  # in every fixture, shown as a mention
PLAYER_5 = "100000000000000005"  # once shown only as plain text, @player5
OTHER_GUILD = "999999999999999999"


@pytest.fixture
def two_guilds(table):
    for guild in (GUILD, OTHER_GUILD):
        put_config(table, guild, "223456789012345678", last_message_id=1)
        for summary in fixture_summaries():
            save_summary(table, guild, summary)
    return table


def results_of(table, guild, user_id, name=None):
    keys = {f"id:{user_id}"} | ({f"name:{name}"} if name else set())
    return [
        i
        for i in query_items(table, guild)
        if i["SK"].startswith("RESULT#") and i["SK"].split("#", 2)[2] in keys
    ]


def test_forgetting_deletes_one_players_results_in_one_server(two_guilds):
    table = two_guilds
    before = len(results_of(table, GUILD, PLAYER_1))
    others = len(query_items(table, GUILD)) - before
    assert forget_player(table, GUILD, PLAYER_1) == before > 0
    assert results_of(table, GUILD, PLAYER_1) == []
    assert len(results_of(table, OTHER_GUILD, PLAYER_1)) == before  # other server untouched
    assert len(query_items(table, GUILD)) == others + 1  # everyone else, plus the opt-out


def test_forgetting_also_deletes_plain_name_results_and_display_names(two_guilds):
    table = two_guilds
    assert results_of(table, GUILD, PLAYER_5, name="player5")
    forget_player(table, GUILD, PLAYER_5)
    assert results_of(table, GUILD, PLAYER_5, name="player5") == []
    days = [i for i in query_items(table, GUILD) if i["SK"].startswith("DAY#")]
    assert all(PLAYER_5 not in day.get("display_names", {}) for day in days)
    assert opted_out(table, GUILD) == {PLAYER_5: {"player5"}}


def test_forgetting_twice_is_harmless_and_keeps_the_names(two_guilds):
    table = two_guilds
    forget_player(table, GUILD, PLAYER_5)
    assert forget_player(table, GUILD, PLAYER_5) == 0
    assert opted_out(table, GUILD) == {PLAYER_5: {"player5"}}


def test_a_forgotten_player_is_gone_from_the_stats(two_guilds):
    forget_player(two_guilds, GUILD, PLAYER_5)
    for summary in load_summaries(two_guilds, GUILD):
        keys = {r.player.key for r in summary.results}
        assert f"id:{PLAYER_5}" not in keys and "name:player5" not in keys


def test_opting_back_in_says_whether_there_was_anything_to_undo(table):
    assert opt_back_in(table, GUILD, PLAYER_1) is False
    opt_out(table, GUILD, PLAYER_1)
    assert opted_out(table, GUILD) == {PLAYER_1: set()}
    assert opt_back_in(table, GUILD, PLAYER_1) is True
    assert opted_out(table, GUILD) == {}


def test_without_players_drops_results_and_names_but_keeps_the_crown():
    summary = next(
        s for s in fixture_summaries() if PLAYER_1 in {r.player.user_id for r in s.results}
    )
    crowned = [r.player.key for r in summary.results if r.crowned]
    trimmed = without_players(summary, {PLAYER_1: set()})
    assert f"id:{PLAYER_1}" not in {r.player.key for r in trimmed.results}
    assert len(trimmed.results) == len(summary.results) - 1
    assert PLAYER_1 not in trimmed.display_names
    assert [r.player.key for r in trimmed.results if r.crowned] == [
        k for k in crowned if k != f"id:{PLAYER_1}"
    ]
    assert without_players(summary, {}) is summary


def test_deleting_history_keeps_the_opt_outs(two_guilds):
    forget_player(two_guilds, GUILD, PLAYER_1)
    delete_history(two_guilds, GUILD)
    assert set(opted_out(two_guilds, GUILD)) == {PLAYER_1}
    assert get_config(two_guilds, GUILD) is not None
