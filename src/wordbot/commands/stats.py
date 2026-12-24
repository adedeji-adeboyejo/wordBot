"""/wordbot stats [player]: one player's all-time card. Leave player out for your own."""

from __future__ import annotations

from datetime import datetime

from wordbot.commands.render import Reply, player_embed
from wordbot.commands.server import NOT_IN_A_SERVER, NOT_SET_UP, load_server, option_value
from wordbot.core.analytics import period_bounds, player_stats
from wordbot.core.models import Player

NO_RESULTS = "No Wordle results for that player yet."


def run(interaction: dict, now: datetime) -> Reply:
    guild_id = interaction.get("guild_id")
    if not guild_id:
        return Reply(NOT_IN_A_SERVER, private=True)
    user_id = option_value(interaction, "player") or interaction["member"]["user"]["id"]

    server = load_server(guild_id)
    if server is None:
        return Reply(NOT_SET_UP, private=True)
    stats = player_stats(server.summaries).get(Player(user_id=user_id).key)
    if stats is None:
        return Reply(NO_RESULTS, private=True, items=server.items)

    start, end = period_bounds(server.summaries, "all")
    return Reply(embed=player_embed(stats, start, end, server.timezone), items=server.items)
