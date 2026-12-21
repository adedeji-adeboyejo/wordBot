"""Tell Discord which slash commands wordbot has (from wordbot.commands.definitions).

    python scripts/register_commands.py            # your test server only: updates instantly
    python scripts/register_commands.py --guild ID # another server, such as BSCS: instantly
    python scripts/register_commands.py --global   # every server the bot is in: up to 1 hour

Run it again whenever the command definitions change. It replaces the whole command
list for that scope (a "bulk overwrite"), so a command removed from definitions.py
disappears from Discord too.

Needs in .env: DISCORD_BOT_TOKEN, DISCORD_APPLICATION_ID, and DISCORD_GUILD_ID
(your server's ID: right-click the server icon > Copy Server ID, with Developer Mode on).
"""

from __future__ import annotations

import argparse
import sys

import requests

from wordbot.commands.definitions import COMMANDS
from wordbot.envcheck import SNOWFLAKE, load_dotenv, require

API = "https://discord.com/api/v10"


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Register wordbot's slash commands.")
    parser.add_argument(
        "--global", dest="everywhere", action="store_true", help="register for every server"
    )
    parser.add_argument("--guild", help="register on this server instead of DISCORD_GUILD_ID")
    args = parser.parse_args()

    token = require("DISCORD_BOT_TOKEN")
    app_id = require("DISCORD_APPLICATION_ID")
    if args.guild and not SNOWFLAKE.fullmatch(args.guild.strip()):
        sys.exit(
            "--guild should be a server ID: 17 to 20 digits (right-click it > Copy Server ID)."
        )
    if args.everywhere:
        url = f"{API}/applications/{app_id}/commands"
        scope = "every server (can take up to an hour to appear)"
    elif args.guild:
        url = f"{API}/applications/{app_id}/guilds/{args.guild.strip()}/commands"
        scope = f"server {args.guild.strip()}"
    else:
        url = f"{API}/applications/{app_id}/guilds/{require('DISCORD_GUILD_ID')}/commands"
        scope = "your test server"

    response = requests.put(
        url, json=COMMANDS, headers={"Authorization": f"Bot {token}"}, timeout=30
    )
    if not response.ok:
        sys.exit(f"Discord refused it ({response.status_code}): {response.text}")

    print(f"Registered for {scope}:")
    for command in response.json():
        subcommands = [o["name"] for o in command.get("options", []) if o.get("type") == 1]
        print(f"  /{command['name']} {' | '.join(subcommands)}")


if __name__ == "__main__":
    main()
