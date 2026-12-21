"""Lambda entry point, run every hour by EventBridge: archive new Wordle messages to S3.

For each registered server: fetch the channel's messages newer than last_message_id,
save the Wordle app's to S3 (where the parser Lambda takes over), then move
last_message_id to the newest message seen, from any author, so no page is read twice.

A server the bot can't read (403, 404) is logged and skipped; the others carry on.
Any other failure is logged, and the run raises at the end so Lambda's Errors metric
counts it. Logs carry IDs and counts only.
"""

from __future__ import annotations

import json
import os
from functools import cache

import boto3

from wordbot.adapters import discord_rest, secrets
from wordbot.adapters.archive_s3 import put_message
from wordbot.adapters.discord_rest import PAGE_SIZE, DiscordError
from wordbot.adapters.store_dynamo import advance_last_message_id, guild_id_of, registered_guilds

MAX_PAGES_PER_RUN = 50  # 5,000 messages; anything beyond waits for the next hour


def log(**fields) -> None:
    print(json.dumps({"source": "collector", **fields}))  # print -> CloudWatch Logs


@cache
def aws():
    """(S3 client, DynamoDB table), made once per cold start."""
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return boto3.client("s3"), table


def collect_guild(token: str, s3, bucket: str, table, config: dict, wordle_app_id: str) -> dict:
    """Archive one server's new Wordle messages. Returns counts for the log."""
    guild_id = guild_id_of(config)
    channel_id = config["channel_id"]
    start = int(config["last_message_id"])
    newest = start
    read = saved = 0

    for _ in range(MAX_PAGES_PER_RUN):
        page = discord_rest.get_messages(token, channel_id, after=str(newest))
        for message in page:
            read += 1
            newest = max(newest, int(message["id"]))
            if message.get("author", {}).get("id") == wordle_app_id:
                put_message(s3, bucket, guild_id, channel_id, message)
                saved += 1
        if len(page) < PAGE_SIZE:
            break

    if newest > start:
        advance_last_message_id(table, guild_id, newest)
    return {"guild_id": guild_id, "read": read, "saved": saved}


def handler(event: dict, context) -> dict:
    s3, table = aws()
    bucket = os.environ["BUCKET_NAME"]
    wordle_app_id = os.environ["WORDLE_APP_ID"]
    token = secrets.bot_token()

    servers = saved = 0
    failed: list[str] = []
    for config in registered_guilds(table):
        guild_id = guild_id_of(config)
        if not config.get("channel_id") or "last_message_id" not in config:
            log(level="info", outcome="not_set_up", guild_id=guild_id)
            continue
        try:
            result = collect_guild(token, s3, bucket, table, config, wordle_app_id)
        except DiscordError as error:
            if error.status in (403, 404):
                log(level="warning", outcome="no_access", guild_id=guild_id, status=error.status)
                continue
            if error.status == 401:
                secrets.bot_token.cache_clear()  # read the token again on the next run
            log(level="error", outcome="discord_error", guild_id=guild_id, status=error.status)
            failed.append(guild_id)
            continue
        log(level="info", outcome="collected", **result)
        servers += 1
        saved += result["saved"]

    if failed:
        raise RuntimeError(
            f"Collecting failed for {len(failed)} server(s); see the log lines above"
        )
    return {"servers": servers, "saved": saved}
