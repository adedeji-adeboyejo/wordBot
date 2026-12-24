"""Route a /wordbot interaction to its subcommand and build Discord's response.

Each subcommand module has run(interaction, now), which returns the reply: a string, or
a render.Reply for an embed or a private message. Discord needs an answer within 3
seconds; a CHANNEL_MESSAGE_WITH_SOURCE response is that answer.
"""

from __future__ import annotations

import json
import traceback
from datetime import UTC, datetime
from pathlib import Path

from wordbot.commands import forget, group, leaderboard, ping, setup, stats
from wordbot.commands import help as help_command
from wordbot.commands.render import Reply

CHANNEL_MESSAGE_WITH_SOURCE = 4  # response type: reply to the command with a message
EPHEMERAL = 1 << 6  # message flag: only the person who used the command sees it

SUBCOMMANDS = {
    "ping": ping.run,
    "setup": setup.run,
    "stats": stats.run,
    "leaderboard": leaderboard.run,
    "group": group.run,
    "forget-me": forget.run_forget,
    "remember-me": forget.run_remember,
    "help": help_command.run,
}

# Always private. Other commands reply to the whole channel, except for their errors.
PRIVATE = {"ping", "setup", "forget-me", "remember-me", "help"}

SOMETHING_WENT_WRONG = "Something went wrong; it's been logged."


def log(**fields) -> None:
    print(json.dumps({"source": "commands", **fields}))  # print -> CloudWatch Logs


def message(reply: Reply) -> dict:
    data: dict = {"allowed_mentions": {"parse": []}}  # no reply can ever ping anyone
    if reply.content is not None:
        data["content"] = reply.content
    if reply.embed is not None:
        data["embeds"] = [reply.embed]
    if reply.private:
        data["flags"] = EPHEMERAL
    return {"type": CHANNEL_MESSAGE_WITH_SOURCE, "data": data}


def subcommand_name(interaction: dict) -> str | None:
    """'ping' for /wordbot ping; None if this isn't a /wordbot subcommand."""
    data = interaction.get("data") or {}
    options = data.get("options") or []
    if data.get("name") != "wordbot" or not options:
        return None
    return options[0].get("name")


def log_error(name: str | None, interaction: dict, error: Exception) -> None:
    """What broke and where: the error, and the lines of wordbot's code it came through."""
    frames = traceback.extract_tb(error.__traceback__)
    log(
        level="error",
        command=f"wordbot {name}",
        guild_id=interaction.get("guild_id"),
        error=type(error).__name__,
        message=str(error),
        at=[f"{Path(f.filename).name}:{f.lineno}" for f in frames if "wordbot" in f.filename],
    )


def dispatch(
    interaction: dict, now: datetime | None = None, log_fields: dict | None = None
) -> dict:
    """The response body for an APPLICATION_COMMAND interaction.

    If log_fields is given, `items` (rows read) is added to it when the command read any,
    for the handler's log line.
    """
    name = subcommand_name(interaction)
    run = SUBCOMMANDS.get(name)
    if run is None:
        return message(Reply("That command isn't ready yet.", private=True))
    try:
        reply = run(interaction, now or datetime.now(UTC))
    except Exception as error:  # noqa: BLE001 - always answer, or Discord shows a failure
        log_error(name, interaction, error)
        return message(Reply(SOMETHING_WENT_WRONG, private=True))
    if isinstance(reply, str):
        reply = Reply(reply, private=name in PRIVATE)
    if log_fields is not None and reply.items is not None:
        log_fields["items"] = reply.items
    return message(reply)
