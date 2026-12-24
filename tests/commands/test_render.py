"""The embeds: dates, the bar graph, and the player card."""

from dataclasses import replace
from datetime import date

import pytest

from wordbot.commands.render import (
    date_range,
    distribution_bars,
    group_embed,
    leaderboard_embed,
    plain,
    player_embed,
    short_name,
)
from wordbot.core.analytics.group import (
    ActivityRow,
    AverageLeaderboard,
    AverageRow,
    CrownLeaderboard,
    CrownRow,
    GroupStreak,
    Participation,
    StreakBreak,
)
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
        "Average guesses": "3.95",
        "Average guesses when solved": "3.79",
        "Crowns (wins)": "10/40",
        "Play streak": "5 now, 12 longest",
        "Solve streak": "9 longest",
    }
    assert graph == f"```\n{distribution_bars(ADA.distribution)}\n```"
    assert embed["footer"]["text"] == (
        "All time · Mon 17 Aug to Sat 19 Dec 2026 · a fail counts as 7 guesses"
    )


def test_a_player_who_never_solved_one_has_no_solved_average():
    embed = player_embed(replace(ADA, average_win_guesses=None), START, END)
    fields = {f["name"]: f["value"] for f in embed["fields"]}
    assert fields["Average guesses when solved"] == "-"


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


def board(rows=(), not_ranked=(), period="week", min_games=3) -> AverageLeaderboard:
    start, end = date(2026, 12, 14), date(2026, 12, 19)
    return AverageLeaderboard(period, start, end, min_games, tuple(rows), tuple(not_ranked))


def row(rank: int, name: str, played: int, average: float, solve_rate: float = 1.0) -> AverageRow:
    return AverageRow(rank, f"name:{name}", name, played, average, solve_rate)


def test_the_leaderboard_matches_the_design_doc():
    embed = leaderboard_embed(
        board(
            rows=[
                row(1, "Ada", 5, 3.4),
                row(2, "Tobi", 4, 3.75),
                row(2, "Kemi", 4, 3.75, 0.75),
                row(4, "Sam", 3, 13 / 3),
            ],
            not_ranked=[("Cy", 2), ("Bo", 1)],
        )
    )
    assert embed["title"] == "Average leaderboard · this week"
    assert embed["description"].splitlines() == [
        "```",
        " #  Player        Avg guesses  Games  Solved",
        " 1  Ada                  3.40      5    100%",
        " 2  Tobi                 3.75      4    100%",
        " 2  Kemi                 3.75      4     75%",
        " 4  Sam                  4.33      3    100%",
        "```",
        "",
        "Not ranked yet: Cy (2 games), Bo (1 game)",
    ]
    assert embed["footer"]["text"] == (
        "Mon 14 Dec to Sat 19 Dec 2026 · 3 games to rank · a fail counts as 7 guesses"
    )


def table_lines(embed: dict) -> list[str]:
    """The rows inside the leaderboard's code block, header first."""
    lines = embed["description"].splitlines()
    return lines[lines.index("```") + 1 : lines.index("```", 1)]


def test_every_table_row_lines_up_with_the_header():
    rows = [row(1, "Ada", 5, 3.4), row(12, "A much longer name", 1000, 7.0, 0.0)]
    lines = table_lines(leaderboard_embed(board(rows)))
    assert {len(line) for line in lines} == {44}  # every row as wide as the header
    header = lines[0]
    for line in lines[1:]:  # numbers end where their column's heading ends
        for heading in ("Avg guesses", "Games", "Solved"):
            end = header.index(heading) + len(heading)
            assert line[end - 1] != " " and (end == len(line) or line[end] == " ")


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Ada", "Ada"),
        ("Twelve chars", "Twelve chars"),
        ("Thirteen char", "Thirteen ch…"),
        ("x_ada_x", "x_ada_x"),  # a code block shows it as typed: no escaping
        ("ada`s", "ada's"),  # a backtick would end the code block
        ("Ada\nBo", "Ada Bo"),
    ],
)
def test_short_names(name, shown):
    assert short_name(name) == shown


@pytest.mark.parametrize(("players", "last"), [(15, "```"), (16, "and 1 more")])
def test_a_long_board_stops_at_15(players, last):
    rows = [row(i, f"p{i}", 5, 3 + i / 100) for i in range(1, players + 1)]
    embed = leaderboard_embed(board(rows))
    table = table_lines(embed)
    assert len(table) == 16  # the header and 15 players
    assert table[-1].startswith("15  p15")
    assert embed["description"].splitlines()[-1] == last


