"""/wordbot help: every command in one private reply, for servers new to wordbot.

It reads nothing from DynamoDB, so it answers fast in any server, set up or not.
The list is built from definitions.py, so a new command shows up here by itself;
LINES only adds a short, friendlier line for each one.
"""

from __future__ import annotations

from datetime import datetime

from wordbot.commands.definitions import COMMANDS

# One line per command, in the order help lists them. Options in [] are optional.
LINES = {
    "stats": ("/wordbot stats [player]", "One player's all-time card (yours if you leave it out)"),
    "leaderboard": (
        "/wordbot leaderboard [period]",
        "Players ranked by average guesses (this week by default)",
    ),
    "group": (
        "/wordbot group [period]",
        "Channel streak, crowns (wins) and who plays (this month by default)",
    ),
    "forget-me": ("/wordbot forget-me", "Delete your results here and stop counting your games"),
    "remember-me": ("/wordbot remember-me", "Undo forget-me, with your history"),
    "ping": ("/wordbot ping", "Check that wordbot is running"),
    "help": ("/wordbot help", "This list"),
}
ADMIN_ONLY = {"setup"}  # listed separately, at the end

FOOTER = (
    "Admins: start with `/wordbot setup channel:#wordle`. wordbot reads the Wordle app's "
    "daily summaries in that channel; a fail counts as 7 guesses in averages."
)


def subcommands() -> list[str]:
    """Every /wordbot subcommand, in the order Discord lists them."""
    return [option["name"] for option in COMMANDS[0]["options"]]


def help_text() -> str:
    """The command list: each command and a line on what it does."""
    names = subcommands()
    ordered = [n for n in LINES if n in names] + [
        n for n in names if n not in LINES and n not in ADMIN_ONLY
    ]
    rows = []
    for name in ordered:
        usage, what = LINES.get(name, (f"/wordbot {name}", ""))
        rows.append(f"`{usage}`\n{what}" if what else f"`{usage}`")
    return "**wordbot: Wordle stats for this server**\n\n" + "\n\n".join(rows) + "\n\n" + FOOTER


def run(interaction: dict, now: datetime) -> str:
    return help_text()
