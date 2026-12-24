"""wordbot's DynamoDB table: server config, one row per day, one row per player per day.

Everything for a server shares the partition key GUILD#<guild_id>:

    SK = CONFIG                           channel, last message seen, timezone, ...
    SK = DAY#<YYYY-MM-DD>                 the summary: streak, puzzle, display names
    SK = RESULT#<YYYY-MM-DD>#<player_key> one player's score that day

The rows hold exactly what a DailySummary holds, so load_summaries() rebuilds the same
objects the Phase 1 stats already take. summary_to_items() and items_to_summaries() do
the converting with no AWS calls, so they're tested without any fakes.

Functions take a boto3 DynamoDB Table resource, so tests can pass one that moto fakes.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from wordbot.core.models import DailySummary, Player, Result

DEFAULT_TIMEZONE = "America/Toronto"
REGISTERED_INDEX = "Registered"  # sparse index: only config rows have `registered`
MAX_TRANSACTION_ITEMS = 100  # DynamoDB's limit per transaction


def guild_pk(guild_id: str) -> str:
    return f"GUILD#{guild_id}"


def day_sk(game_date: date) -> str:
    return f"DAY#{game_date.isoformat()}"


def result_sk(game_date: date, player_key: str) -> str:
    return f"RESULT#{game_date.isoformat()}#{player_key}"


def stored_time(moment: datetime) -> str:
    """A time as stored: UTC, always with microseconds, so comparing the text compares times."""
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def log(**fields) -> None:
    print(json.dumps({"source": "store", **fields}))  # print -> CloudWatch Logs


# --- Converting, with no AWS calls ---------------------------------------------------


def summary_to_items(guild_id: str, summary: DailySummary) -> tuple[dict, list[dict]]:
    """(day item, result items) for one summary. A player listed twice keeps their first score."""
    pk = guild_pk(guild_id)
    results: list[dict] = []
    seen: set[str] = set()
    for position, result in enumerate(summary.results):
        key = result.player.key
        if key in seen:
            log(level="warning", message="player listed twice", message_id=summary.message_id)
            continue
        seen.add(key)
        item = {
            "PK": pk,
            "SK": result_sk(summary.game_date, key),
            "message_id": summary.message_id,
            "position": position,  # keeps the summary's order (best score first)
            "solved": result.solved,
            "crowned": result.crowned,
        }
        if result.guesses is not None:  # a fail (X/6) has no guess count
            item["guesses"] = result.guesses
        if result.player.name is not None:
            item["name"] = result.player.name  # as written; the key is lower case
        results.append(item)

    day = {
        "PK": pk,
        "SK": day_sk(summary.game_date),
        "message_id": summary.message_id,
        "posted_at": stored_time(summary.posted_at),
        "puzzle_number": summary.puzzle_number,
        "player_count": len(results),
        "display_names": dict(summary.display_names),
    }
    if summary.group_streak is not None:
        day["group_streak"] = summary.group_streak
    return day, results


def _int(value) -> int:
    return int(value) if isinstance(value, Decimal) else value


def _player(player_key: str, item: dict) -> Player:
    kind, _, rest = player_key.partition(":")
    if kind == "id":
        return Player(user_id=rest)
    return Player(name=item.get("name", rest))


def items_to_summaries(items: list[dict]) -> list[DailySummary]:
    """Summaries from a server's items, oldest first.

    Each day row takes only the results with its own message_id, so results left over
    from another post on the same day are ignored: the last post of a day wins.
    """
    days: dict[str, dict] = {}
    results: dict[str, list[dict]] = {}
    for item in items:
        kind, _, rest = item["SK"].partition("#")
        if kind == "DAY":
            days[rest] = item
        elif kind == "RESULT":
            day, _, _ = rest.partition("#")
            results.setdefault(day, []).append(item)

    summaries = []
    for day_text in sorted(days):
        day = days[day_text]
        mine = [r for r in results.get(day_text, []) if r["message_id"] == day["message_id"]]
        mine.sort(key=lambda r: _int(r["position"]))
        summaries.append(
            DailySummary(
                message_id=day["message_id"],
                posted_at=datetime.fromisoformat(day["posted_at"]),
                game_date=date.fromisoformat(day_text),
                puzzle_number=_int(day["puzzle_number"]),
                group_streak=_int(day["group_streak"]) if "group_streak" in day else None,
                results=tuple(
                    Result(
                        player=_player(r["SK"].split("#", 2)[2], r),
                        guesses=_int(r["guesses"]) if "guesses" in r else None,
                        crowned=bool(r["crowned"]),
                    )
                    for r in mine
                ),
                display_names=dict(day.get("display_names", {})),
            )
        )
    return summaries


# --- Reading and writing --------------------------------------------------------------


def save_summary(table, guild_id: str, summary: DailySummary) -> bool:
    """Write a summary's day row and result rows in one transaction.

    Returns False, writing nothing, if a later post for the same day is already stored.
    Saving the same summary again writes identical rows over themselves.
    """
    day, results = summary_to_items(guild_id, summary)
    if 1 + len(results) > MAX_TRANSACTION_ITEMS:
        raise ValueError(f"Summary {summary.message_id} has too many players for one transaction")

    put_day = {
        "TableName": table.name,
        "Item": day,
        # Only replace a day row with the same post or a later one
        "ConditionExpression": "attribute_not_exists(PK) OR posted_at <= :posted_at",
        "ExpressionAttributeValues": {":posted_at": day["posted_at"]},
    }
    actions = [{"Put": put_day}] + [
        {"Put": {"TableName": table.name, "Item": item}} for item in results
    ]
    try:
        table.meta.client.transact_write_items(TransactItems=actions)
    except ClientError as error:
        reasons = error.response.get("CancellationReasons") or []
        if reasons and reasons[0].get("Code") == "ConditionalCheckFailed":
            return False
        raise
    return True


def query_items(table, guild_id: str, *, consistent: bool = False) -> list[dict]:
    """Every item for one server, following DynamoDB's pages.

    consistent=True also sees rows written in the last moment, at twice the read cost.
    """
    items: list[dict] = []
    kwargs = {
        "KeyConditionExpression": Key("PK").eq(guild_pk(guild_id)),
        "ConsistentRead": consistent,
    }
    while True:
        page = table.query(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def load_summaries(table, guild_id: str) -> list[DailySummary]:
    """A server's whole history as DailySummary objects, oldest first."""
    return items_to_summaries(query_items(table, guild_id))


