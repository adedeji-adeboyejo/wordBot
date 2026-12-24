"""/wordbot leaderboard, on the real summaries stored through the Phase 3 code."""

import pytest

from wordbot.adapters.store_dynamo import load_summaries, put_config
from wordbot.commands import EPHEMERAL, dispatch
from wordbot.commands.render import leaderboard_embed
from wordbot.core.analytics import average_leaderboard, prepare


def leaderboard_interaction(guild_id: str | None, period: str | None = None) -> dict:
    subcommand = {"name": "leaderboard", "type": 1}
    if period:
        subcommand["options"] = [{"name": "period", "type": 3, "value": period}]
    interaction = {
        "id": "1577213517625561099",
        "type": 2,
        "data": {"name": "wordbot", "type": 1, "options": [subcommand]},
    }
    if guild_id:
        interaction |= {"guild_id": guild_id, "member": {"user": {"id": "1"}}}
    return interaction


@pytest.mark.parametrize("period", ["week", "month", "all"])
def test_the_board_matches_average_leaderboard(stored_guild, table, period):
    summaries = prepare(load_summaries(table, stored_guild))
    data = dispatch(leaderboard_interaction(stored_guild, period))["data"]
    assert data["embeds"] == [leaderboard_embed(average_leaderboard(summaries, period))]
    assert "flags" not in data  # the whole channel sees it


def test_this_week_is_the_default(stored_guild):
    default = dispatch(leaderboard_interaction(stored_guild))
    assert default == dispatch(leaderboard_interaction(stored_guild, "week"))
    assert default["data"]["embeds"][0]["title"] == "Average leaderboard · this week"


def test_a_board_checked_by_hand(stored_guild):
    # The latest game day, 30 Nov 2026, is a Monday, so the week is that one day
    [embed] = dispatch(leaderboard_interaction(stored_guild))["data"]["embeds"]
    lines = embed["description"].splitlines()
    table = lines[lines.index("```") + 1 : lines.index("```", 1)]
    assert table[0] == " #  Player        Avg guesses  Games  Solved"
    assert table[1] == " 1  player1              3.00      1    100%"
    assert [line.split()[0] for line in table[1:]] == [
        "1", "1", "3", "4", "4", "4", "7", "7", "9",
    ]  # fmt: skip
    assert table[-1] == " 9  player17             7.00      1      0%"
    assert embed["footer"]["text"] == (
        "Mon 30 Nov 2026 · 1 game to rank · a fail counts as 7 guesses"
    )


def test_the_number_of_rows_read_is_reported(stored_guild):
    fields = {}
    dispatch(leaderboard_interaction(stored_guild), log_fields=fields)
    assert fields == {"items": 24}


def test_a_server_with_no_summaries_yet_gets_an_empty_board(stored_guild, table):
    put_config(table, "777", "1", last_message_id=1)
    [embed] = dispatch(leaderboard_interaction("777"))["data"]["embeds"]
    assert embed["description"] == "Nobody has enough games yet this week."


@pytest.mark.parametrize("guild_id", ["999", None])
def test_not_set_up_and_direct_messages_get_a_private_reply(stored_guild, guild_id):
    data = dispatch(leaderboard_interaction(guild_id))["data"]
    assert "server" in data["content"] or "isn't set up" in data["content"]
    assert data["flags"] == EPHEMERAL
