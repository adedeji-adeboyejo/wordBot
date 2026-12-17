"""The parser Lambda: archived files become rows (S3 and DynamoDB faked by moto)."""

import json
from datetime import date
from urllib.parse import quote_plus

import pytest

from wordbot.adapters.archive_s3 import put_message
from wordbot.adapters.store_dynamo import guild_pk, load_summaries
from wordbot.core.parser import SummaryParseError
from wordbot.handlers import parser_fn

GUILD = "123456789012345678"
CHANNEL = "223456789012345678"


@pytest.fixture(autouse=True)
def fresh_clients(monkeypatch):
    monkeypatch.setenv("TABLE_NAME", "wordbot")
    parser_fn.aws.cache_clear()  # each test gets clients made inside its own fake AWS
    yield
    parser_fn.aws.cache_clear()


def s3_event(bucket: str, key: str) -> dict:
    """An S3 'object created' event, URL-encoding the key the way S3 does."""
    return {"Records": [{"s3": {"bucket": {"name": bucket}, "object": {"key": quote_plus(key)}}}]}


def archive(s3, bucket, message) -> dict:
    return s3_event(bucket, put_message(s3, bucket, GUILD, CHANNEL, message))


def test_a_summary_becomes_rows(table, s3, bucket, fixture_message):
    event = archive(s3, bucket, fixture_message("2026-12-01_1099.json"))
    assert parser_fn.handler(event, None) == {"outcomes": ["saved"]}

    [summary] = load_summaries(table, GUILD)
    assert summary.game_date == date(2026, 11, 30)
    assert summary.puzzle_number == 1990
    assert summary.group_streak == 108
    assert len(summary.results) == 9


def test_the_same_file_twice_adds_nothing(table, s3, bucket, fixture_message):
    event = archive(s3, bucket, fixture_message("2026-12-01_1099.json"))
    parser_fn.handler(event, None)
    count = table.scan()["Count"]
    parser_fn.handler(event, None)
    assert table.scan()["Count"] == count


def test_was_playing_posts_are_skipped(table, s3, bucket, fixture_message):
    event = archive(s3, bucket, fixture_message("2026-08-15_4909.json"))
    assert parser_fn.handler(event, None) == {"outcomes": ["skipped"]}
    assert table.scan()["Count"] == 0


def test_the_servers_timezone_decides_the_game_day(table, s3, bucket, fixture_message):
    message = fixture_message("2026-12-01_1099.json")
    message["timestamp"] = "2026-12-01T03:00:00+00:00"  # 22:00 on 30 Nov in Toronto
    table.put_item(Item={"PK": guild_pk(GUILD), "SK": "CONFIG", "timezone": "UTC"})
    parser_fn.handler(archive(s3, bucket, message), None)
    [summary] = load_summaries(table, GUILD)
    assert summary.game_date == date(2026, 11, 30)  # in UTC it was already 1 Dec


def test_toronto_is_the_default_timezone(table, s3, bucket, fixture_message):
    message = fixture_message("2026-12-01_1099.json")
    message["timestamp"] = "2026-12-01T03:00:00+00:00"
    parser_fn.handler(archive(s3, bucket, message), None)
    [summary] = load_summaries(table, GUILD)
    assert summary.game_date == date(2026, 11, 29)


def test_an_unreadable_summary_is_logged_and_raised(table, s3, bucket, capsys):
    message = {
        "id": "1577213517625560001",
        "timestamp": "2026-12-01T06:43:25+00:00",
        "content": "**Your group is on a 5 day streak!** Here are yesterday's results:\n"
        "Z/6: <@100000000000000001>",
    }
    with pytest.raises(SummaryParseError):
        parser_fn.handler(archive(s3, bucket, message), None)

    [line] = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert line["outcome"] == "parse_error"
    assert line["message_id"] == "1577213517625560001"
    assert "Z/6" not in json.dumps(line)  # no message text in the logs
    assert table.scan()["Count"] == 0