def test_the_longest_possible_board_fits_in_an_embed():
    name = "_" * 32  # Discord's longest display name, and every character needs escaping
    rows = [row(i, name, 1000, 3.5) for i in range(1, 60)]
    embed = leaderboard_embed(board(rows, not_ranked=[(name, 1000)] * 60))
    assert len(embed["description"]) <= 4096  # Discord's limit for a description
    assert embed["description"].count("and ") == 2


def test_every_reply_with_averages_says_what_a_fail_counts_as():
    for embed in (player_embed(ADA, START, END), leaderboard_embed(board())):
        assert embed["footer"]["text"].endswith("a fail counts as 7 guesses")


@pytest.mark.parametrize(
    ("period", "expected"),
    [
        ("week", "Nobody has enough games yet this week."),
        ("month", "Nobody has enough games yet this month."),
        ("all", "Nobody has enough games yet."),
    ],
)
def test_an_empty_board_says_so(period, expected):
    embed = leaderboard_embed(board(not_ranked=[("Cy", 2)], period=period))
    assert embed["description"].splitlines() == [expected, "", "Not ranked yet: Cy (2 games)"]


DEC_1, DEC_19 = date(2026, 12, 1), date(2026, 12, 19)


def group_card(breaks=(), crowns=(), activity=()) -> dict[str, str]:
    """The group card's fields, by name, for made-up numbers."""
    embed = group_embed(
        GroupStreak(current=1, longest=45, as_of=DEC_19, breaks=tuple(breaks)),
        CrownLeaderboard("month", DEC_1, DEC_19, tuple(crowns)),
        Participation("month", DEC_1, DEC_19, 1, ((DEC_1, 1),), 1.0, (DEC_1, 1), tuple(activity)),
    )
    assert embed["footer"]["text"] == "This month · Tue 1 Dec to Sat 19 Dec 2026"
    assert all(1 <= len(f["value"]) <= 1024 for f in embed["fields"])  # Discord's limits
    return {f["name"]: f["value"] for f in embed["fields"]}


def test_streak_breaks_show_their_dates_newest_first_and_stop_at_three():
    breaks = [
        StreakBreak(last_day=date(2026, m, 3), length=m, restarted_on=date(2026, m, 5))
        for m in (8, 9, 10, 11)
    ]
    assert group_card(breaks)["Channel streak (all time)"].splitlines() == [
        "**1 day** now, 45 days longest",
        "Broke at 11 days after Tue 3 Nov 2026, restarted Thu 5 Nov 2026",
        "Broke at 10 days after Sat 3 Oct 2026, restarted Mon 5 Oct 2026",
        "Broke at 9 days after Thu 3 Sep 2026, restarted Sat 5 Sep 2026",
    ]


def test_group_lists_stop_at_five_and_fit_the_longest_names():
    name = "_" * 32
    crowns = [CrownRow(i, f"id:{i}", name, 1000, 1000) for i in range(1, 8)]
    activity = [ActivityRow(f"id:{i}", name, 1000) for i in range(1, 6)]
    fields = group_card(crowns=crowns, activity=activity)
    assert len(fields["Crowns (wins)"].splitlines()) == 6
    assert fields["Crowns (wins)"].endswith("and 2 more")
    assert len(fields["Most active"].splitlines()) == 5


def test_a_period_where_everyone_failed_has_no_crowns():
    fields = group_card()
    assert fields["Crowns (wins)"] == "No crowns yet"
    assert fields["Players"] == "1.0 a day on average\nBusiest: Tue 1 Dec 2026, 1 player"


def test_footers_name_the_timezone_only_when_it_isnt_toronto():
    streak = GroupStreak(current=1, longest=1, as_of=DEC_19, breaks=())
    crowns = CrownLeaderboard("month", DEC_1, DEC_19, ())
    players = Participation("month", DEC_1, DEC_19, 1, ((DEC_1, 1),), 1.0, (DEC_1, 1), ())
    cards = [
        lambda *zone: player_embed(ADA, START, END, *zone),
        lambda *zone: leaderboard_embed(board(), *zone),
        lambda *zone: group_embed(streak, crowns, players, *zone),
    ]
    for card in cards:
        plain_footer = card()["footer"]["text"]
        assert "timezone" not in plain_footer
        assert card("America/Toronto")["footer"]["text"] == plain_footer
        assert card("Europe/London")["footer"]["text"] == (
            f"{plain_footer} · timezone: London / Dublin / Lisbon"
        )
