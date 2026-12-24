"""The backfill worker: Discord faked in memory, S3 and DynamoDB faked by moto."""

import json
from datetime import date

import pytest

from wordbot.adapters import discord_rest, secrets
from wordbot.adapters.discord_rest import DiscordError
from wordbot.adapters.store_dynamo import (
    get_config,
    load_summaries,
    opt_out,
    opted_out,
    put_config,
    query_items,
    save_summary,
)
from wordbot.handlers import parser_fn, worker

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
        f"Imported 2 summaries from <#{CHANNEL}> (4 messages read). "
        "New results arrive every hour. Timezone: Toronto / New York (Eastern)."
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


# --- Timezones ---


def run_setup(s3, bucket, table, timezone: str | None = None) -> None:
    """Run the worker, then the parser on every archived file, as the S3 trigger does."""
    worker.handler(EVENT | ({"timezone": timezone} if timezone else {}), None)
    for item in s3.list_objects_v2(Bucket=bucket)["Contents"]:
        parser_fn.process(s3, table, bucket, item["Key"])


def posted(message_id: int, timestamp: str) -> dict:
    return message(message_id, WORDLE, SUMMARY) | {"timestamp": timestamp}


@pytest.fixture
def two_days(discord):
    discord.messages = [
        posted(101, "2026-12-01T17:00:00+00:00"),  # noon in Toronto: the same day in UTC
        posted(102, "2026-12-04T03:00:00+00:00"),  # 10 p.m. on the 3rd in Toronto
    ]
    return discord


def days(table) -> list[date]:
    return [s.game_date for s in load_summaries(table, GUILD)]


def test_the_timezone_is_saved_before_the_first_file(monkeypatch, table, two_days):
    seen = []
    monkeypatch.setattr(
        worker, "put_message", lambda *args: seen.append(get_config(table, GUILD)["timezone"])
    )
    worker.handler(EVENT | {"timezone": "UTC"}, None)
    assert seen == ["UTC", "UTC"]
    assert two_days.replies[0].endswith("Timezone: UTC.")


def test_changing_the_timezone_moves_dates_and_leaves_no_old_days(s3, bucket, table, two_days):
    toronto = [date(2026, 11, 30), date(2026, 12, 2)]
    run_setup(s3, bucket, table)
    assert days(table) == toronto
    rows = len(query_items(table, GUILD))

    run_setup(s3, bucket, table, "UTC")
    assert days(table) == [date(2026, 11, 30), date(2026, 12, 3)]
    assert len(query_items(table, GUILD)) == rows  # no day or result stored twice

    run_setup(s3, bucket, table)  # no timezone: back to Toronto
    assert days(table) == toronto
    assert get_config(table, GUILD)["timezone"] == "America/Toronto"


def test_the_same_timezone_deletes_nothing(monkeypatch, s3, bucket, table, two_days):
    run_setup(s3, bucket, table, "UTC")
    monkeypatch.setattr(worker, "delete_history", lambda *args: pytest.fail("deleted rows"))
    run_setup(s3, bucket, table, "UTC")


def test_a_channel_the_bot_cant_read_keeps_the_old_history(s3, bucket, table, two_days):
    run_setup(s3, bucket, table)
    before = query_items(table, GUILD)
    two_days.denied = 403
    worker.handler(EVENT | {"timezone": "UTC"}, None)
    assert query_items(table, GUILD) == before


def test_stopping_while_deleting_is_fixed_by_running_setup_again(
    monkeypatch, s3, bucket, table, two_days
):
    run_setup(s3, bucket, table)

    def broken(table, guild_id):
        raise RuntimeError("stopped")

    with monkeypatch.context() as patch:
        patch.setattr(worker, "delete_history", broken)
        with pytest.raises(RuntimeError):
            worker.handler(EVENT | {"timezone": "UTC"}, None)

    run_setup(s3, bucket, table, "UTC")
    assert days(table) == [date(2026, 11, 30), date(2026, 12, 3)]


# --- forget-me and remember-me (Phase 5d) -------------------------------------------


def test_forget_deletes_the_players_rows_and_says_how_many(table, discord, fixture_message):
    from wordbot.core.parser import parse_summary

    put_config(table, GUILD, CHANNEL, last_message_id=1)
    save_summary(table, GUILD, parse_summary(fixture_message("2026-12-01_1099.json")))
    opt_out(table, GUILD, "100000000000000001")
    event = {**EVENT, "action": "forget", "user_id": "100000000000000001"}
    assert worker.handler(event, None) == {"outcome": "forgotten", "results": 1}
    assert discord.replies == [
        "Deleted your 1 result from this server, and wordbot won't count your games here. "
        "Run /wordbot remember-me to come back with your history."
    ]
    [summary] = load_summaries(table, GUILD)
    assert "id:100000000000000001" not in {r.player.key for r in summary.results}
    assert set(opted_out(table, GUILD)) == {"100000000000000001"}


def test_a_failed_forget_says_to_run_it_again(monkeypatch, table, discord):
    def broken(*args, **kwargs):
        raise RuntimeError("DynamoDB is down")

    monkeypatch.setattr(worker, "forget_player", broken)
    with pytest.raises(RuntimeError):
        worker.handler({**EVENT, "action": "forget", "user_id": PERSON}, None)
    assert "forget-me again" in discord.replies[0]


def test_remember_reimports_and_welcomes_the_player_back(table, discord):
    discord.messages = [message(101, WORDLE, SUMMARY)]
    result = worker.handler({**EVENT, "reason": "remember"}, None)
    assert result["summaries"] == 1
    assert discord.replies == [
        f"Welcome back: re-imported 1 summaries from <#{CHANNEL}>. "
        "Your results show in /wordbot stats within a minute."
    ]
