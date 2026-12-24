"""/wordbot group [period]: the channel streak, crowns and who plays. This month by default."""

from __future__ import annotations

from datetime import datetime

from wordbot.commands.render import Reply, group_embed
from wordbot.commands.server import NOT_IN_A_SERVER, NOT_SET_UP, load_server, option_value
from wordbot.core.analytics import crown_leaderboard, group_streak, participation

DEFAULT_PERIOD = "month"
NO_RESULTS = "No Wordle results for this server yet."


def run(interaction: dict, now: datetime) -> Reply:
    guild_id = interaction.get("guild_id")
    if not guild_id:
        return Reply(NOT_IN_A_SERVER, private=True)
    server = load_server(guild_id)
    if server is None:
        return Reply(NOT_SET_UP, private=True)
    if not server.summaries:
        return Reply(NO_RESULTS, private=True, items=server.items)

    period = option_value(interaction, "period") or DEFAULT_PERIOD
    embed = group_embed(
        group_streak(server.summaries),  # always all time: a streak doesn't stop at a month
        crown_leaderboard(server.summaries, period),
        participation(server.summaries, period),
        server.timezone,
    )
    return Reply(embed=embed, items=server.items)
