"""What scripts/register_commands.py tells Discord about /wordbot.

Everything is one command, /wordbot, with a subcommand per feature, so wordbot takes
a single name in every server. Phase 2 has only ping; stats, leaderboard, group and
setup are added here as each one is built.
"""

SUB_COMMAND = 1  # Discord's option type for a subcommand
CHAT_INPUT = 1  # a slash command typed in the message box

COMMANDS = [
    {
        "name": "wordbot",
        "type": CHAT_INPUT,
        "description": "Wordle stats for this server",
        "options": [
            {
                "type": SUB_COMMAND,
                "name": "ping",
                "description": "Check that wordbot is up, and how fast it answers",
            },
        ],
    },
]
