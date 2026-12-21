"""/wordbot setup channel:#wordle registers a server's Wordle channel and imports its history.

The import takes longer than the 3 seconds Discord waits for a reply, so this only
checks the request, starts the worker Lambda in the background, and replies at once.
The worker edits that reply when the import is done.

Only members with Manage Server or Administrator can run it. Discord's own permission
setting covers the whole /wordbot command, so the check has to happen here.
"""

from __future__ import annotations

import json
import os
from datetime import datetime

ADMINISTRATOR = 1 << 3
MANAGE_GUILD = 1 << 5


def log(**fields) -> None:
    print(json.dumps({"source": "setup", **fields}))  # print -> CloudWatch Logs


def can_set_up(interaction: dict) -> bool:
    """Whether the member who ran the command has Manage Server or Administrator."""
    permissions = int((interaction.get("member") or {}).get("permissions") or 0)
    return bool(permissions & (MANAGE_GUILD | ADMINISTRATOR))


def channel_option(interaction: dict) -> str | None:
    """The channel ID picked in the command's `channel` option."""
    subcommand = ((interaction.get("data") or {}).get("options") or [{}])[0]
    for option in subcommand.get("options") or []:
        if option.get("name") == "channel":
            return option.get("value")
    return None


def start_worker(payload: dict) -> None:
    """Start the worker Lambda without waiting for it (an asynchronous invoke)."""
    import boto3  # imported here so other commands' cold starts stay fast

    boto3.client("lambda").invoke(
        FunctionName=os.environ["WORKER_FUNCTION_NAME"],
        InvocationType="Event",
        Payload=json.dumps(payload).encode("utf-8"),
    )


def run(interaction: dict, now: datetime) -> str:
    guild_id = interaction.get("guild_id")
    if not guild_id:
        return "Run setup in a server, not in a direct message."
    if not can_set_up(interaction):
        return "Only people with Manage Server can run setup."
    channel_id = channel_option(interaction)
    if not channel_id:
        return "Pick the Wordle app's channel, for example `/wordbot setup channel:#wordle`."

    try:
        start_worker(
            {
                "guild_id": guild_id,
                "channel_id": channel_id,
                "application_id": interaction.get("application_id"),
                "interaction_token": interaction.get("token"),
            }
        )
    except Exception as error:  # noqa: BLE001 - any failure gets the same reply
        log(
            level="error",
            outcome="worker_not_started",
            guild_id=guild_id,
            error=type(error).__name__,
        )
        return (
            "Setup couldn't start the import. Check the interactions Lambda's log, then try again."
        )

    log(level="info", outcome="worker_started", guild_id=guild_id, channel_id=channel_id)
    return f"Importing <#{channel_id}> history… I'll update this message when it's done."
