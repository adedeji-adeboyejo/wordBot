"""/wordbot group, on the real summaries stored through the Phase 3 code."""

import pytest

from wordbot.adapters.store_dynamo import load_summaries, put_config
from wordbot.commands import EPHEMERAL, dispatch
from wordbot.commands.render import group_embed
from wordbot.core.analytics import crown_leaderboard, group_streak, participation, prepare


def group_interaction(guild_id: str | None, period: str | None = None) -> dict:
    subcommand = {"name": "group", "type": 1}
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


def fields_of(response: dict) -> dict[str, str]:
    [embed] = response["data"]["embeds"]
    return {f["name"]: f["value"] for f in embed["fields"]}


@pytest.mark.parametrize("period", ["week", "month", "all"])
def test_the_reply_matches_the_phase_1_stats(stored_guild, table, period):
    summaries = prepare(load_summaries(table, stored_guild))
    data = dispatch(group_interaction(stored_guild, period))["data"]
    assert data["embeds"] == [
        group_embed(
            group_streak(summaries),
            crown_leaderboard(summaries, period),
            participation(summaries, period),
        )
    ]
    assert "flags" not in data  # the whole channel sees it


def test_this_month_is_the_default(stored_guild):
    default = dispatch(group_interaction(stored_guild))
    assert default == dispatch(group_interaction(stored_guild, "month"))
    assert default["data"]["embeds"][0]["title"] == "Group stats · this month"


def test_all_time_checked_by_hand(stored_guild):
    # The fixtures' streaks are 2, 20, 78 and 108, each rising by the days that passed
    response = dispatch(group_interaction(stored_guild, "all"))
    fields = fields_of(response)
    assert fields["Channel streak (all time)"] == (
        "**108 days** now, 108 days longest\nNo breaks on record"
    )
    assert fields["Crowns (wins)"].splitlines() == [
        "**1.** player5 · 3/4",
        "**2.** player11 · 1/1",
        "**2.** player1 · 1/2",
    ]
    assert fields["Most active"].splitlines()[:2] == ["player2 · 4 games", "player5 · 4 games"]
    assert fields["Players"] == "4.8 a day on average\nBusiest: Mon 30 Nov 2026, 9 players"
    assert response["data"]["embeds"][0]["footer"]["text"] == (
        "All time · Sun 16 Aug to Mon 30 Nov 2026"
    )


def test_the_streak_is_all_time_whatever_the_period(stored_guild):
    streaks = {
        fields_of(dispatch(group_interaction(stored_guild, period)))["Channel streak (all time)"]
        for period in ("week", "month", "all")
    }
    assert len(streaks) == 1


def test_the_number_of_rows_read_is_reported(stored_guild):
    fields = {}
    dispatch(group_interaction(stored_guild), log_fields=fields)
    assert fields == {"items": 24}


def test_a_server_with_no_summaries_yet_gets_a_private_reply(stored_guild, table):
    put_config(table, "777", "1", last_message_id=1)
    data = dispatch(group_interaction("777"))["data"]
    assert data["content"] == "No Wordle results for this server yet."
    assert data["flags"] == EPHEMERAL


@pytest.mark.parametrize(
    ("guild_id", "expected"), [("999", "isn't set up here yet"), (None, "not in a direct message")]
)
def test_not_set_up_and_direct_messages_get_a_private_reply(stored_guild, guild_id, expected):
    data = dispatch(group_interaction(guild_id))["data"]
    assert expected in data["content"]
    assert data["flags"] == EPHEMERAL
