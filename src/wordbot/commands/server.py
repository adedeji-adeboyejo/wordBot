"""What every stats command starts from: the server's stored history, and its options.

load_server() makes one DynamoDB Query for the server's partition, which returns its
config row, day rows and result rows together, and gets them ready for the stats.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cache

from wordbot.commands.definitions import DEFAULT_TIMEZONE
from wordbot.core.analytics import prepare
from wordbot.core.models import DailySummary

NOT_SET_UP = "wordbot isn't set up here yet. An admin can run `/wordbot setup channel:#wordle`."
NOT_IN_A_SERVER = "Use this command in a server, not in a direct message."


@dataclass(frozen=True)
class Server:
    config: dict
    summaries: list[DailySummary]  # prepared: oldest first, one per day, names linked
    items: int  # rows read, for the log line

    @property
    def timezone(self) -> str:
        return self.config.get("timezone") or DEFAULT_TIMEZONE


@cache  # one connection for the life of the Lambda container
def get_table():
    import boto3  # imported here so /wordbot ping's cold start stays fast

    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def load_server(guild_id: str) -> Server | None:
    """A server's config and prepared history, from one Query. None if it isn't set up."""
    from wordbot.adapters.store_dynamo import items_to_summaries, query_items  # needs boto3

    items = query_items(get_table(), guild_id)
    config = next((item for item in items if item["SK"] == "CONFIG"), None)
    if config is None:
        return None
    return Server(config, prepare(items_to_summaries(items)), items=len(items))


def option_value(interaction: dict, name: str) -> str | None:
    """What was picked for one of the subcommand's options; None if it was left out."""
    subcommand = ((interaction.get("data") or {}).get("options") or [{}])[0]
    for option in subcommand.get("options") or []:
        if option.get("name") == name:
            return option.get("value")
    return None
