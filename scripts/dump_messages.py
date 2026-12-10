"""Save recent messages from one Discord channel so you can study their real format.

What it does:
  1. Reads your bot token (and optionally the channel id) from .env.
  2. Asks Discord's REST API for the channel's messages, 100 at a time, newest first.
  3. Saves every message as its own JSON file in data/raw/<channel_id>/<message_id>.json.
  4. Prints who posted what, so you can spot the Wordle app's messages.

Usage (from the repo root, with the virtual environment active):
    python scripts/dump_messages.py                     # channel from .env, last 500 messages
    python scripts/dump_messages.py --channel 123 --limit 2000

The bot only reads. It never posts, edits or deletes anything.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import requests

API_BASE = "https://discord.com/api/v10"
PAGE_SIZE = 100  # Discord's maximum per request
USER_AGENT = "DiscordBot (https://github.com/wordbot, 0.1.0)"


def load_dotenv(path: Path = Path(".env")) -> None:
    """Copy KEY=value lines from .env into environment variables (if not already set)."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def make_session(token: str) -> requests.Session:
    """One HTTP session that sends the bot token with every request."""
    session = requests.Session()
    session.headers.update({"Authorization": f"Bot {token}", "User-Agent": USER_AGENT})
    return session


def fetch_page(session: requests.Session, channel_id: str, before: str | None) -> list[dict]:
    """Get up to 100 messages older than `before` (or the newest 100 if `before` is None)."""
    params: dict[str, str | int] = {"limit": PAGE_SIZE}
    if before:
        params["before"] = before

    while True:
        response = session.get(
            f"{API_BASE}/channels/{channel_id}/messages", params=params, timeout=15
        )
        if response.status_code == 429:  # rate limited: Discord says how long to wait
            wait_seconds = float(response.json().get("retry_after", 1))
            print(f"  rate limited, waiting {wait_seconds:.1f}s")
            time.sleep(wait_seconds)
            continue
        if response.status_code == 401:
            sys.exit("401 Unauthorized: the bot token is wrong. Reset it in the Developer Portal.")
        if response.status_code == 403:
            sys.exit(
                "403 Forbidden: the bot can't read this channel. Give it 'View Channel' and "
                "'Read Message History' there."
            )
        if response.status_code == 404:
            sys.exit("404 Not Found: check the channel id (right-click channel > Copy Channel ID).")
        response.raise_for_status()
        return response.json()


def dump_channel(
    session: requests.Session, channel_id: str, limit: int, out_dir: Path
) -> list[dict]:
    """Page backwards through the channel until `limit` messages or the start of the channel."""
    target = out_dir / channel_id
    target.mkdir(parents=True, exist_ok=True)

    messages: list[dict] = []
    before: str | None = None
    while len(messages) < limit:
        page = fetch_page(session, channel_id, before)
        if not page:
            break  # reached the first message ever posted in the channel
        page = page[: limit - len(messages)]  # don't save more than asked for
        for message in page:
            path = target / f"{message['id']}.json"
            path.write_text(json.dumps(message, indent=2, ensure_ascii=False), encoding="utf-8")
        messages.extend(page)
        before = page[-1]["id"]  # the oldest message on this page
        print(f"  saved {len(messages)} messages so far")
        time.sleep(0.5)  # be gentle with Discord
    return messages


def summarize(messages: list[dict]) -> None:
    """Print who posted, and show one example message from each bot or app."""
    authors: Counter[tuple[str, str, bool]] = Counter()
    latest_by_bot: dict[str, dict] = {}
    empty_content = 0

    for message in messages:
        author = message["author"]
        is_bot = bool(author.get("bot"))
        authors[(author["id"], author.get("username", "?"), is_bot)] += 1
        if is_bot and author["id"] not in latest_by_bot:
            latest_by_bot[author["id"]] = message  # list is newest first
        if not message.get("content") and not message.get("embeds"):
            empty_content += 1

    print(f"\n{len(messages)} messages. Posters:")
    for (author_id, name, is_bot), count in authors.most_common():
        kind = "BOT/APP" if is_bot else "person"
        print(f"  {count:5}  {kind:8}  {name}  (id {author_id})")

    for author_id, message in latest_by_bot.items():
        print(
            f"\nNewest message from bot/app {message['author'].get('username')} (id {author_id}):"
        )
        print(f"  message id: {message['id']}   posted: {message['timestamp']}")
        print(f"  content: {message.get('content', '')[:400]!r}")
        print(
            f"  embeds: {len(message.get('embeds', []))}   "
            f"attachments: {len(message.get('attachments', []))}   "
            f"components: {len(message.get('components', []))}"
        )

    if messages and empty_content == len(messages):
        print(
            "\nWARNING: every message came back empty. Turn on 'Message Content Intent' "
            "in the Developer Portal (Bot page) and run again."
        )


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # emoji-safe on Windows
    load_dotenv()
    parser = argparse.ArgumentParser(description="Save a Discord channel's messages as JSON files.")
    parser.add_argument(
        "--channel",
        default=os.environ.get("WORDLE_CHANNEL_ID"),
        help="channel id (defaults to WORDLE_CHANNEL_ID in .env)",
    )
    parser.add_argument("--limit", type=int, default=500, help="most messages to fetch")
    parser.add_argument("--out", type=Path, default=Path("data/raw"), help="output folder")
    args = parser.parse_args()

    token = os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        sys.exit("DISCORD_BOT_TOKEN is missing. Copy .env.example to .env and fill it in.")
    if not args.channel:
        sys.exit("No channel id. Pass --channel or set WORDLE_CHANNEL_ID in .env.")

    print(f"Fetching up to {args.limit} messages from channel {args.channel}...")
    messages = dump_channel(make_session(token), args.channel, args.limit, args.out)
    summarize(messages)
    print(f"\nFiles are in {args.out / args.channel}/ (ignored by Git, keep them private).")


if __name__ == "__main__":
    main()
