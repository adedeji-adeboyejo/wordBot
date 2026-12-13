"""Stats tests. Most use a small made-up history so every number can be checked by hand.

HISTORY (no summary on 4 Nov: nobody played, so the group streak broke)

    day          streak  results
    Sun 1 Nov    10      a 3 (crown)   b 4           c X
    Mon 2 Nov    11      a 2 (crown)   b 2 (crown)
    Tue 3 Nov    12      a 5           c 4 (crown)
    Thu 5 Nov    1       b 3 (crown)   @dee 6
    Fri 6 Nov    2       a X           b 4 (crown)

The calendar week of 6 Nov starts on Monday 2 Nov, so week stats leave out 1 Nov.
"""

from dataclasses import replace
from datetime import date

import pytest
from builders import day, fixture_summaries

from wordbot.core.analytics import (
    average_leaderboard,
    crown_leaderboard,
    group_streak,
    minimum_games,
    participation,
    period_bounds,
    player_stats,
    prepare,
    window,
)
from wordbot.core.analytics.group import StreakBreak

HISTORY = [
    day("2026-11-01", {"a": 3, "b": 4, "c": None}, streak=10),
    day("2026-11-02", {"a": 2, "b": 2}, streak=11),
    day("2026-11-03", {"a": 5, "c": 4}, streak=12),
    day("2026-11-05", {"b": 3, "@dee": 6}, streak=1),
    day("2026-11-06", {"a": None, "b": 4}, streak=2),
]


def d(text: str) -> date:
    return date.fromisoformat(text)


# --- preparing the history ---------------------------------------------------


def test_prepare_sorts_and_keeps_one_summary_per_day():
    early = day("2026-11-02", {"a": 2})
    late = day("2026-11-02", {"a": 2, "b": 4})
    late = replace(late, message_id="later", posted_at=late.posted_at.replace(hour=20))

    prepared = prepare([HISTORY[2], early, late, HISTORY[0]])

    assert [s.game_date.day for s in prepared] == [1, 2, 3]
    assert prepared[1].message_id == "later"  # the newest post for a day wins


def test_prepare_links_plain_names():
    history = [
        day("2026-11-01", {"7": 4}, display_names={"7": "dee"}),
        day("2026-11-02", {"@dee": 3}),
    ]
    assert player_stats(prepare(history))["id:7"].played == 2


# --- calendar periods --------------------------------------------------------


def test_a_week_runs_from_monday_and_a_month_from_the_1st():
    history = [day("2026-10-07", {"a": 4}), *HISTORY]

    assert period_bounds(history, "week", d("2026-11-06")) == (d("2026-11-02"), d("2026-11-06"))
    assert period_bounds(history, "week", d("2026-11-08")) == (d("2026-11-02"), d("2026-11-08"))
    assert period_bounds(history, "week", d("2026-11-09")) == (d("2026-11-09"), d("2026-11-09"))
    assert period_bounds(history, "month", d("2026-11-06")) == (d("2026-11-01"), d("2026-11-06"))
    assert period_bounds(history, "all", d("2026-11-06")) == (d("2026-10-07"), d("2026-11-06"))
    assert period_bounds([], "week") is None


def test_window_keeps_only_the_period():
    assert [s.game_date.day for s in window(HISTORY, "week")] == [2, 3, 5, 6]  # Mon to Fri
    assert len(window(HISTORY, "month")) == 5


def test_minimum_games_is_half_the_days_so_far_up_to_a_cap():
    monday = d("2026-11-02")
    assert minimum_games("week", monday, monday) == 1
    assert minimum_games("week", monday, d("2026-11-06")) == 3  # 5 days
    assert minimum_games("week", monday, d("2026-11-08")) == 4  # full week
    assert minimum_games("month", d("2026-11-01"), d("2026-11-06")) == 3
    assert minimum_games("month", d("2026-11-01"), d("2026-11-30")) == 12  # capped
    assert minimum_games("all", d("2026-08-15"), d("2026-12-12")) == 20  # capped


# --- player stats ------------------------------------------------------------


