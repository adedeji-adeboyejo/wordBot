"""Delete a server's stored Wordle days and results, keeping its config row.

    python scripts/clear_guild.py <server id>          # shows what would be deleted
    python scripts/clear_guild.py <server id> --yes    # deletes it

Use it when a server's rows hold another channel's summaries. Afterwards, run
`/wordbot setup channel:#wordle` in that server to import its own channel again.
Other servers' rows are never touched: each server has its own partition.

Needs AWS credentials: run `aws sso login --profile wordBot` and set
AWS_PROFILE=wordBot in this terminal first.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from wordbot.adapters.store_dynamo import query_items


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete a server's stored days and results.")
    parser.add_argument("guild_id", help="the server's ID (right-click its icon > Copy Server ID)")
    parser.add_argument("--yes", action="store_true", help="really delete (otherwise preview)")
    parser.add_argument("--table", default=os.environ.get("TABLE_NAME", "wordbot"))
    args = parser.parse_args()

    try:
        table = boto3.resource("dynamodb").Table(args.table)
        items = query_items(table, args.guild_id)
        doomed = [i for i in items if i["SK"].startswith(("DAY#", "RESULT#"))]
        kinds = Counter(i["SK"].split("#", 1)[0] for i in doomed)
        print(
            f"Server {args.guild_id}: {kinds['DAY']} day rows and {kinds['RESULT']} result rows"
            f" {'will be' if args.yes else 'would be'} deleted; the config row stays."
        )
        if not args.yes:
            print("Nothing deleted. Run again with --yes to delete them.")
            return
        with table.batch_writer() as batch:
            for item in doomed:
                batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
    except (BotoCoreError, ClientError) as error:
        sys.exit(
            f"Couldn't reach the table: {error}\n"
            "Check you're signed in (aws sso login --profile wordBot) and that AWS_PROFILE "
            "is set in this terminal."
        )
    print(f"Deleted {len(doomed)} rows. Now run /wordbot setup channel:#wordle in that server.")


if __name__ == "__main__":
    main()
