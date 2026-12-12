from datetime import date

from wordbot.core.puzzles import WORDLE_EPOCH, puzzle_date, puzzle_number


def test_epoch_is_puzzle_zero():
    assert puzzle_number(WORDLE_EPOCH) == 0


def test_puzzle_1000_was_15_march_2024():
    assert puzzle_number(date(2024, 3, 15)) == 1000
    assert puzzle_date(1000) == date(2024, 3, 15)


def test_round_trip():
    day = date(2026, 11, 30)
    assert puzzle_date(puzzle_number(day)) == day
