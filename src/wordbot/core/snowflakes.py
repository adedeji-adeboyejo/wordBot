"""Discord IDs ("snowflakes") carry the time they were made in their top bits.

    created_at("1577213517625561099")  -> 2026-12-01 06:43:25.812 UTC
    snowflake_at(some_datetime)        -> the smallest ID made at that moment

So "messages after snowflake_at(three days ago)" means "the last three days of messages".
"""

from __future__ import annotations

from datetime import UTC, datetime

DISCORD_EPOCH_MS = 1_420_070_400_000  # Discord IDs count milliseconds from 1 Jan 2015


def created_at(snowflake: str | int) -> datetime:
    ms = (int(snowflake) >> 22) + DISCORD_EPOCH_MS
    return datetime.fromtimestamp(ms / 1000, UTC)


def snowflake_at(moment: datetime) -> int:
    ms = int(moment.timestamp() * 1000)
    return (ms - DISCORD_EPOCH_MS) << 22
