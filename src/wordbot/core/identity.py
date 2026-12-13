"""Match players shown as plain text (@name) back to their Discord user IDs.

Discord shows a player as plain text when it can't link the account, for example
after they left the server. The text is the person's display name, the same name
the summary's mention list records for them on days they were linked. So if exactly
one user ID has ever gone by that name, the plain-text player is that user.

If no ID, or more than one, has used the name (display names aren't unique and can
change), the player stays name-only. Splitting one person's stats in two is better
than merging two people into one.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace

from wordbot.core.models import DailySummary, Player, Result


def name_index(summaries: Iterable[DailySummary]) -> dict[str, set[str]]:
    """Every display name seen (casefolded) -> the user IDs that went by it."""
    index: dict[str, set[str]] = defaultdict(set)
    for summary in summaries:
        for user_id, name in summary.display_names.items():
            if name:
                index[name.casefold()].add(user_id)
    return dict(index)


def link_names(summaries: Iterable[DailySummary]) -> list[DailySummary]:
    """Copies of the summaries with each name-only player swapped for their ID, if certain."""
    summaries = list(summaries)
    index = name_index(summaries)

    def resolve(player: Player) -> Player:
        if player.name is None:
            return player
        ids = index.get(player.name.casefold(), set())
        if len(ids) == 1:
            return Player(user_id=next(iter(ids)))
        return player

    linked = []
    for summary in summaries:
        results = tuple(
            Result(player=resolve(r.player), guesses=r.guesses, crowned=r.crowned)
            for r in summary.results
        )
        linked.append(replace(summary, results=results))
    return linked


def latest_names(summaries: Iterable[DailySummary]) -> dict[str, str]:
    """Player key -> the name to show for them: their newest display name, or their @name."""
    names: dict[str, str] = {}
    for summary in sorted(summaries, key=lambda s: s.posted_at):
        for result in summary.results:
            if result.player.name is not None:
                names[result.player.key] = result.player.name
        for user_id, name in summary.display_names.items():
            if name:
                names[Player(user_id=user_id).key] = name
    return names
