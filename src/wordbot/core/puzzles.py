"""Convert between calendar days and Wordle puzzle numbers.

Wordle numbers its puzzles by days since 19 June 2021, which was puzzle #0.
So 15 March 2024 was puzzle #1000, which the tests check.
"""

from datetime import date, timedelta

WORDLE_EPOCH = date(2021, 6, 19)  # puzzle #0


def puzzle_number(day: date) -> int:
    """The puzzle number played on this day."""
    return (day - WORDLE_EPOCH).days


def puzzle_date(number: int) -> date:
    """The day this puzzle number was played."""
    return WORDLE_EPOCH + timedelta(days=number)
