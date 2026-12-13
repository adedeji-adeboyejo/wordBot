"""/wordbot ping: proves the whole path works, Discord -> API Gateway -> Lambda -> Discord."""

from __future__ import annotations

from datetime import UTC, datetime

DISCORD_EPOCH_MS = 1_420_070_400_000  # Discord IDs count milliseconds from 1 Jan 2015


def created_at(snowflake: str) -> datetime:
    """When Discord created something, read from its ID (the top bits are a timestamp)."""
    ms = (int(snowflake) >> 22) + DISCORD_EPOCH_MS
    return datetime.fromtimestamp(ms / 1000, UTC)


def run(interaction: dict, now: datetime) -> str:
    elapsed_ms = round((now - created_at(interaction["id"])).total_seconds() * 1000)
    return f"Pong. wordbot is running on AWS Lambda and answered in {elapsed_ms} ms."