def test_player_stats_for_a_regular():
    a = player_stats(HISTORY)["id:a"]

    assert a.name == "a"  # no display name in this history, so the ID is shown
    assert (a.played, a.solved, a.solve_rate) == (4, 3, 0.75)
    assert (a.failed, a.fail_rate) == (1, 0.25)
    assert a.average_guesses == pytest.approx(4.25)  # (3 + 2 + 5 + 7) / 4: a fail counts as 7
    assert a.average_win_guesses == pytest.approx(10 / 3)
    assert a.distribution == {"1": 0, "2": 1, "3": 1, "4": 0, "5": 1, "6": 0, "X": 1}
    assert (a.crowns, a.played) == (2, 4)
    assert (a.first_played, a.last_played) == (d("2026-11-01"), d("2026-11-06"))


def test_player_name_is_the_newest_display_name():
    history = [
        day("2026-11-01", {"7": 4}, display_names={"7": "Kemi"}),
        day("2026-11-02", {"7": 3}, display_names={"7": "Kemi A"}),
    ]
    assert player_stats(history)["id:7"].name == "Kemi A"


def test_play_streaks_count_days_in_a_row():
    stats = player_stats(HISTORY)

    assert (stats["id:a"].current_streak, stats["id:a"].longest_streak) == (1, 3)
    assert (stats["id:b"].current_streak, stats["id:b"].longest_streak) == (2, 2)
    assert (stats["id:c"].current_streak, stats["id:c"].longest_streak) == (0, 1)


def test_win_streaks_end_on_a_fail_or_a_missed_day():
    stats = player_stats(HISTORY)

    assert stats["id:a"].longest_win_streak == 3  # 1-3 Nov, then a fail on 6 Nov
    assert stats["id:b"].longest_win_streak == 2  # 1-2 Nov and 5-6 Nov: 4 Nov was missed
    assert stats["id:c"].longest_win_streak == 1


def test_streaks_are_measured_up_to_as_of():
    stats = player_stats(HISTORY, as_of=d("2026-11-03"))
    assert stats["id:a"].current_streak == 3
    assert stats["id:a"].played == 3  # later days are ignored


def test_player_who_never_solved():
    history = [day("2026-11-01", {"z": None}), day("2026-11-02", {"z": None})]
    z = player_stats(history)["id:z"]

    assert (z.solve_rate, z.fail_rate, z.average_guesses) == (0, 1, 7)
    assert (z.average_win_guesses, z.longest_win_streak, z.crowns) == (None, 0, 0)


# --- leaderboards ------------------------------------------------------------


def test_all_time_leaderboard_with_its_dates_and_minimum():
    board = average_leaderboard(HISTORY)  # 6 days so far, so 3 games are needed

    assert (board.start, board.end, board.min_games) == (d("2026-11-01"), d("2026-11-06"), 3)
    assert [(r.rank, r.name, r.played) for r in board.rows] == [(1, "b", 4), (2, "a", 4)]
    assert board.rows[0].average_guesses == pytest.approx(3.25)
    assert board.not_ranked == (("c", 2), ("dee", 1))


def test_week_leaderboard_starts_on_monday():
    board = average_leaderboard(HISTORY, period="week")  # Mon 2 to Fri 6 Nov: 3 games needed

    assert (board.start, board.end, board.min_games) == (d("2026-11-02"), d("2026-11-06"), 3)
    assert [(r.name, r.played) for r in board.rows] == [("b", 3), ("a", 3)]
    assert board.rows[1].average_guesses == pytest.approx((2 + 5 + 7) / 3)
    assert board.not_ranked == (("c", 1), ("dee", 1))


def test_players_below_the_minimum_are_listed_most_games_first():
    history = [
        day("2026-11-02", {"a": 3, "z": 4, "m": 4}),
        day("2026-11-03", {"z": 4, "m": 4}),
        day("2026-11-04", {"m": 4}),
    ]
    board = average_leaderboard(history, min_games=3)
    assert [r.name for r in board.rows] == ["m"]
    assert board.not_ranked == (("z", 2), ("a", 1))


def test_leaderboard_shares_a_rank_on_a_tie():
    history = [
        day("2026-11-02", {"a": 3, "b": 3, "c": 4}),
        day("2026-11-03", {"a": 3, "b": 3, "c": 4}),
    ]
    board = average_leaderboard(history, min_games=1)
    assert [(r.rank, r.key) for r in board.rows] == [(1, "id:a"), (1, "id:b"), (3, "id:c")]


