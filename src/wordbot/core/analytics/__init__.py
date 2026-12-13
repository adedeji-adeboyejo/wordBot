"""Stats computed from a list of DailySummary objects. Pure Python: no AWS, no network.

Typical use:

    summaries = prepare(parsed)          # sort, one per day, link plain names
    player_stats(summaries)["id:123"]    # one player's numbers
    average_leaderboard(summaries, period="week")
"""

from wordbot.core.analytics.group import (
    average_leaderboard,
    crown_leaderboard,
    group_streak,
    participation,
)
from wordbot.core.analytics.history import FAIL_SCORE, prepare, window
from wordbot.core.analytics.players import player_stats

__all__ = [
    "FAIL_SCORE",
    "average_leaderboard",
    "crown_leaderboard",
    "group_streak",
    "participation",
    "player_stats",
    "prepare",
    "window",
]
