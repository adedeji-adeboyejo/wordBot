"""/wordbot forget-me and /wordbot remember-me: a player leaves wordbot's stats, or comes back.

Both are about the person who runs them, in the server they run them in, and only they
see the replies.

forget-me opts the player out at once, so the parser skips them from the next summary
on, then starts the worker to delete what's already stored: that can be hundreds of
rows, more than fits in Discord's 3 seconds. The worker edits the reply when it's done.

remember-me removes the opt-out and starts the same import that /wordbot setup runs.
The Wordle app's summaries are still in the channel, so the player's whole history
comes back. Without an opt-out there's nothing to do, so it can't be used to start
imports over and over.
"""

from __future__ import annotations

import json
from datetime import datetime

from wordbot.commands.definitions import DEFAULT_TIMEZONE
from wordbot.commands.server import NOT_IN_A_SERVER, get_table
from wordbot.commands.setup import start_worker

FORGETTING = (
    "Removing your Wordle results from this server… I'll update this message when it's done. "
    "From now on wordbot won't count your games here."
)
FORGET_NOT_STARTED = (
    "wordbot will stop counting your games here, but deleting your past results couldn't "
    "start. Run /wordbot forget-me again in a minute."
)
ALREADY_COUNTED = "You're already counted here, so there's nothing to bring back."
BACK_NOT_SET_UP = (
    "You're counted again. wordbot isn't set up here yet: when an admin runs "
    "/wordbot setup, your results are imported with everyone's."
)
REMEMBERING = (
    "Welcome back. Re-importing <#{channel}>… I'll update this message when your results are back."
)
REMEMBER_NOT_STARTED = (
    "You're counted again from today, but re-importing your past results couldn't start. "
    "An admin can run /wordbot setup to bring them back."
)


def log(**fields) -> None:
    print(json.dumps({"source": "forget", **fields}))  # print -> CloudWatch Logs; IDs only


def caller_id(interaction: dict) -> str:
    return interaction["member"]["user"]["id"]


def worker_event(interaction: dict, **fields) -> dict:
    return {
        "guild_id": interaction["guild_id"],
        "application_id": interaction.get("application_id"),
        "interaction_token": interaction.get("token"),
        **fields,
    }


def run_forget(interaction: dict, now: datetime) -> str:
    guild_id = interaction.get("guild_id")
    if not guild_id:
        return NOT_IN_A_SERVER
    from wordbot.adapters.store_dynamo import opt_out  # needs boto3: loaded only when used

    user_id = caller_id(interaction)
    opt_out(get_table(), guild_id, user_id, now=now)
    try:
        start_worker(worker_event(interaction, action="forget", user_id=user_id))
    except Exception as error:  # noqa: BLE001 - any failure gets the same reply
        log(
            level="error",
            outcome="worker_not_started",
            guild_id=guild_id,
            error=type(error).__name__,
        )
        return FORGET_NOT_STARTED
    log(level="info", outcome="opted_out", guild_id=guild_id)
    return FORGETTING


def run_remember(interaction: dict, now: datetime) -> str:
    guild_id = interaction.get("guild_id")
    if not guild_id:
        return NOT_IN_A_SERVER
    from wordbot.adapters.store_dynamo import get_config, opt_back_in  # needs boto3

    table = get_table()
    if not opt_back_in(table, guild_id, caller_id(interaction)):
        return ALREADY_COUNTED
    log(level="info", outcome="opted_back_in", guild_id=guild_id)

    config = get_config(table, guild_id)
    if config is None:
        return BACK_NOT_SET_UP
    channel_id = config["channel_id"]
    try:
        start_worker(
            worker_event(
                interaction,
                channel_id=channel_id,
                timezone=config.get("timezone") or DEFAULT_TIMEZONE,
                reason="remember",
            )
        )
    except Exception as error:  # noqa: BLE001 - any failure gets the same reply
        log(
            level="error",
            outcome="worker_not_started",
            guild_id=guild_id,
            error=type(error).__name__,
        )
        return REMEMBER_NOT_STARTED
    return REMEMBERING.format(channel=channel_id)
