"""Reading a server's history for the stats commands, from a fake DynamoDB table."""

from datetime import date

import pytest

from wordbot.adapters.store_dynamo import load_summaries, put_config, query_items
from wordbot.commands import dispatch, server
from wordbot.commands.server import load_server, option_value
from wordbot.core.analytics import prepare


def test_load_server_returns_the_config_and_prepared_summaries(stored_guild, table):
    loaded = load_server(stored_guild)
    assert loaded.config["channel_id"] == "223456789012345678"
    assert loaded.summaries == prepare(load_summaries(table, stored_guild))
    assert [s.game_date for s in loaded.summaries] == [
        date(2026, 8, 16),
        date(2026, 9, 3),
        date(2026, 10, 31),
        date(2026, 11, 30),
    ]
    assert loaded.items == len(query_items(table, stored_guild))


def test_a_server_that_isnt_set_up_is_none(stored_guild):
    assert load_server("999") is None


def test_rows_without_a_config_row_still_count_as_not_set_up(stored_guild, table):
    table.delete_item(Key={"PK": f"GUILD#{stored_guild}", "SK": "CONFIG"})
    assert load_server(stored_guild) is None


def test_the_table_connection_is_kept_between_commands(stored_guild):
    load_server(stored_guild)
    first = server.get_table()
    load_server(stored_guild)
    assert server.get_table() is first


def test_option_value_reads_the_subcommands_options():
    options = [{"name": "player", "type": 6, "value": "42"}]
    interaction = {"data": {"options": [{"name": "stats", "type": 1, "options": options}]}}
    assert option_value(interaction, "player") == "42"
    assert option_value(interaction, "period") is None
    assert option_value({"data": {"options": [{"name": "stats", "type": 1}]}}, "player") is None


@pytest.mark.parametrize("subcommand", ["stats", "leaderboard", "group"])
def test_every_stats_command_shows_a_servers_own_timezone(stored_guild, table, subcommand):
    put_config(table, stored_guild, "1", last_message_id=1, timezone="Asia/Tokyo")
    interaction = {
        "id": "1577213517625561099",
        "guild_id": stored_guild,
        "member": {"user": {"id": "100000000000000001"}},
        "data": {"name": "wordbot", "options": [{"name": subcommand, "type": 1}]},
    }
    [embed] = dispatch(interaction)["data"]["embeds"]
    assert embed["footer"]["text"].endswith("timezone: Tokyo / Seoul")
