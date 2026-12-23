"""The embeds: dates, the bar graph, and the player card."""

from dataclasses import replace
from datetime import date

import pytest

from wordbot.commands.render import date_range, distribution_bars, plain, player_embed
from wordbot.core.analytics.players import PlayerStats

START, END = date(2026, 8, 17), date(2026, 12, 19)

ADA = PlayerStats(
    key="id:1",
    name="Ada",
    played=40,
    solved=38,
    solve_rate=0.95,
    failed=2,
    fail_rate=0.05,
    average_guesses=3.95,
    average_win_guesses=3.79,
    distribution={"1": 0, "2": 3, "3": 14, "4": 12, "5": 7, "6": 2, "X": 2},
    crowns=10,
    current_streak=5,
    longest_streak=12,
    longest_win_streak=9,
    first_played=START,
    last_played=END,
)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2026, 12, 14), date(2026, 12, 19), "Mon 14 Dec to Sat 19 Dec 2026"),
        (date(2026, 12, 28), date(2027, 1, 3), "Mon 28 Dec 2026 to Sun 3 Jan 2027"),
        (date(2026, 12, 1), date(2026, 12, 1), "Tue 1 Dec 2026"),
    ],
)
def test_date_range(start, end, expected):
    assert date_range(start, end) == expected


def test_the_bar_graph_matches_the_design_doc():
    assert distribution_bars(ADA.distribution).splitlines() == [
        "1                      0",
        "2  ███                 3",
        "3  ██████████████      14",
        "4  ████████████        12",
        "5  ███████             7",
        "6  ██                  2",
        "X  ██                  2",
    ]


def test_long_bars_shrink_to_fit_but_never_vanish():
    lines = distribution_bars({"3": 400, "4": 200, "5": 1, "6": 0}).splitlines()
    assert [line.count("█") for line in lines] == [19, 10, 1, 0]
    assert [line.split()[-1] for line in lines] == ["400", "200", "1", "0"]


def test_the_player_card():
    embed = player_embed(ADA, START, END)
    fields = {f["name"]: f["value"] for f in embed["fields"]}
    graph = fields.pop("Guess distribution")

    assert embed["title"] == "Ada's Wordle stats"
    assert fields == {
        "Games": "40",
        "Solved": "38 (95%)",
        "Failed": "2 (5%)",
        "Average": "3.95",
        "Win average": "3.79",
        "Crowns": "10/40",
        "Play streak": "5 now, 12 longest",
        "Win streak": "9 longest",
    }
    assert graph == f"```\n{distribution_bars(ADA.distribution)}\n```"
    assert embed["footer"]["text"] == (
        "All time · Mon 17 Aug to Sat 19 Dec 2026 · a fail counts as 7"
    )


def test_a_player_who_never_solved_one_has_no_win_average():
    embed = player_embed(replace(ADA, average_win_guesses=None), START, END)
    assert {f["name"]: f["value"] for f in embed["fields"]}["Win average"] == "-"


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Ada", "Ada"),
        ("x_ada_x", r"x\_ada\_x"),
        ("**Ada**", r"\*\*Ada\*\*"),
        ("<@123>", r"\<@123\>"),
        ("Ada\nBo", "Ada Bo"),
    ],
)
def test_names_show_as_typed(name, shown):
    assert plain(name) == shown
