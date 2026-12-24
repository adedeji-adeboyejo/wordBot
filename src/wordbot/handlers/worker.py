"""Lambda entry point started by /wordbot setup: import a channel's whole Wordle history.

/wordbot remember-me starts the same import, with reason "remember", to bring back a
player's history. /wordbot forget-me starts it with action "forget" instead: delete one
player's rows in one server (see forget_player), which can take longer than Discord's
3 seconds.

The event carries the server, the channel, its timezone, and the interaction's application ID and
token, which let the worker edit setup's "Importing…" reply when it's done.

1. Read the channel's newest message. If the bot can't (403, 404), edit the reply to
   say which permission is missing, and stop.
2. If the server's timezone is changing, delete its day and result rows, since their
   dates were worked out in the old one. Deleting comes before the new config row, so if
   the worker stops in between, running setup again still sees the change and clears them.
3. Write the server's config row, with the timezone the parser will use, and with
   last_message_id = that newest message, so the hourly collector reads on from there.
4. Page back through the channel 100 messages at a time, saving the Wordle app's to S3
   (the parser Lambda turns them into rows) and recording the cursor after each page.
5. Mark the backfill done and edit the reply with how many summaries it found.

Saving is idempotent, so running setup again re-imports without duplicates. The
interaction token is never logged.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from functools import cache

import boto3

from wordbot.adapters import discord_rest, secrets
from wordbot.adapters.archive_s3 import put_message
from wordbot.adapters.discord_rest import PAGE_SIZE, DiscordError
from wordbot.adapters.store_dynamo import (
    DEFAULT_TIMEZONE,
    delete_history,
    forget_player,
    get_config,
    mark_backfill_done,
    put_config,
    set_backfill_cursor,
)
from wordbot.commands.definitions import timezone_label
from wordbot.core.parser import is_summary
from wordbot.core.snowflakes import snowflake_at

NO_ACCESS = (
    "I can't read <#{channel}>. Give wordbot's role **View Channel** and "
    "**Read Message History** in that channel, then run setup again."
)
DONE = (
    "Imported {summaries} summaries from <#{channel}> ({read:,} messages read). "
    "New results arrive every hour. Timezone: {timezone}."
)
STOPPED = "The import of <#{channel}> stopped partway. Run setup again to finish it."
REMEMBERED = (
    "Welcome back: re-imported {summaries} summaries from <#{channel}>. "
    "Your results show in /wordbot stats within a minute."
)
FORGOTTEN = (
    "Deleted your {results} from this server, and wordbot won't count your games here. "
    "Run /wordbot remember-me to come back with your history."
)
FORGET_STOPPED = "Deleting your results stopped partway. Run /wordbot forget-me again to finish."


def plural(n: int, thing: str) -> str:
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"


def forget(event: dict, table) -> dict:
    """Delete one player's rows in one server, then edit forget-me's reply."""
    guild_id = event["guild_id"]
    try:
        deleted = forget_player(table, guild_id, event["user_id"])
    except Exception:
        log(level="error", outcome="forget_stopped", guild_id=guild_id)
        reply(event, FORGET_STOPPED)
        raise
    reply(event, FORGOTTEN.format(results=plural(deleted, "result")))
    return {"outcome": "forgotten", "results": deleted}


def log(**fields) -> None:
    print(json.dumps({"source": "worker", **fields}))  # print -> CloudWatch Logs


@cache
def aws():
    """(S3 client, DynamoDB table), made once per cold start."""
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return boto3.client("s3"), table


def reply(event: dict, content: str) -> None:
    """Edit setup's reply. A failure (for example after 15 minutes) is logged, not raised."""
    try:
        discord_rest.edit_original_reply(
            event["application_id"], event["interaction_token"], content
        )
    except DiscordError as error:
        log(level="warning", outcome="reply_not_edited", status=error.status)


def backfill(token, s3, bucket, table, guild_id, channel_id, timezone, wordle_app_id) -> dict:
    """Import one channel. Returns counts, or {"outcome": "no_access"}."""
    try:
        newest = discord_rest.newest_message_id(token, channel_id)
    except DiscordError as error:
        if error.status in (403, 404):
            return {"outcome": "no_access", "status": error.status}
        raise

    start = int(newest) if newest else snowflake_at(datetime.now(UTC))
    old = get_config(table, guild_id)
    if old and (old.get("timezone") or DEFAULT_TIMEZONE) != timezone:
        deleted = delete_history(table, guild_id)
        log(level="info", outcome="timezone_changed", guild_id=guild_id, rows_deleted=deleted)
    put_config(table, guild_id, channel_id, last_message_id=start, timezone=timezone)

    read = saved = summaries = 0
    before = None
    while True:
        page = discord_rest.get_messages(token, channel_id, before=before)
        for message in page:
            read += 1
            if message.get("author", {}).get("id") == wordle_app_id:
                put_message(s3, bucket, guild_id, channel_id, message)
                saved += 1
                summaries += is_summary(message.get("content") or "")
        if len(page) < PAGE_SIZE:
            break
        before = page[0]["id"]  # pages are sorted oldest first
        set_backfill_cursor(table, guild_id, int(before))

    mark_backfill_done(table, guild_id)
    return {"outcome": "done", "read": read, "saved": saved, "summaries": summaries}


def handler(event: dict, context) -> dict:
    s3, table = aws()
    if event.get("action") == "forget":
        return forget(event, table)
    guild_id, channel_id = event["guild_id"], event["channel_id"]
    timezone = event.get("timezone") or DEFAULT_TIMEZONE
    try:
        result = backfill(
            secrets.bot_token(),
            s3,
            os.environ["BUCKET_NAME"],
            table,
            guild_id,
            channel_id,
            timezone,
            os.environ["WORDLE_APP_ID"],
        )
    except Exception:
        log(level="error", outcome="stopped", guild_id=guild_id, channel_id=channel_id)
        reply(event, STOPPED.format(channel=channel_id))
        raise

    log(level="info", guild_id=guild_id, channel_id=channel_id, **result)
    if result["outcome"] == "no_access":
        reply(event, NO_ACCESS.format(channel=channel_id))
    elif event.get("reason") == "remember":
        reply(event, REMEMBERED.format(channel=channel_id, **result))
    else:
        reply(event, DONE.format(channel=channel_id, timezone=timezone_label(timezone), **result))
    return result
