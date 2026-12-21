"""The collector Lambda: Discord faked in memory, S3 and DynamoDB faked by moto."""

import json

import pytest

from wordbot.adapters import discord_rest, secrets
from wordbot.adapters.discord_rest import DiscordError
from wordbot.adapters.store_dynamo import get_config, put_config
from wordbot.handlers import collector

WORDLE = "1211781489931452447"
PERSON = "100000000000000001"
GUILD = "123456789012345678"
CHANNEL = "223456789012345678"
OTHER_GUILD = "323456789012345678"
OTHER_CHANNEL = "423456789012345678"


def message(message_id: int, author: str) -> dict:
    return {
        "id": str(message_id),
        "timestamp": "2026-12-01T06:43:25+00:00",
        "author": {"id": author},
        "content": "hi",
    }


class FakeChannels:
    """Each channel's messages; answers get_messages(after=...) like Discord does."""

    def __init__(self):
        self.channels: dict[str, list[dict]] = {}
        self.denied: dict[str, int] = {}  # channel -> HTTP status to fail with
        self.calls = 0

    def get_messages(self, token, channel_id, *, before=None, after=None, limit=100):
        self.calls += 1
        if channel_id in self.denied:
            raise DiscordError(self.denied[channel_id])
        newer = [m for m in self.channels.get(channel_id, []) if int(m["id"]) > int(after)]
        return sorted(newer, key=lambda m: int(m["id"]))[:limit]


@pytest.fixture
def discord(monkeypatch):
    fake = FakeChannels()
    monkeypatch.setattr(discord_rest, "get_messages", fake.get_messages)
    return fake


@pytest.fixture(autouse=True)
def environment(monkeypatch, bucket):
    monkeypatch.setenv("TABLE_NAME", "wordbot")
    monkeypatch.setenv("BUCKET_NAME", bucket)
    monkeypatch.setenv("WORDLE_APP_ID", WORDLE)
    monkeypatch.setattr(secrets, "bot_token", FakeToken())
    collector.aws.cache_clear()
    yield
    collector.aws.cache_clear()


class FakeToken:
    def __init__(self):
        self.cleared = False

    def __call__(self):
        return "token"

    def cache_clear(self):
        self.cleared = True


def archived(s3, bucket) -> list[str]:
    reply = s3.list_objects_v2(Bucket=bucket)
    return sorted(obj["Key"].rsplit("/", 1)[1] for obj in reply.get("Contents", []))


def test_only_the_wordle_apps_messages_are_archived(table, s3, bucket, discord):
    put_config(table, GUILD, CHANNEL, last_message_id=100)
    discord.channels[CHANNEL] = [message(101, WORDLE), message(102, PERSON), message(103, WORDLE)]

    assert collector.handler({}, None) == {"servers": 1, "saved": 2}
    assert archived(s3, bucket) == ["101.json", "103.json"]


def test_last_message_id_moves_to_the_newest_message_of_any_author(table, discord):
    put_config(table, GUILD, CHANNEL, last_message_id=100)
    discord.channels[CHANNEL] = [message(101, WORDLE), message(105, PERSON)]
    collector.handler({}, None)
    assert get_config(table, GUILD)["last_message_id"] == 105


def test_a_second_run_archives_nothing_new(table, s3, bucket, discord):
    put_config(table, GUILD, CHANNEL, last_message_id=100)
    discord.channels[CHANNEL] = [message(101, WORDLE)]
    collector.handler({}, None)
    assert collector.handler({}, None) == {"servers": 1, "saved": 0}
    assert archived(s3, bucket) == ["101.json"]


def test_older_messages_are_left_alone(table, s3, bucket, discord):
    put_config(table, GUILD, CHANNEL, last_message_id=100)
    discord.channels[CHANNEL] = [message(99, WORDLE), message(101, WORDLE)]
    collector.handler({}, None)
    assert archived(s3, bucket) == ["101.json"]


def test_pages_until_caught_up(table, s3, bucket, discord):
    put_config(table, GUILD, CHANNEL, last_message_id=1000)
    discord.channels[CHANNEL] = [message(1001 + i, WORDLE) for i in range(250)]
    assert collector.handler({}, None)["saved"] == 250
    assert discord.calls == 3  # 100 + 100 + 50
    assert get_config(table, GUILD)["last_message_id"] == 1250


def test_every_registered_server_is_collected(table, s3, bucket, discord):
    put_config(table, GUILD, CHANNEL, last_message_id=100)
    put_config(table, OTHER_GUILD, OTHER_CHANNEL, last_message_id=100)
    discord.channels[CHANNEL] = [message(101, WORDLE)]
    discord.channels[OTHER_CHANNEL] = [message(102, WORDLE)]
    assert collector.handler({}, None) == {"servers": 2, "saved": 2}


def test_a_server_the_bot_cant_read_doesnt_stop_the_others(table, s3, bucket, discord, capsys):
    put_config(table, GUILD, CHANNEL, last_message_id=100)
    put_config(table, OTHER_GUILD, OTHER_CHANNEL, last_message_id=100)
    discord.denied[CHANNEL] = 403
    discord.channels[OTHER_CHANNEL] = [message(102, WORDLE)]

    assert collector.handler({}, None) == {"servers": 1, "saved": 1}
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert {"outcome": "no_access", "guild_id": GUILD, "status": 403}.items() <= lines[0].items()


def test_a_bad_token_fails_the_run_and_is_read_again_next_time(table, discord):
    put_config(table, GUILD, CHANNEL, last_message_id=100)
    discord.denied[CHANNEL] = 401
    with pytest.raises(RuntimeError):
        collector.handler({}, None)
    assert secrets.bot_token.cleared


def test_no_servers_means_nothing_to_do(table, discord):
    assert collector.handler({}, None) == {"servers": 0, "saved": 0}
    assert discord.calls == 0
