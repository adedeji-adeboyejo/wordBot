"""Print every MVP stat for your real history, from the messages dump_messages.py saved.

    python scripts/stats_report.py
    python scripts/stats_report.py --as-of 2026-11-30

Runs locally on data/raw/<channel>/ and prints to your terminal only: real names
appear in the output, so don't paste it anywhere public. Use it to sanity-check the
stats against what you remember, and to spot plain-text names that didn't link.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from wordbot.core.analytics import (
    average_leaderboard,
    crown_leaderboard,
    group_streak,
    participation,
    player_stats,
    prepare,
)
from wordbot.core.identity import latest_names
from wordbot.core.parser import SummaryParseError, parse_summary


def load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def is_from_wordle_app(message: dict, app_id: str | None) -> bool:
    author = message["author"]
    if app_id:
        return author["id"] == app_id
    return bool(author.get("bot")) and "wordle" in author.get("username", "").lower()


def load_summaries(raw_dir: Path, app_id: str | None):
    parsed, errors = [], []
    for path in sorted(raw_dir.glob("*.json")):
        message = json.loads(path.read_text(encoding="utf-8"))
        if not is_from_wordle_app(message, app_id):
            continue
        try:
            summary = parse_summary(message)
        except SummaryParseError as error:
            errors.append(f"{path.name}: {error}")
            continue
        if summary is not None:
            parsed.append(summary)
    return parsed, errors


def heading(text: str) -> None:
    print(f"\n{text}\n{'-' * len(text)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv()
    parser = argparse.ArgumentParser(description="Print wordbot's stats for the dumped history.")
    parser.add_argument("--channel", default=os.environ.get("WORDLE_CHANNEL_ID"))
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--app-id", default=os.environ.get("WORDLE_APP_ID"))
    parser.add_argument("--as-of", type=date.fromisoformat, help="last game day to count")
    args = parser.parse_args()
    if not args.channel:
        sys.exit("No channel id. Pass --channel or set WORDLE_CHANNEL_ID in .env.")

    parsed, errors = load_summaries(args.raw / args.channel, args.app_id)
    if not parsed:
        sys.exit(f"No summaries found in {args.raw / args.channel}/.")
    summaries = prepare(parsed)
    names = latest_names(summaries)

    def name(key: str) -> str:
        return names.get(key, key)

    heading("History")
    print(f"{len(summaries)} game days, {summaries[0].game_date} to {summaries[-1].game_date}")
    print(f"{len(parsed) - len(summaries)} duplicate summaries dropped")
    print(f"{len(errors)} summaries couldn't be parsed")
    for error in errors[:10]:
        print(f"  {error}")

    streak = group_streak(summaries, args.as_of)
    heading("Group streak")
    print(f"current {streak.current}, longest {streak.longest} (as of {streak.as_of})")
    for b in streak.breaks:
        print(f"  broke after {b.last_day} at {b.length} days; restarted {b.restarted_on}")

    p = participation(summaries, as_of=args.as_of)
    heading("Participation")
    busiest_day, most = p.busiest_day
    print(f"{p.average_players:.1f} players a day on average; most was {most} on {busiest_day}")

    heading("Players")
    stats = sorted(player_stats(summaries, args.as_of).values(), key=lambda s: -s.played)
    print(f"{'player':20} {'games':>5} {'solve':>6} {'avg':>5} {'crowns':>6} {'streak':>8}  1-6, X")
    for s in stats:
        dist = " ".join(str(n) for n in s.distribution.values())
        print(
            f"{name(s.key)[:20]:20} {s.played:5} {s.solve_rate:6.0%} {s.average_guesses:5.2f} "
            f"{s.crowns:6} {s.current_streak:3}/{s.longest_streak:<4}  {dist}"
        )
    unlinked = [s.key for s in stats if s.key.startswith("name:")]
    if unlinked:
        print(f"\nStill name-only (no single ID matched): {', '.join(unlinked)}")

    for period in ("week", "month", "all"):
        rows = average_leaderboard(summaries, period, args.as_of)
        heading(f"Average leaderboard: {period}")
        for r in rows:
            print(f"{r.rank:3}. {name(r.key)[:20]:20} {r.average_guesses:.2f} over {r.played}")
        if not rows:
            print("  nobody has enough games yet")

    heading("Crown leaderboard: all time")
    for r in crown_leaderboard(summaries, as_of=args.as_of):
        print(f"{r.rank:3}. {name(r.key)[:20]:20} {r.crowns} crowns in {r.played} games")


if __name__ == "__main__":
    main()
