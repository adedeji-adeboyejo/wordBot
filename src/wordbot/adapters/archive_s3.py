"""The S3 archive of raw Discord messages: one JSON file per message, exactly as Discord sent it.

    raw/guild=<guild_id>/channel=<channel_id>/date=<YYYY-MM-DD>/<message_id>.json

The date is the day the message was posted, in UTC. Naming files by message ID means
saving a message twice just writes the same file again. The key=value folder names
let Amazon Athena query the archive later without moving it.

Functions take a boto3 S3 client, so tests can pass one that moto fakes.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

PREFIX = "raw/"

KEY = re.compile(
    r"^raw/guild=(?P<guild_id>\d+)/channel=(?P<channel_id>\d+)"
    r"/date=\d{4}-\d{2}-\d{2}/(?P<message_id>\d+)\.json$"
)


def key_for(guild_id: str, channel_id: str, message: dict) -> str:
    """Where a message is stored in the archive."""
    posted = datetime.fromisoformat(message["timestamp"]).astimezone(UTC).date()
    return (
        f"{PREFIX}guild={guild_id}/channel={channel_id}"
        f"/date={posted.isoformat()}/{message['id']}.json"
    )


def ids_from_key(key: str) -> tuple[str, str]:
    """(guild_id, channel_id) read back out of an archive key."""
    match = KEY.match(key)
    if not match:
        raise ValueError(f"Not an archive key: {key!r}")
    return match.group("guild_id"), match.group("channel_id")


def put_message(s3, bucket: str, guild_id: str, channel_id: str, message: dict) -> str:
    """Save one message to the archive. Returns its key."""
    key = key_for(guild_id, channel_id, message)
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(message, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )
    return key


def get_message(s3, bucket: str, key: str) -> dict:
    """Read one message back from the archive."""
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    return json.loads(body)
