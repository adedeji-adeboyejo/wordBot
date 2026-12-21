"""The backfill worker: Discord faked in memory, S3 and DynamoDB faked by moto."""

import json

import pytest

from wordbot.adapters import discord_rest, secrets
from wordbot.adapters.discord_rest import DiscordError
from wordbot.adapters.store_dynamo import get_config
from wordbot.handlers import worker

WORDLE = "1211781489931452447"
PERSON = "100000000000000001"
GUILD = "123456789012345678"
CHANNEL = "223456789012345678"
SUMMARY = "**Your group is on a 5 day streak!** Here are yesterday's results:\n3/6: <@1>"
EVENT = {
    "guild_id": GUILD,
    "channel_id": CHANNEL,
    "application_id": "1211781489931452447",
    "interaction_token": "interaction-token",
}


def message(message_id: int, author: str, content: str = "playing") -> dict:
    return {
        "id": str(message_id),
        "timestamp": "2026-12-01T06:43:25+00:00",
        "author": {"id": author},
        "content": content,
    }


class FakeDiscord:
    def __init__(self):
        self.messages: list[dict] = []
        self.denied: int | None = None
        self.replies: list[str] = []
        self.reply_fails = False

    def get_messages(self, token, channel_id, *, before=None, after=None, limit=100):
        if self.denied:
            raise DiscordError(self.denied)
        older = [m for m in self.messages if before is None or int(m["id"]) < int(before)]
        return sorted(older, key=lambda m: int(m["id"]))[-limit:]

    def newest_message_id(self, token, channel_id):
        page = self.get_messages(token, channel_id, limit=1)
        return page[-1]["id"] if page else None

    def edit_original_reply(self, application_id, interaction_token, content):
        if self.reply_fails:
            raise DiscordError(404)
        self.replies.append(content)


@pytest.fixture
def discord(monkeypatch):
    fake = FakeDiscord()
    for name in ("get_messages", "newest_message_id", "edit_original_reply"):
        monkeypatch.setattr(discord_rest, name, getattr(fake, name))
    return fake


@pytest.fixture(autouse=True)
def environment(monkeypatch, bucket, table):
    monkeypatch.setenv("TABLE_NAME", "wordbot")
    monkeypatch.setenv("BUCKET_NAME", bucket)
    monkeypatch.setenv("WORDLE_APP_ID", WORDLE)
    monkeypatch.setattr(secrets, "bot_token", lambda: "token")
    worker.aws.cache_clear()
    yield
    worker.aws.cache_clear()


def archived(s3, bucket) -> list[str]:
    reply = s3.list_objects_v2(Bucket=bucket)
    return sorted(obj["Key"].rsplit("/", 1)[1] for obj in reply.get("Contents", []))


def test_a_full_backfill_archives_only_the_wordle_apps_messages(s3, bucket, table, discord):
    discord.messages = [
        message(101, WORDLE, SUMMARY),
        message(102, PERSON),
        message(103, WORDLE),  # a "was playing" post: archived, not counted
        message(104, WORDLE, SUMMARY),
    ]
    result = worker.handler(EVENT, None)

    assert result == {"outcome": "done", "read": 4, "saved": 3, "summaries": 2}
    assert archived(s3, bucket) == ["101.json", "103.json", "104.json"]
    assert discord.replies == [
        f"Imported 2 summaries from <#{CHANNEL}> (4 messages read). New results arrive every hour."
    ]


def test_the_config_row_hands_over_to_the_collector(table, discord):
    discord.messages = [message(101, WORDLE), message(250, PERSON)]
    worker.handler(EVENT, None)
    config = get_config(table, GUILD)
    assert config["channel_id"] == CHANNEL
    assert config["last_message_id"] == 250  # the collector reads forward from here
    assert config["backfill_done"] is True
    assert config["registered"] == "guild"


def test_pages_all_the_way_back(s3, bucket, table, discord):
    discord.messages = [message(1000 + i, WORDLE) for i in range(250)]
    assert worker.handler(EVENT, None)["saved"] == 250
    assert len(archived(s3, bucket)) == 250
    assert get_config(table, GUILD)["backfill_cursor"] == 1050  # oldest of the last full page


def test_running_twice_adds_nothing(s3, bucket, discord):
    discord.messages = [message(101, WORDLE), message(102, WORDLE)]
    worker.handler(EVENT, None)
    worker.handler(EVENT, None)
    assert archived(s3, bucket) == ["101.json", "102.json"]


def test_a_channel_the_bot_cant_read_gets_a_reply_with_the_fix(table, discord):
    discord.denied = 403
    assert worker.handler(EVENT, None)["outcome"] == "no_access"
    assert "Read Message History" in discord.replies[0]
    assert get_config(table, GUILD) is None


def test_an_empty_channel_still_registers_the_server(table, discord):
    assert worker.handler(EVENT, None)["summaries"] == 0
    assert get_config(table, GUILD)["backfill_done"] is True


def test_a_reply_that_cant_be_edited_doesnt_fail_the_import(table, discord):
    discord.messages = [message(101, WORDLE, SUMMARY)]
    discord.reply_fails = True
    assert worker.handler(EVENT, None)["summaries"] == 1


def test_a_failure_partway_says_so_and_fails_the_run(monkeypatch, discord):
    discord.messages = [message(101, WORDLE)]

    def broken(*args, **kwargs):
        raise DiscordError(500)

    monkeypatch.setattr(discord_rest, "get_messages", broken)
    monkeypatch.setattr(discord_rest, "newest_message_id", lambda token, channel: "101")
    with pytest.raises(DiscordError):
        worker.handler(EVENT, None)
    assert "stopped partway" in discord.replies[0]


def test_the_interaction_token_is_never_logged(discord, capsys):
    discord.messages = [message(101, WORDLE, SUMMARY)]
    worker.handler(EVENT, None)
    out = capsys.readouterr().out
    assert "interaction-token" not in out
    assert json.loads(out.splitlines()[-1])["outcome"] == "done"
