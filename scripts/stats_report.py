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


def date_range(start: date | None, end: date | None) -> str:
    """'Mon 7 Dec to Sat 12 Dec 2026', or one date if start and end are the same day."""
    if start is None or end is None:
        return "no data"
    last = f"{end:%a} {end.day} {end:%b %Y}"
    if start == end:
        return last
    first = f"{start:%a} {start.day} {start:%b}" + (
        "" if start.year == end.year else f" {start.year}"
    )
    return f"{first} to {last}"


def games(n: int) -> str:
    return f"{n} game" + ("" if n == 1 else "s")


def percent(part: int, whole: int) -> str:
    return f"{part} ({part / whole:.0%})"


def distribution_bars(distribution: dict[str, int], width: int = 20) -> list[str]:
    most = max(distribution.values()) or 1
    return [
        f"    {label} {'#' * round(count / most * width):<{width}} {count}"
        for label, count in distribution.items()
    ]


def print_player(s) -> None:
    win_avg = f"{s.average_win_guesses:.2f}" if s.average_win_guesses is not None else "-"
    print(f"\n{s.name}")
    print(f"  games played        {s.played}")
    print(f"  solved              {percent(s.solved, s.played)}")
    print(f"  failed              {percent(s.failed, s.played)}")
    print(f"  average guesses     {s.average_guesses:.2f}  (a fail counts as 7)")
    print(f"  average win guesses {win_avg}")
    print(f"  play streak         {s.current_streak} now, {s.longest_streak} longest")
    print(f"  longest win streak  {s.longest_win_streak}")
    print(f"  crowns              {s.crowns}/{s.played}")
    print("  guess distribution")
    for line in distribution_bars(s.distribution):
        print(line)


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

    heading("History")
    print(
        f"{len(summaries)} game days, {date_range(summaries[0].game_date, summaries[-1].game_date)}"
    )
    print(f"{len(parsed) - len(summaries)} duplicate summaries dropped")
    print(f"{len(errors)} summaries couldn't be parsed")
    for error in errors[:10]:
        print(f"  {error}")

    streak = group_streak(summaries, args.as_of)
    heading("Channel streak")
    as_of = date_range(streak.as_of, streak.as_of)
    print(f"current {streak.current}, longest {streak.longest} (as of {as_of})")
    for b in streak.breaks:
        print(f"  broke after {b.last_day} at {b.length} days; restarted {b.restarted_on}")

    heading("Players (all time)")
    stats = sorted(player_stats(summaries, args.as_of).values(), key=lambda s: -s.played)
    for s in stats:
        print_player(s)
    unlinked = [s.name for s in stats if s.key.startswith("name:")]
    if unlinked:
        print(f"\nStill name-only (no single ID matched): {', '.join(unlinked)}")

    for period in ("week", "month", "all"):
        board = average_leaderboard(summaries, period, args.as_of)
        heading(f"Average leaderboard: {period}, {date_range(board.start, board.end)}")
        for r in board.rows:
            print(f"{r.rank:3}. {r.name[:20]:20} {r.average_guesses:.2f} over {games(r.played)}")
        if not board.rows:
            print("  nobody has enough games yet")
        not_ranked = ", ".join(f"{name} ({games})" for name, games in board.not_ranked)
        print(
            f"  needs {games(board.min_games)} to rank"
            + (f"; not ranked: {not_ranked}" if not_ranked else "")
        )

    for period in ("week", "month", "all"):
        board = crown_leaderboard(summaries, period, args.as_of)
        heading(f"Crown leaderboard: {period}, {date_range(board.start, board.end)}")
        for r in board.rows:
            print(f"{r.rank:3}. {r.name[:20]:20} {r.crowns}/{r.played}")
        if not board.rows:
            print("  no crowns yet")

    p = participation(summaries, "all", args.as_of)
    heading(f"Participation: all time, {date_range(p.start, p.end)}")
    busiest_day, most = p.busiest_day
    print(f"{p.average_players:.1f} players a day on average; most was {most} on {busiest_day}")
    print("Most to least active:")
    for row in p.activity:
        print(f"  {row.name[:20]:20} {games(row.games)}")


if __name__ == "__main__":
    main()