def get_config(table, guild_id: str) -> dict | None:
    """The server's config row, or None if it hasn't been set up.

    A consistent read, so the parser never uses the timezone from before a change.
    """
    key = {"PK": guild_pk(guild_id), "SK": "CONFIG"}
    return table.get_item(Key=key, ConsistentRead=True).get("Item")


def delete_history(table, guild_id: str) -> int:
    """Delete a server's day and result rows, keeping its config row. Returns how many."""
    items = query_items(table, guild_id, consistent=True)
    keys = [{"PK": i["PK"], "SK": i["SK"]} for i in items if i["SK"] != "CONFIG"]
    with table.batch_writer() as batch:  # sends 25 at a time and retries what's left over
        for key in keys:
            batch.delete_item(Key=key)
    return len(keys)


# --- Server config ----------------------------------------------------------------


def put_config(
    table,
    guild_id: str,
    channel_id: str,
    *,
    last_message_id: int,
    timezone: str = DEFAULT_TIMEZONE,
    backfill_done: bool = False,
    now: datetime | None = None,
) -> dict:
    """Register a server: write (or replace) its config row. Returns the row."""
    item = {
        "PK": guild_pk(guild_id),
        "SK": "CONFIG",
        "channel_id": channel_id,
        "last_message_id": int(last_message_id),
        "timezone": timezone,
        "backfill_done": backfill_done,
        "registered": "guild",  # puts the row in the Registered index
        "set_up_at": stored_time(now or datetime.now(UTC)),
    }
    table.put_item(Item=item)
    return item


def guild_id_of(config: dict) -> str:
    return config["PK"].removeprefix("GUILD#")


def registered_guilds(table) -> list[dict]:
    """Every server's config row, from the sparse Registered index."""
    configs: list[dict] = []
    kwargs = {
        "IndexName": REGISTERED_INDEX,
        "KeyConditionExpression": Key("registered").eq("guild"),
    }
    while True:
        page = table.query(**kwargs)
        configs.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            return configs
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def advance_last_message_id(table, guild_id: str, message_id: int) -> bool:
    """Move a server's last_message_id forward. Never moves it back; False if it didn't move."""
    try:
        table.update_item(
            Key={"PK": guild_pk(guild_id), "SK": "CONFIG"},
            UpdateExpression="SET last_message_id = :id",
            ConditionExpression=(
                "attribute_exists(PK) AND "
                "(attribute_not_exists(last_message_id) OR last_message_id < :id)"
            ),
            ExpressionAttributeValues={":id": int(message_id)},
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    return True


def set_backfill_cursor(table, guild_id: str, message_id: int) -> None:
    """Record how far back the backfill has read (the oldest message ID so far)."""
    table.update_item(
        Key={"PK": guild_pk(guild_id), "SK": "CONFIG"},
        UpdateExpression="SET backfill_cursor = :id",
        ExpressionAttributeValues={":id": int(message_id)},
    )


def mark_backfill_done(table, guild_id: str) -> None:
    table.update_item(
        Key={"PK": guild_pk(guild_id), "SK": "CONFIG"},
        UpdateExpression="SET backfill_done = :done",
        ExpressionAttributeValues={":done": True},
    )
