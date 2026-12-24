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

DEFAULT_TIMEZONE = "America/Toronto"

# Discord allows 25 choices. Toronto first, then west to east. Winnipeg, Calgary and
# Vancouver are apart from Chicago, Denver and Los Angeles because their clocks no longer
# match all year. A zone missing here can use any listed city with the same time.
TIMEZONE_CHOICES = [
    {"name": "Toronto / New York (Eastern)", "value": "America/Toronto"},
    {"name": "Honolulu", "value": "Pacific/Honolulu"},
    {"name": "Los Angeles / Seattle (US Pacific)", "value": "America/Los_Angeles"},
    {"name": "Vancouver", "value": "America/Vancouver"},
    {"name": "Denver (US Mountain)", "value": "America/Denver"},
    {"name": "Calgary / Edmonton", "value": "America/Edmonton"},
    {"name": "Mexico City", "value": "America/Mexico_City"},
    {"name": "Chicago / Dallas (US Central)", "value": "America/Chicago"},
    {"name": "Winnipeg", "value": "America/Winnipeg"},
    {"name": "Bogotá / Lima", "value": "America/Bogota"},
    {"name": "Halifax (Atlantic)", "value": "America/Halifax"},
    {"name": "St. John's (Newfoundland)", "value": "America/St_Johns"},
    {"name": "São Paulo / Buenos Aires", "value": "America/Sao_Paulo"},
    {"name": "UTC", "value": "UTC"},
    {"name": "London / Dublin / Lisbon", "value": "Europe/London"},
    {"name": "Lagos (West Africa)", "value": "Africa/Lagos"},
    {"name": "Paris / Berlin / Madrid", "value": "Europe/Paris"},
    {"name": "Athens / Helsinki / Kyiv", "value": "Europe/Athens"},
    {"name": "Istanbul / Nairobi / Riyadh", "value": "Europe/Istanbul"},
    {"name": "Dubai", "value": "Asia/Dubai"},
    {"name": "Delhi / Mumbai", "value": "Asia/Kolkata"},
    {"name": "Singapore / Hong Kong / Manila", "value": "Asia/Singapore"},
    {"name": "Tokyo / Seoul", "value": "Asia/Tokyo"},
    {"name": "Sydney / Melbourne", "value": "Australia/Sydney"},
    {"name": "Auckland", "value": "Pacific/Auckland"},
]
TIMEZONE_LABELS = {choice["value"]: choice["name"] for choice in TIMEZONE_CHOICES}


def timezone_label(timezone: str) -> str:
    """'London / Dublin / Lisbon' for Europe/London; the zone's own name if it isn't a choice."""
    return TIMEZONE_LABELS.get(timezone, timezone)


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
                    },
                    {
                        "type": STRING,
                        "name": "timezone",
                        "description": "The server's timezone (leave out for Toronto)",
                        "required": False,
                        "choices": TIMEZONE_CHOICES,
                    },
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
            {
                "type": SUB_COMMAND,
                "name": "forget-me",
                "description": "Delete your Wordle results here and stop counting your games",
            },
            {
                "type": SUB_COMMAND,
                "name": "remember-me",
                "description": "Undo forget-me: count your games here again, with your history",
            },
            {
                "type": SUB_COMMAND,
                "name": "help",
                "description": "What each wordbot command does",
            },
        ],
    },
]
