"""Register a server by hand, so the collector can be tested before /wordbot setup exists.

    python scripts/add_guild.py --since-days 3
    python scripts/add_guild.py --guild 1234... --channel 5678... --since-days 10

It writes the server's config row with last_message_id set to a message ID from N days
ago, so the collector's next run archives the last N days of Wordle messages. Server and
channel default to DISCORD_GUILD_ID and WORDLE_CHANNEL_ID in .env.

Needs AWS credentials: run `aws sso login --profile wordbot` and set AWS_PROFILE=wordbot
in this terminal first.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime, timedelta

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from wordbot.adapters.store_dynamo import put_config
from wordbot.core.snowflakes import snowflake_at
from wordbot.envcheck import load_dotenv, optional


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Register a server for the collector.")
    parser.add_argument("--guild", default=optional("DISCORD_GUILD_ID"))
    parser.add_argument("--channel", default=optional("WORDLE_CHANNEL_ID"))
    parser.add_argument("--since-days", type=float, default=1, help="start this many days back")
    parser.add_argument("--table", default=os.environ.get("TABLE_NAME", "wordbot"))
    args = parser.parse_args()
    if not args.guild or not args.channel:
        sys.exit(
            "Give --guild and --channel, or set DISCORD_GUILD_ID and WORDLE_CHANNEL_ID in .env."
        )

    start = datetime.now(UTC) - timedelta(days=args.since_days)
    try:
        table = boto3.resource("dynamodb").Table(args.table)
        put_config(table, args.guild, args.channel, last_message_id=snowflake_at(start))
    except (BotoCoreError, ClientError) as error:
        sys.exit(
            f"Couldn't write the config row: {error}\n"
            "Check you're signed in (aws sso login --profile wordbot) and that AWS_PROFILE "
            "is set in this terminal."
        )
    print(
        f"Registered server {args.guild}, channel {args.channel}.\n"
        f"The collector's next run archives Wordle messages since {start:%Y-%m-%d %H:%M} UTC.\n"
        "Run it now with: aws lambda invoke --function-name $collector out.json"
    )


if __name__ == "__main__":
    main()
