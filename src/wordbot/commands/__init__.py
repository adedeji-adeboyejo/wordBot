"""Route a /wordbot interaction to its subcommand and build Discord's response.

Each subcommand module has run(interaction, now) -> str, the reply text. Discord
needs an answer within 3 seconds; a CHANNEL_MESSAGE_WITH_SOURCE response is that answer.
"""

from __future__ import annotations

from datetime import UTC, datetime

from wordbot.commands import ping, setup

CHANNEL_MESSAGE_WITH_SOURCE = 4  # response type: reply to the command with a message
EPHEMERAL = 1 << 6  # message flag: only the person who used the command sees it

SUBCOMMANDS = {
    "ping": ping.run,
    "setup": setup.run,
}

# Private replies for now; public or private per command is a Phase 4 decision
PRIVATE = {"ping", "setup"}


def message(content: str, ephemeral: bool = False) -> dict:
    data: dict = {"content": content}
    if ephemeral:
        data["flags"] = EPHEMERAL
    return {"type": CHANNEL_MESSAGE_WITH_SOURCE, "data": data}


def subcommand_name(interaction: dict) -> str | None:
    """'ping' for /wordbot ping; None if this isn't a /wordbot subcommand."""
    data = interaction.get("data") or {}
    options = data.get("options") or []
    if data.get("name") != "wordbot" or not options:
        return None
    return options[0].get("name")


def dispatch(interaction: dict, now: datetime | None = None) -> dict:
    """The response body for an APPLICATION_COMMAND interaction."""
    name = subcommand_name(interaction)
    run = SUBCOMMANDS.get(name)
    if run is None:
        return message("That command isn't ready yet.", ephemeral=True)
    content = run(interaction, now or datetime.now(UTC))
    return message(content, ephemeral=name in PRIVATE)
