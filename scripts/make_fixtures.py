"""Pick Wordle summaries from the dump and save redacted copies as test fixtures.

Step 1, list the summaries:
    python scripts/make_fixtures.py

Step 2, save the ones you want (numbers from the list), or the suggested set:
    python scripts/make_fixtures.py --pick 1,4,9,12
    python scripts/make_fixtures.py --pick suggested

After changing what a fixture keeps, rewrite the fixtures you already have:
    python scripts/make_fixtures.py --refresh

Redaction: every user ID becomes a fake ID (the first person seen becomes
100000000000000001, the next ...002, and so on, the same person always getting the
same fake), and usernames and display names become player1, player2, ... Scores,
dates, streaks and the Wordle app's own ID are kept. Only the fields the parser
needs are copied.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SNOWFLAKE = re.compile(r"\d{17,20}")
MENTION = re.compile(r"<@!?(\d{17,20})>")
STREAK = re.compile(r"(\d+)\s*day streak", re.IGNORECASE)
URL_KEYS = {"url", "proxy_url", "icon_url", "proxy_icon_url"}


def load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_messages(raw_dir: Path) -> list[dict]:
    """Read every saved message, oldest first."""
    messages = [json.loads(p.read_text(encoding="utf-8")) for p in raw_dir.glob("*.json")]
    return sorted(messages, key=lambda m: m["timestamp"])


def find_app_id(messages: list[dict]) -> str | None:
    """Guess the Wordle app: a bot or app author with 'wordle' in its name."""
    for message in messages:
        author = message["author"]
        if author.get("bot") and "wordle" in author.get("username", "").lower():
            return author["id"]
    return None


def all_text(message: dict) -> str:
    """The message text plus any embed text, for quick checks."""
    return message.get("content", "") + json.dumps(message.get("embeds", []), ensure_ascii=False)


def player_count(message: dict) -> int:
    ids = {m["id"] for m in message.get("mentions", [])}
    ids.update(MENTION.findall(all_text(message)))
    return len(ids)


def streak(message: dict) -> int | None:
    match = STREAK.search(all_text(message))
    return int(match.group(1)) if match else None


def suggest(summaries: list[dict]) -> list[int]:
    """1-based positions covering: oldest, newest, a fail, fewest and most players, a reset."""
    picks: set[int] = {1, len(summaries)}
    counts = [player_count(m) for m in summaries]
    picks.add(counts.index(min(counts)) + 1)
    picks.add(counts.index(max(counts)) + 1)
    for i, message in enumerate(summaries, start=1):
        if "X/6" in all_text(message):
            picks.add(i)
            break
    streaks = [streak(m) for m in summaries]
    for i in range(1, len(streaks)):
        if streaks[i] is not None and streaks[i - 1] is not None and streaks[i] < streaks[i - 1]:
            picks.add(i + 1)  # the streak went down: it broke and restarted
            break
    return sorted(picks)


def print_list(summaries: list[dict]) -> None:
    print(f"{len(summaries)} Wordle summaries, oldest first:\n")
    print("   #  date        players  fail  streak  preview")
    for i, message in enumerate(summaries, start=1):
        preview = " ".join(message.get("content", "").split())[:60]
        fail = "yes" if "X/6" in all_text(message) else ""
        print(
            f"{i:4}  {message['timestamp'][:10]}  {player_count(message):7}  {fail:4}  "
            f"{streak(message) or '':6}  {preview}"
        )
    print(f"\nSuggested picks: {','.join(map(str, suggest(summaries)))}")


class Redactor:
    """Swaps real IDs and names for fakes, the same fake every time for the same person."""

    def __init__(self, keep_ids: set[str]) -> None:
        self.keep_ids = keep_ids
        self.ids: dict[str, str] = {}
        self.names: dict[str, str] = {}

    def fake_id(self, real: str) -> str:
        if real in self.keep_ids:
            return real
        if real not in self.ids:
            self.ids[real] = str(100000000000000000 + len(self.ids) + 1)
        return self.ids[real]

    def learn(self, user: dict) -> None:
        """Give this person a fake ID and map every name they go by to one playerN."""
        fake = f"player{int(self.fake_id(user['id'])) - 100000000000000000}"
        nick = (user.get("member") or {}).get("nick")
        for name in (user.get("username"), user.get("global_name"), nick):
            if name and len(name) > 1:
                self.names.setdefault(name, fake)

    def text(self, value: str) -> str:
        value = SNOWFLAKE.sub(lambda m: self.fake_id(m.group(0)), value)
        for real, fake in sorted(self.names.items(), key=lambda kv: -len(kv[0])):
            # whole words only, so a name like "al" leaves "also" alone
            value = re.sub(rf"(?<!\w){re.escape(real)}(?!\w)", fake, value)
        return value

    def scrub(self, value):
        """Redact every string inside a nested structure and drop link fields."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.scrub(v) for v in value]
        if isinstance(value, dict):
            return {k: self.scrub(v) for k, v in value.items() if k not in URL_KEYS}
        return value