def test_crown_leaderboard():
    board = crown_leaderboard(HISTORY)
    assert (board.start, board.end) == (d("2026-11-01"), d("2026-11-06"))
    assert [(r.rank, r.name, r.crowns, r.played) for r in board.rows] == [
        (1, "b", 3, 4),
        (2, "a", 2, 4),
        (3, "c", 1, 2),
    ]  # dee has no crowns, so isn't listed


def test_week_crown_tie_goes_to_fewer_games():
    rows = crown_leaderboard(HISTORY, period="week").rows
    # b: 3 crowns; a and c: 1 each, but c needed 1 game and a needed 3
    assert [(r.rank, r.name, r.crowns, r.played) for r in rows] == [
        (1, "b", 3, 3),
        (2, "c", 1, 1),
        (2, "a", 1, 3),
    ]


# --- group streak ------------------------------------------------------------


def test_group_streak_and_its_break():
    streak = group_streak(HISTORY)

    assert (streak.current, streak.longest, streak.as_of) == (2, 12, d("2026-11-06"))
    assert streak.breaks == (
        StreakBreak(last_day=d("2026-11-03"), length=12, restarted_on=d("2026-11-05")),
    )


def test_missing_days_in_the_archive_are_not_a_break():
    # The streak went 5 -> 8 over three days, so it held; we just don't have those posts
    history = [day("2026-11-01", {"a": 3}, streak=5), day("2026-11-04", {"a": 3}, streak=8)]
    assert group_streak(history).breaks == ()


def test_a_break_hidden_inside_missing_days_is_found():
    # 5 on 1 Nov, then 7 on 10 Nov: had it held it would be 14, so it broke and
    # restarted on 4 Nov, even though the number went up
    history = [day("2026-11-01", {"a": 3}, streak=5), day("2026-11-10", {"a": 3}, streak=7)]
    assert group_streak(history).breaks == (
        StreakBreak(last_day=d("2026-11-01"), length=5, restarted_on=d("2026-11-04")),
    )


# --- participation -----------------------------------------------------------


def test_participation():
    p = participation(HISTORY)

    assert (p.start, p.end, p.days) == (d("2026-11-01"), d("2026-11-06"), 5)
    assert p.players_per_day[0] == (d("2026-11-01"), 3)
    assert p.average_players == pytest.approx(11 / 5)
    assert p.busiest_day == (d("2026-11-01"), 3)
    assert [(r.name, r.games) for r in p.activity] == [("a", 4), ("b", 4), ("c", 2), ("dee", 1)]


def test_participation_for_a_week():
    p = participation(HISTORY, period="week")
    assert (p.start, p.days, p.busiest_day) == (d("2026-11-02"), 4, (d("2026-11-02"), 2))


def test_empty_history():
    assert player_stats([]) == {}
    assert average_leaderboard([]).rows == ()
    assert crown_leaderboard([]).start is None
    assert group_streak([]).current == 0
    assert participation([]).days == 0


# --- the real fixtures -------------------------------------------------------


def test_real_group_streak_never_broke():
    # Each fixture's streak number is the previous one plus the days between them
    # (2 on 16 Aug, 20 on 3 Sep, 78 on 31 Oct, 108 on 30 Nov), which also confirms the
    # parser's game-day rule. Checked as rules, not fixed numbers, so adding a newer
    # fixture keeps this passing. A fixture from a day the streak really broke would
    # fail the first assert: then list that break here instead.
    summaries = prepare(fixture_summaries())
    streak = group_streak(summaries)

    assert streak.breaks == ()
    assert streak.current == summaries[-1].group_streak  # the newest fixture's number
    assert streak.longest == streak.current  # with no break, today's streak is the longest


def test_real_player_stats_include_days_shown_as_a_plain_name():
    player5 = player_stats(prepare(fixture_summaries()))["id:100000000000000005"]

    assert player5.name == "player5"
    assert player5.played == 4  # including 3 Sep, where they appear as @player5
    assert player5.crowns == 3
    assert player5.average_guesses == pytest.approx((4 + 5 + 3 + 5) / 4)
