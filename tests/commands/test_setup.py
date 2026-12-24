"""/wordbot setup: who may run it, what it starts, and what it replies."""

import pytest

from wordbot.commands import EPHEMERAL, dispatch, setup

GUILD = "123456789012345678"
CHANNEL = "223456789012345678"
APP = "1211781489931452447"


def setup_interaction(
    permissions: str | None = "32", channel: str | None = CHANNEL, timezone: str | None = None
) -> dict:
    options = [{"name": "channel", "type": 7, "value": channel}] if channel else []
    if timezone:
        options.append({"name": "timezone", "type": 3, "value": timezone})
    interaction = {
        "id": "1577213517625561099",
        "type": 2,
        "application_id": APP,
        "token": "interaction-token",
        "guild_id": GUILD,
        "data": {
            "name": "wordbot",
            "type": 1,
            "options": [{"name": "setup", "type": 1, "options": options}],
        },
    }
    if permissions is not None:
        interaction["member"] = {"permissions": permissions}
    return interaction


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(setup, "start_worker", calls.append)
    return calls


@pytest.mark.parametrize("permissions", ["32", "8", str((1 << 5) | (1 << 10))])
def test_manage_server_or_administrator_starts_the_worker(started, permissions):
    reply = dispatch(setup_interaction(permissions))
    assert started == [
        {
            "guild_id": GUILD,
            "channel_id": CHANNEL,
            "timezone": "America/Toronto",
            "application_id": APP,
            "interaction_token": "interaction-token",
        }
    ]
    assert reply["data"]["content"].startswith(f"Importing <#{CHANNEL}> history")


def test_the_chosen_timezone_goes_to_the_worker_and_into_the_reply(started):
    reply = dispatch(setup_interaction(timezone="Europe/London"))
    assert [payload["timezone"] for payload in started] == ["Europe/London"]
    assert reply["data"]["content"].endswith("Timezone: London / Dublin / Lisbon.")


def test_leaving_the_timezone_out_means_toronto(started):
    reply = dispatch(setup_interaction())
    assert reply["data"]["content"].endswith("Timezone: Toronto / New York (Eastern).")


def test_the_reply_is_private(started):
    assert dispatch(setup_interaction())["data"]["flags"] == EPHEMERAL


@pytest.mark.parametrize("permissions", ["0", "1024", None])
def test_everyone_else_is_refused(started, permissions):
    reply = dispatch(setup_interaction(permissions))
    assert reply["data"]["content"] == "Only people with Manage Server can run setup."
    assert started == []


def test_a_direct_message_is_refused(started):
    interaction = setup_interaction()
    del interaction["guild_id"]
    assert "server" in dispatch(interaction)["data"]["content"]
    assert started == []


def test_a_missing_channel_asks_for_one(started):
    assert "channel" in dispatch(setup_interaction(channel=None))["data"]["content"]
    assert started == []


def test_a_worker_that_cant_be_started_gets_a_clear_reply(monkeypatch, capsys):
    def fail(payload):
        raise RuntimeError("AccessDenied")

    monkeypatch.setattr(setup, "start_worker", fail)
    reply = dispatch(setup_interaction())
    assert "couldn't start the import" in reply["data"]["content"]
    assert "interaction-token" not in capsys.readouterr().out


def test_start_worker_invokes_the_worker_asynchronously(monkeypatch, aws):
    sent = {}

    class FakeLambda:
        def invoke(self, **kwargs):
            sent.update(kwargs)

    import boto3

    monkeypatch.setattr(boto3, "client", lambda service: FakeLambda())
    monkeypatch.setenv("WORKER_FUNCTION_NAME", "Wordbot-Worker")
    setup.start_worker({"guild_id": GUILD})
    assert sent["FunctionName"] == "Wordbot-Worker"
    assert sent["InvocationType"] == "Event"
    assert b'"guild_id"' in sent["Payload"]
