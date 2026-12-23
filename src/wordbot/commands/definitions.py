"""What scripts/register_commands.py tells Discord about /wordbot.

Everything is one command, /wordbot, with a subcommand per feature, so wordbot takes
a single name in every server. Run scripts/register_commands.py after changing this.
"""

SUB_COMMAND = 1  # Discord's option type for a subcommand
STRING = 3  # option type: text, here picked from a list of choices
USER = 6  # option type: pick a member of the server
CHANNEL = 7  # option type: pick a channel
GUILD_TEXT = 0  # channel type: an ordinary text channel
CHAT_INPUT = 1  # a slash command typed in the message box

PERIOD_CHOICES = [  # the values are the stats code's names for each period
    {"name": "This week", "value": "week"},
    {"name": "This month", "value": "month"},
    {"name": "All time", "value": "all"},
]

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
            {
                "type": SUB_COMMAND,
                "name": "setup",
                "description": "Register this server's Wordle channel and import its history",
                "options": [
                    {
                        "type": CHANNEL,
                        "name": "channel",
                        "description": "The channel the Wordle app posts its results in",
                        "required": True,
                        "channel_types": [GUILD_TEXT],
                    }
                ],
            },
            {
                "type": SUB_COMMAND,
                "name": "stats",
                "description": "A player's Wordle card: average, streaks, crowns and guesses",
                "options": [
                    {
                        "type": USER,
                        "name": "player",
                        "description": "Whose card to show (leave out for your own)",
                        "required": False,
                    }
                ],
            },
            {
                "type": SUB_COMMAND,
                "name": "leaderboard",
                "description": "Players ranked by average guesses",
                "options": [
                    {
                        "type": STRING,
                        "name": "period",
                        "description": "The days to count (leave out for this week)",
                        "required": False,
                        "choices": PERIOD_CHOICES,
                    }
                ],
            },
            {
                "type": SUB_COMMAND,
                "name": "group",
                "description": "The group's streak, crowns, and who plays",
                "options": [
                    {
                        "type": STRING,
                        "name": "period",
                        "description": "The days to count (leave out for this month)",
                        "required": False,
                        "choices": PERIOD_CHOICES,
                    }
                ],
            },
        ],
    },
]
