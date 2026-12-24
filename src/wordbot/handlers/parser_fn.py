"""Lambda entry point for new files in the S3 archive: Wordle messages become DynamoDB rows.

S3 calls this once a file lands under raw/. For each file: read it, find its server from
the key and the server's timezone from its config row, run the Phase 1 parser, and save
the summary. "Was playing" posts aren't summaries and are skipped. Players who ran
/wordbot forget-me in that server are left out before saving.

A summary the parser can't read is logged with its message ID and S3 key, then raised,
so Lambda's Errors metric counts it. The file stays in S3 to replay after a fix. Logs
carry IDs and outcomes only: no names, no message text.
"""

from __future__ import annotations

import json
import os
from functools import cache
from urllib.parse import unquote_plus
from zoneinfo import ZoneInfo

import boto3

from wordbot.adapters.archive_s3 import get_message, ids_from_key
from wordbot.adapters.store_dynamo import (
    DEFAULT_TIMEZONE,
    get_config,
    opted_out,
    save_summary,
    without_players,
)
from wordbot.core.parser import SummaryParseError, parse_summary


def log(**fields) -> None:
    print(json.dumps({"source": "parser", **fields}))  # print -> CloudWatch Logs


@cache
def aws():
    """(S3 client, DynamoDB table), made once per cold start."""
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return boto3.client("s3"), table


def timezone_for(table, guild_id: str) -> ZoneInfo:
    config = get_config(table, guild_id) or {}
    return ZoneInfo(config.get("timezone") or DEFAULT_TIMEZONE)


def process(s3, table, bucket: str, key: str) -> str:
    """Parse and save one archived message. Returns 'saved', 'superseded' or 'skipped'."""
    guild_id, _channel_id = ids_from_key(key)
    message = get_message(s3, bucket, key)
    try:
        summary = parse_summary(message, timezone_for(table, guild_id))
    except SummaryParseError:
        log(level="error", outcome="parse_error", message_id=message.get("id"), key=key)
        raise
    if summary is None:
        log(level="info", outcome="skipped", message_id=message.get("id"))
        return "skipped"

    summary = without_players(summary, opted_out(table, guild_id))
    outcome = "saved" if save_summary(table, guild_id, summary) else "superseded"
    log(
        level="info",
        outcome=outcome,
        message_id=summary.message_id,
        guild_id=guild_id,
        game_date=summary.game_date.isoformat(),
        players=len(summary.results),
    )
    return outcome


def handler(event: dict, context) -> dict:
    s3, table = aws()
    outcomes = []
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])  # S3 sends keys URL-encoded
        outcomes.append(process(s3, table, bucket, key))
    return {"outcomes": outcomes}