def to_fixture(message: dict, redactor: Redactor) -> dict:
    """Keep only what the parser needs, with every person replaced by a fake."""
    return {
        "id": message["id"],
        "timestamp": message["timestamp"],
        "author": {"id": message["author"]["id"], "username": message["author"].get("username")},
        "content": redactor.text(message.get("content", "")),
        "embeds": redactor.scrub(message.get("embeds", [])),
        "attachment_count": len(message.get("attachments", [])),
        "mentions": [
            {
                "id": redactor.fake_id(u["id"]),
                "username": redactor.text(u.get("username", "")),
                # the name Discord shows; a plain-text @name in a summary is this name
                "global_name": redactor.text(u["global_name"]) if u.get("global_name") else None,
            }
            for u in message.get("mentions", [])
        ],
    }


def without_new_fields(fixture: dict) -> dict:
    """A fixture minus the fields --refresh is allowed to add, for comparing old and new."""
    copy = json.loads(json.dumps(fixture))
    for mention in copy.get("mentions", []):
        mention.pop("global_name", None)
    return copy


def write_fixture(path: Path, fixture: dict) -> None:
    path.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def refresh(out: Path, summaries: list[dict], redactor: Redactor) -> None:
    """Rewrite each existing fixture from the dump, keeping its fake IDs.

    Refuses to write a fixture if anything other than the newly added fields would
    change, e.g. because the dump was re-run and people got different fake IDs.
    """
    by_id = {m["id"]: m for m in summaries}
    written = 0
    for path in sorted(out.glob("*.json")):
        old = json.loads(path.read_text(encoding="utf-8"))
        message = by_id.get(old["id"])
        if message is None:
            print(f"  skipped {path.name}: message {old['id']} is not in the dump")
            continue
        new = to_fixture(message, redactor)
        if without_new_fields(new) != without_new_fields(old):
            print(f"  skipped {path.name}: it would change beyond the new fields")
            continue
        write_fixture(path, new)
        written += 1
        print(f"  refreshed {path.name}")
    print(f"\n{written} fixtures refreshed. Check the diff before committing.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv()
    parser = argparse.ArgumentParser(description="Save redacted Wordle summaries as fixtures.")
    parser.add_argument("--channel", default=os.environ.get("WORDLE_CHANNEL_ID"))
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument(
        "--app-id",
        default=os.environ.get("WORDLE_APP_ID"),
        help="the Wordle app's user id (guessed from the dump if left out)",
    )
    parser.add_argument("--pick", help="numbers from the list, comma-separated, or 'suggested'")
    parser.add_argument("--out", type=Path, default=Path("tests/fixtures/summaries"))
    parser.add_argument(
        "--refresh", action="store_true", help="rewrite the fixtures already in --out"
    )
    args = parser.parse_args()

    if not args.channel:
        sys.exit("No channel id. Pass --channel or set WORDLE_CHANNEL_ID in .env.")
    raw_dir = args.raw / args.channel
    messages = load_messages(raw_dir)
    if not messages:
        sys.exit(f"No messages in {raw_dir}/. Run scripts/dump_messages.py first.")

    app_id = args.app_id or find_app_id(messages)
    if not app_id:
        sys.exit("Couldn't spot the Wordle app. Pass --app-id (its id is in the dump's summary).")
    summaries = [m for m in messages if m["author"]["id"] == app_id]
    if not summaries:
        sys.exit(f"No messages from author {app_id} in the dump.")

    if not args.pick and not args.refresh:
        print_list(summaries)
        print("Next: run again with --pick 1,2,3 or --pick suggested")
        return

    redactor = Redactor(keep_ids={app_id})
    # Learn every person in the whole dump first, so a name is caught in any fixture
    for message in messages:
        if message["author"]["id"] != app_id:
            redactor.learn(message["author"])
        for user in message.get("mentions", []):
            redactor.learn(user)

    if args.refresh:
        refresh(args.out, summaries, redactor)
        return

    if args.pick == "suggested":
        numbers = suggest(summaries)
    else:
        numbers = [int(n) for n in args.pick.split(",") if n.strip()]
    args.out.mkdir(parents=True, exist_ok=True)
    for n in numbers:
        message = summaries[n - 1]
        path = args.out / f"{message['timestamp'][:10]}_{message['id'][-4:]}.json"
        write_fixture(path, to_fixture(message, redactor))
        print(f"  wrote {path}")
    print(
        f"\n{len(numbers)} fixtures written, {len(redactor.ids)} people replaced. "
        "Open each file and check no real name is left before committing."
    )


if __name__ == "__main__":
    main()
