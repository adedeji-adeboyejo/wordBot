"""Show what wordbot has stored in DynamoDB for one server.

    python scripts/show_guild.py <server id>
    python scripts/show_guild.py 1 --table wordbot

It reads through load_summaries(), the same way the Phase 4 commands will, so if this
shows the right days, the commands will see them too. The item counts let you check
that running the collector or parser again added nothing.

Needs AWS credentials: run `aws sso login --profile wordbot` and set AWS_PROFILE=wordbot
in this terminal first.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from wordbot.adapters.store_dynamo import get_config, items_to_summaries, query_items
from wordbot.core.analytics import prepare


def main() -> None:
    parser = argparse.ArgumentParser(description="Show a server's stored Wordle history.")
    parser.add_argument("guild_id", help="the server's ID (right-click its icon > Copy Server ID)")
    parser.add_argument("--table", default=os.environ.get("TABLE_NAME", "wordbot"))
    args = parser.parse_args()

    try:
        table = boto3.resource("dynamodb").Table(args.table)
        items = query_items(table, args.guild_id)
        config = get_config(table, args.guild_id)
    except (BotoCoreError, ClientError) as error:
        sys.exit(
            f"Couldn't read the table: {error}\n"
            "Check you're signed in (aws sso login --profile wordbot) and that AWS_PROFILE "
            "is set in this terminal."
        )

    kinds = Counter(item["SK"].split("#", 1)[0] for item in items)
    print(f"Server {args.guild_id} in table {args.table}")
    print(f"  Items: {kinds['CONFIG']} config, {kinds['DAY']} day, {kinds['RESULT']} result")
    if config:
        print(
            f"  Config: channel {config.get('channel_id', '?')}, "
            f"timezone {config.get('timezone', '?')}, "
            f"backfill done: {config.get('backfill_done', '?')}"
        )

    summaries = prepare(items_to_summaries(items))
    if not summaries:
        print("  No summaries stored yet.")
        return

    first, last = summaries[0], summaries[-1]
    results = sum(len(s.results) for s in summaries)
    players = {r.player.key for s in summaries for r in s.results}
    print(
        f"  Days: {len(summaries)}, from {first.game_date} (puzzle {first.puzzle_number}) "
        f"to {last.game_date} (puzzle {last.puzzle_number})"
    )
    print(f"  Results: {results}, from {len(players)} players")
    print(f"  Latest group streak: {last.group_streak} (on {last.game_date})")


if __name__ == "__main__":
    main()
