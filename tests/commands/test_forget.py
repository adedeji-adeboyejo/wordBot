"""/wordbot forget-me and remember-me: what they write, what they start, what they reply."""

import pytest

from wordbot.adapters.store_dynamo import get_config, opted_out
from wordbot.commands import EPHEMERAL, dispatch, forget

CALLER = "100000000000000001"
APP = "1211781489931452447"


def interaction(name: str, guild_id: str | None) -> dict:
    found = {
        "id": "1577213517625561099",
        "type": 2,
        "application_id": APP,
        "token": "interaction-token",
        "member": {"user": {"id": CALLER}, "permissions": "0"},
        "data": {"name": "wordbot", "type": 1, "options": [{"name": name, "type": 1}]},
    }
    if guild_id:
        found["guild_id"] = guild_id
    return found


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(forget, "start_worker", calls.append)
    return calls


def test_forget_me_opts_out_at_once_and_starts_the_deleting(stored_guild, table, started):
    data = dispatch(interaction("forget-me", stored_guild))["data"]
    assert data["content"] == forget.FORGETTING
    assert data["flags"] == EPHEMERAL
    assert set(opted_out(table, stored_guild)) == {CALLER}
    assert started == [
        {
            "guild_id": stored_guild,
            "application_id": APP,
            "interaction_token": "interaction-token",
            "action": "forget",
            "user_id": CALLER,
        }
    ]


def test_forget_me_still_opts_out_if_the_worker_cant_start(stored_guild, table, monkeypatch):
    def broken(payload):
        raise RuntimeError("Lambda is down")

    monkeypatch.setattr(forget, "start_worker", broken)
    data = dispatch(interaction("forget-me", stored_guild))["data"]
    assert data["content"] == forget.FORGET_NOT_STARTED
    assert set(opted_out(table, stored_guild)) == {CALLER}


def test_remember_me_without_forget_me_does_nothing(stored_guild, started):
    data = dispatch(interaction("remember-me", stored_guild))["data"]
    assert data["content"] == forget.ALREADY_COUNTED
    assert data["flags"] == EPHEMERAL
    assert started == []  # can't be used to start imports over and over


def test_remember_me_opts_back_in_and_reimports_the_channel(stored_guild, table, started):
    dispatch(interaction("forget-me", stored_guild))
    started.clear()
    data = dispatch(interaction("remember-me", stored_guild))["data"]
    config = get_config(table, stored_guild)
    assert data["content"] == forget.REMEMBERING.format(channel=config["channel_id"])
    assert opted_out(table, stored_guild) == {}
    assert started == [
        {
            "guild_id": stored_guild,
            "application_id": APP,
            "interaction_token": "interaction-token",
            "channel_id": config["channel_id"],
            "timezone": "America/Toronto",
            "reason": "remember",
        }
    ]


def test_remember_me_in_a_server_not_set_up_just_opts_back_in(stored_guild, table, started):
    other = "888888888888888888"
    dispatch(interaction("forget-me", other))
    started.clear()
    assert dispatch(interaction("remember-me", other))["data"]["content"] == forget.BACK_NOT_SET_UP
    assert started == []
    assert opted_out(table, other) == {}


@pytest.mark.parametrize("name", ["forget-me", "remember-me"])
def test_a_direct_message_gets_a_private_reply(name, started):
    data = dispatch(interaction(name, None))["data"]
    assert "server" in data["content"]
    assert data["flags"] == EPHEMERAL
    assert started == []
