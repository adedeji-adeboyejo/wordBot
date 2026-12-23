"""Shared test fixtures. AWS is faked with moto, so these run with no account and offline.

    def test_something(table, bucket, s3): ...

`table` is a fake DynamoDB table shaped like the real one in infra/wordbot_stack.py;
`bucket` is the name of a fake S3 bucket and `s3` a client for it.
"""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "summaries"


@pytest.fixture
def aws(monkeypatch):
    """Fake AWS for the length of one test."""
    moto = pytest.importorskip("moto")
    for name, value in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": "ca-central-1",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)  # never touch a real account
    with moto.mock_aws():
        yield


@pytest.fixture
def table(aws):
    import boto3

    from wordbot.adapters.store_dynamo import REGISTERED_INDEX

    dynamodb = boto3.resource("dynamodb")
    return dynamodb.create_table(
        TableName="wordbot",
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
            {"AttributeName": "registered", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": REGISTERED_INDEX,
                "KeySchema": [{"AttributeName": "registered", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )


@pytest.fixture
def s3(aws):
    import boto3

    return boto3.client("s3")


@pytest.fixture
def bucket(s3):
    name = "wordbot-archive-test"
    s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": "ca-central-1"})
    return name


@pytest.fixture
def fixture_message():
    """A real (redacted) Wordle summary message, by fixture file name."""

    def load(name: str) -> dict:
        return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    return load


@pytest.fixture
def stored_guild(table, fixture_message, monkeypatch):
    """The ID of a set-up server with every real summary stored through the Phase 3 code.

    The stats commands read it through their own connection, as they do in Lambda.
    """
    from wordbot.adapters.store_dynamo import put_config, save_summary
    from wordbot.commands import server
    from wordbot.core.parser import parse_summary

    guild_id = "123456789012345678"
    monkeypatch.setenv("TABLE_NAME", table.name)
    server.get_table.cache_clear()  # connect to this test's fake table
    put_config(table, guild_id, "223456789012345678", last_message_id=1, backfill_done=True)
    for path in FIXTURES.glob("*.json"):
        summary = parse_summary(fixture_message(path.name))
        if summary is not None:  # a "was playing" post isn't a summary
            save_summary(table, guild_id, summary)
    yield guild_id
    server.get_table.cache_clear()
