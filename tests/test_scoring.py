"""Tests for the points formula."""

import pytest

from app.game import calculate_points


@pytest.mark.parametrize(
    ("is_correct", "elapsed", "time_limit", "expected"),
    [
        (True, 0, 10, 1000),    # instant correct answer
        (True, 10, 10, 500),    # last-second correct answer
        (True, 5, 10, 750),     # halfway
        (True, 12, 10, 500),    # late answers never drop below 500
        (True, -1, 10, 1000),   # clock oddities never go above 1000
        (False, 1, 10, 0),      # wrong answer
    ],
)
def test_calculate_points(is_correct, elapsed, time_limit, expected):
    assert calculate_points(is_correct, elapsed, time_limit) == expected
