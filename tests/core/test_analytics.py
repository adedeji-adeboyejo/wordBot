"""Stats tests. Most use a small made-up history so every number can be checked by hand.

HISTORY (no summary on 4 Nov: nobody played, so the group streak broke)

    day     streak  results
    1 Nov   10      a 3 (crown)   b 4           c X
    2 Nov   11      a 2 (crown)   b 2 (crown)
    3 Nov   12      a 5           c 4 (crown)
    5 Nov   1       b 3 (crown)   @dee 6
    6 Nov   2       a X           b 4 (crown)
"""

from dataclasses import replace
from datetime import date

import pytest
from builders import day, fixture_summaries

from wordbot.core.analytics import (
    average_leaderboard,
    crown_leaderboard,
    group_streak,
    participation,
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


def test_window_keeps_the_last_7_or_30_days():
    history = [day("2026-10-07", {"a": 4}), day("2026-10-30", {"a": 4}), *HISTORY]
    as_of = date(2026, 11, 6)

    assert [s.game_date for s in window(history, "week", as_of)][0] == date(2026, 11, 1)
    assert [s.game_date for s in window(history, "month", as_of)][0] == date(2026, 10, 30)
    assert len(window(history, "all", as_of)) == 7


# --- player stats ------------------------------------------------------------


def test_player_stats_for_a_regular():
    a = player_stats(HISTORY)["id:a"]

    assert (a.played, a.solved, a.solve_rate) == (4, 3, 0.75)
    assert a.average_guesses == pytest.approx(4.25)  # (3 + 2 + 5 + 7) / 4: a fail counts as 7
    assert a.average_when_solved == pytest.approx(10 / 3)
    assert a.distribution == {"1": 0, "2": 1, "3": 1, "4": 0, "5": 1, "6": 0, "X": 1}
    assert a.crowns == 2
    assert (a.first_played, a.last_played) == (date(2026, 11, 1), date(2026, 11, 6))


def test_play_streaks_count_days_in_a_row():
    stats = player_stats(HISTORY)

    assert (stats["id:a"].current_streak, stats["id:a"].longest_streak) == (1, 3)
    assert (stats["id:b"].current_streak, stats["id:b"].longest_streak) == (2, 2)
    assert (stats["id:c"].current_streak, stats["id:c"].longest_streak) == (0, 1)


def test_streaks_are_measured_up_to_as_of():
    stats = player_stats(HISTORY, as_of=date(2026, 11, 3))
    assert stats["id:a"].current_streak == 3
    assert stats["id:a"].played == 3  # later days are ignored


def test_player_who_never_solved():
    history = [day("2026-11-01", {"z": None}), day("2026-11-02", {"z": None})]
    z = player_stats(history)["id:z"]

    assert (z.solve_rate, z.average_guesses, z.average_when_solved, z.crowns) == (0, 7, None, 0)


# --- group stats -------------------------------------------------------------


def test_average_leaderboard_needs_minimum_games():
    rows = average_leaderboard(HISTORY, min_games=2)

    assert [(r.rank, r.key, r.played) for r in rows] == [
        (1, "id:b", 4),
        (2, "id:a", 4),
        (3, "id:c", 2),
    ]
    assert rows[0].average_guesses == pytest.approx(3.25)


def test_average_leaderboard_shares_a_rank_on_a_tie():
    history = [
        day("2026-11-01", {"a": 3, "b": 3, "c": 4}),
        day("2026-11-02", {"a": 3, "b": 3, "c": 4}),
    ]
    rows = average_leaderboard(history, min_games=1)
    assert [(r.rank, r.key) for r in rows] == [(1, "id:a"), (1, "id:b"), (3, "id:c")]


def test_week_leaderboard_ignores_older_days():
    history = [day("2026-10-20", {"c": 1}), *HISTORY]
    rows = average_leaderboard(history, period="week", min_games=1)
    assert [r.key for r in rows][-1] == "name:dee"  # c's old 1/6 doesn't count this week
    assert next(r for r in rows if r.key == "id:c").played == 2


def test_crown_leaderboard():
    rows = crown_leaderboard(HISTORY)
    assert [(r.rank, r.key, r.crowns, r.played) for r in rows] == [
        (1, "id:b", 3, 4),
        (2, "id:a", 2, 4),
        (3, "id:c", 1, 2),
    ]  # dee has no crowns, so isn't listed


def test_group_streak_and_its_break():
    streak = group_streak(HISTORY)

    assert (streak.current, streak.longest, streak.as_of) == (2, 12, date(2026, 11, 6))
    assert streak.breaks == (
        StreakBreak(last_day=date(2026, 11, 3), length=12, restarted_on=date(2026, 11, 5)),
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
        StreakBreak(last_day=date(2026, 11, 1), length=5, restarted_on=date(2026, 11, 4)),
    )


def test_participation():
    p = participation(HISTORY)

    assert p.days == 5
    assert p.players_per_day[0] == (date(2026, 11, 1), 3)
    assert p.average_players == pytest.approx(11 / 5)
    assert p.busiest_day == (date(2026, 11, 1), 3)
    assert p.games_by_player == (("id:a", 4), ("id:b", 4), ("id:c", 2), ("name:dee", 1))


def test_empty_history():
    assert player_stats([]) == {}
    assert average_leaderboard([]) == []
    assert group_streak([]).current == 0
    assert participation([]).days == 0


# --- the real fixtures -------------------------------------------------------


def test_real_group_streak_never_broke_from_august_to_november():
    # 2 days on 16 Aug, 20 on 3 Sep, 78 on 31 Oct, 108 on 30 Nov: each gap matches the
    # days between, which also confirms the parser's game-day rule
    streak = group_streak(prepare(fixture_summaries()))
    assert (streak.current, streak.longest, streak.breaks) == (108, 108, ())


def test_real_player_stats_include_days_shown_as_a_plain_name():
    player5 = player_stats(prepare(fixture_summaries()))["id:100000000000000005"]

    assert player5.played == 4  # including 3 Sep, where they appear as @player5
    assert player5.crowns == 3
    assert player5.average_guesses == pytest.approx((4 + 5 + 3 + 5) / 4)
