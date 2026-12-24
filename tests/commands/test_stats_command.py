"""/wordbot stats, on the real summaries stored through the Phase 3 code."""

import pytest

from wordbot.adapters.store_dynamo import load_summaries
from wordbot.commands import EPHEMERAL, dispatch
from wordbot.commands.render import player_embed
from wordbot.core.analytics import period_bounds, player_stats, prepare

PLAYER_1 = "100000000000000001"
PLAYER_5 = "100000000000000005"
STRANGER = "100000000000000099"


def stats_interaction(guild_id: str | None, caller: str, player: str | None = None) -> dict:
    subcommand = {"name": "stats", "type": 1}
    if player:
        subcommand["options"] = [{"name": "player", "type": 6, "value": player}]
    interaction = {
        "id": "1577213517625561099",
        "type": 2,
        "data": {"name": "wordbot", "type": 1, "options": [subcommand]},
    }
    if guild_id:
        interaction |= {"guild_id": guild_id, "member": {"user": {"id": caller}}}
    else:
        interaction["user"] = {"id": caller}  # how Discord sends a direct message
    return interaction


@pytest.fixture
def expected(stored_guild, table):
    """The card a player should get: the Phase 1 stats on the stored rows."""
    summaries = prepare(load_summaries(table, stored_guild))

    def card(user_id: str) -> dict:
        stats = player_stats(summaries)[f"id:{user_id}"]
        return player_embed(stats, *period_bounds(summaries, "all"))

    return card


@pytest.mark.parametrize("user_id", [PLAYER_1, PLAYER_5])
def test_the_card_matches_player_stats(stored_guild, expected, user_id):
    data = dispatch(stats_interaction(stored_guild, STRANGER, player=user_id))["data"]
    assert data["embeds"] == [expected(user_id)]
    assert "flags" not in data  # the whole channel sees it


def test_a_card_counted_by_hand(stored_guild):
    # player5: 4 (crown), 5 (crown, shown as plain @player5), 3 (crown), 5
    data = dispatch(stats_interaction(stored_guild, PLAYER_5))["data"]
    [embed] = data["embeds"]
    fields = {f["name"]: f["value"] for f in embed["fields"]}
    assert embed["title"] == "player5's Wordle stats"
    assert fields["Games"] == "4"
    assert fields["Solved"] == "4 (100%)"
    assert fields["Average guesses"] == "4.25"
    assert fields["Crowns (wins)"] == "3/4"
    assert embed["footer"]["text"].startswith("All time · Sun 16 Aug to Mon 30 Nov 2026")


def test_the_caller_is_the_default_player(stored_guild, expected):
    data = dispatch(stats_interaction(stored_guild, PLAYER_1))["data"]
    assert data["embeds"] == [expected(PLAYER_1)]


def test_the_number_of_rows_read_is_reported(stored_guild):
    fields = {}
    dispatch(stats_interaction(stored_guild, PLAYER_1), log_fields=fields)
    assert fields == {"items": 1 + 4 + 5 + 3 + 2 + 9}  # config, days, then each day's results


def test_a_player_with_no_games_gets_a_private_reply(stored_guild):
    data = dispatch(stats_interaction(stored_guild, PLAYER_1, player=STRANGER))["data"]
    assert data["content"] == "No Wordle results for that player yet."
    assert data["flags"] == EPHEMERAL


def test_a_server_that_isnt_set_up_gets_a_private_reply(stored_guild):
    data = dispatch(stats_interaction("999", PLAYER_1))["data"]
    assert data["content"].startswith("wordbot isn't set up here yet.")
    assert "/wordbot setup channel:#wordle" in data["content"]
    assert data["flags"] == EPHEMERAL


def test_a_direct_message_gets_a_private_reply(stored_guild):
    data = dispatch(stats_interaction(None, PLAYER_1))["data"]
    assert "server" in data["content"]
    assert data["flags"] == EPHEMERAL
