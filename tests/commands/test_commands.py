"""The /wordbot command definition and how interactions are routed to subcommands."""

import json
import re
from datetime import UTC, datetime

import pytest

from wordbot import commands
from wordbot.commands import EPHEMERAL, SUBCOMMANDS, dispatch
from wordbot.commands.definitions import COMMANDS
from wordbot.commands.ping import created_at
from wordbot.commands.render import Reply

NAME = re.compile(r"^[-_a-z0-9]{1,32}$")  # Discord's rule for command and option names

# A real-shaped interaction ID: Discord IDs encode the time they were created
INTERACTION_ID = str(((1_765_650_000_000 - 1_420_070_400_000) << 22) + 12345)


def slash(subcommand: str, interaction_id: str = INTERACTION_ID) -> dict:
    return {
        "id": interaction_id,
        "type": 2,
        "guild_id": "999",
        "data": {"name": "wordbot", "type": 1, "options": [{"name": subcommand, "type": 1}]},
    }


def test_every_command_and_option_follows_discords_naming_rules():
    def check(item: dict) -> None:
        assert NAME.match(item["name"]), item["name"]
        assert 1 <= len(item["description"]) <= 100
        for option in item.get("options", []):
            check(option)

    for command in COMMANDS:
        check(command)


def test_wordbot_is_one_command_with_a_subcommand_per_feature():
    assert [c["name"] for c in COMMANDS] == ["wordbot"]
    subcommands = COMMANDS[0]["options"]
    assert [option["name"] for option in subcommands] == [
        "ping",
        "setup",
        "stats",
        "leaderboard",
        "group",
    ]
    assert {option["name"] for option in subcommands} == set(SUBCOMMANDS)
    assert all(option["type"] == 1 for option in subcommands)  # 1 = SUB_COMMAND


def test_setup_asks_for_a_text_channel():
    setup = next(o for o in COMMANDS[0]["options"] if o["name"] == "setup")
    [channel] = setup["options"]
    assert channel["name"] == "channel"
    assert channel["type"] == 7  # CHANNEL
    assert channel["required"] is True
    assert channel["channel_types"] == [0]  # ordinary text channels


def test_stats_takes_an_optional_player():
    stats = next(o for o in COMMANDS[0]["options"] if o["name"] == "stats")
    [player] = stats["options"]
    assert player["name"] == "player"
    assert player["type"] == 6  # USER
    assert player["required"] is False


@pytest.mark.parametrize("name", ["leaderboard", "group"])
def test_leaderboard_and_group_take_an_optional_period(name):
    subcommand = next(o for o in COMMANDS[0]["options"] if o["name"] == name)
    [period] = subcommand["options"]
    assert period["name"] == "period"
    assert period["type"] == 3  # STRING
    assert period["required"] is False
    assert [(c["name"], c["value"]) for c in period["choices"]] == [
        ("This week", "week"),
        ("This month", "month"),
        ("All time", "all"),
    ]


def test_the_interaction_id_tells_us_when_discord_created_it():
    assert created_at(INTERACTION_ID) == datetime.fromtimestamp(1_765_650_000, UTC)


def test_ping_replies_privately_with_how_long_it_took():
    now = datetime.fromtimestamp(1_765_650_000.142, UTC)
    response = dispatch(slash("ping"), now=now)

    assert response["type"] == 4  # CHANNEL_MESSAGE_WITH_SOURCE: reply with a message
    assert response["data"]["flags"] == EPHEMERAL  # only the person who asked sees it
    assert "142 ms" in response["data"]["content"]


def test_an_unknown_subcommand_gets_a_polite_private_reply():
    response = dispatch(slash("nonsense"))
    assert response["type"] == 4
    assert response["data"]["flags"] == EPHEMERAL
    assert "isn't ready yet" in response["data"]["content"]


def test_an_unknown_top_level_command_is_handled_too():
    interaction = {"id": INTERACTION_ID, "type": 2, "data": {"name": "other", "type": 1}}
    assert dispatch(interaction)["data"]["flags"] == EPHEMERAL


@pytest.mark.parametrize(
    "reply",
    [
        "@everyone",
        Reply("@everyone"),
        Reply(embed={"title": "@everyone"}),
        Reply("x", private=True),
    ],
)
def test_no_reply_can_ping_anyone(monkeypatch, reply):
    monkeypatch.setitem(commands.SUBCOMMANDS, "stats", lambda interaction, now: reply)
    assert dispatch(slash("stats"))["data"]["allowed_mentions"] == {"parse": []}


def test_an_embed_reply_is_public_and_has_no_text(monkeypatch):
    embed = {"title": "A card"}
    monkeypatch.setitem(commands.SUBCOMMANDS, "stats", lambda interaction, now: Reply(embed=embed))
    data = dispatch(slash("stats"))["data"]
    assert data["embeds"] == [embed]
    assert "flags" not in data
    assert "content" not in data


def test_an_error_is_logged_and_answered_privately(monkeypatch, capsys):
    def broken(interaction, now):
        raise KeyError("position")

    monkeypatch.setitem(commands.SUBCOMMANDS, "stats", broken)
    data = dispatch(slash("stats") | {"token": "interaction-token"})["data"]
    assert data["content"] == "Something went wrong; it's been logged."
    assert data["flags"] == EPHEMERAL

    output = capsys.readouterr().out
    line = json.loads(output)
    assert line["level"] == "error"
    assert line["command"] == "wordbot stats"
    assert line["error"] == "KeyError"
    assert "interaction-token" not in output
