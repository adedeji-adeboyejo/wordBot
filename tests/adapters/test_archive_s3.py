"""The S3 archive's key layout, and saving and reading messages (S3 faked by moto)."""

import pytest

from wordbot.adapters.archive_s3 import get_message, ids_from_key, key_for, put_message

GUILD = "123456789012345678"
CHANNEL = "223456789012345678"


def message(timestamp: str, message_id: str = "1577213517625561099") -> dict:
    return {"id": message_id, "timestamp": timestamp, "content": "hello ✨"}


def test_key_layout():
    key = key_for(GUILD, CHANNEL, message("2026-12-01T06:43:25.812000+00:00"))
    assert key == (f"raw/guild={GUILD}/channel={CHANNEL}/date=2026-12-01/1577213517625561099.json")


def test_the_date_is_the_posting_day_in_utc():
    # 22:30 on 30 Nov in Toronto is already 1 Dec in UTC
    key = key_for(GUILD, CHANNEL, message("2026-11-30T22:30:00-05:00"))
    assert "/date=2026-12-01/" in key


def test_ids_come_back_out_of_the_key():
    key = key_for(GUILD, CHANNEL, message("2026-12-01T06:43:25+00:00"))
    assert ids_from_key(key) == (GUILD, CHANNEL)


@pytest.mark.parametrize(
    "key",
    [
        "raw/guild=1/channel=2/1577213517625561099.json",  # no date folder
        "other/guild=1/channel=2/date=2026-12-01/1.json",  # wrong prefix
        "raw/guild=1/channel=2/date=2026-12-01/1.txt",  # not JSON
    ],
)
def test_other_keys_are_refused(key):
    with pytest.raises(ValueError):
        ids_from_key(key)


def test_put_then_get_returns_the_same_message(s3, bucket):
    original = message("2026-12-01T06:43:25+00:00")
    key = put_message(s3, bucket, GUILD, CHANNEL, original)
    assert get_message(s3, bucket, key) == original


def test_saving_twice_keeps_one_file(s3, bucket):
    original = message("2026-12-01T06:43:25+00:00")
    put_message(s3, bucket, GUILD, CHANNEL, original)
    put_message(s3, bucket, GUILD, CHANNEL, original)
    assert s3.list_objects_v2(Bucket=bucket)["KeyCount"] == 1
