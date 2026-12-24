"""/wordbot leaderboard [period]: players ranked by average guesses. This week by default."""

from __future__ import annotations

from datetime import datetime

from wordbot.commands.render import Reply, leaderboard_embed
from wordbot.commands.server import NOT_IN_A_SERVER, NOT_SET_UP, load_server, option_value
from wordbot.core.analytics import average_leaderboard

DEFAULT_PERIOD = "week"


def run(interaction: dict, now: datetime) -> Reply:
    guild_id = interaction.get("guild_id")
    if not guild_id:
        return Reply(NOT_IN_A_SERVER, private=True)
    server = load_server(guild_id)
    if server is None:
        return Reply(NOT_SET_UP, private=True)
    board = average_leaderboard(
        server.summaries, option_value(interaction, "period") or DEFAULT_PERIOD
    )
    return Reply(embed=leaderboard_embed(board, server.timezone), items=server.items)
