"""Tell Discord which slash commands wordbot has (from wordbot.commands.definitions).

    python scripts/register_commands.py            # your test server only: updates instantly
    python scripts/register_commands.py --guild ID # another server, such as BSCS: instantly
    python scripts/register_commands.py --global   # every server the bot is in: up to 1 hour
    python scripts/register_commands.py --clear-guilds
                                    # remove the server-only lists from every server the bot is
                                    # in, once commands are global, so none shows them twice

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
GUILDS_PAGE = 200  # the most servers Discord lists per request


def bot_guilds(token: str) -> list[dict]:
    """Every server the bot is in, following Discord's pages."""
    guilds: list[dict] = []
    after = "0"
    while True:
        response = requests.get(
            f"{API}/users/@me/guilds",
            params={"limit": GUILDS_PAGE, "after": after},
            headers={"Authorization": f"Bot {token}"},
            timeout=30,
        )
        if not response.ok:
            sys.exit(f"Discord refused the server list ({response.status_code}): {response.text}")
        page = response.json()
        guilds.extend(page)
        if len(page) < GUILDS_PAGE:
            return guilds
        after = page[-1]["id"]


def clear_guild_commands(token: str, app_id: str) -> int:
    """Remove wordbot's server-only commands from every server it's in. Returns how many.

    Global commands are untouched, so each server keeps one copy of /wordbot.
    """
    guilds = bot_guilds(token)
    for guild in guilds:
        response = requests.put(
            f"{API}/applications/{app_id}/guilds/{guild['id']}/commands",
            json=[],
            headers={"Authorization": f"Bot {token}"},
            timeout=30,
        )
        if not response.ok:
            sys.exit(
                f"Discord refused clearing server {guild['id']} "
                f"({response.status_code}): {response.text}"
            )
        print(f"  cleared {guild.get('name', guild['id'])}")
    return len(guilds)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Register wordbot's slash commands.")
    parser.add_argument(
        "--global", dest="everywhere", action="store_true", help="register for every server"
    )
    parser.add_argument("--guild", help="register on this server instead of DISCORD_GUILD_ID")
    parser.add_argument(
        "--clear-guilds",
        action="store_true",
        help="remove the server-only commands from every server (after --global)",
    )
    args = parser.parse_args()
    if args.clear_guilds and (args.everywhere or args.guild):
        sys.exit("--clear-guilds runs on its own: register --global first, then clear.")

    token = require("DISCORD_BOT_TOKEN")
    app_id = require("DISCORD_APPLICATION_ID")
    if args.clear_guilds:
        print("Removing the server-only /wordbot from every server the bot is in:")
        count = clear_guild_commands(token, app_id)
        print(f"Done: {count} servers now show only the global /wordbot.")
        return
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
