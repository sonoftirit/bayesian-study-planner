"""Checks the small text helpers shared by the planner's outputs."""

import datetime

import pytest

from planner.formatting import format_date, format_hours, format_minutes


@pytest.mark.parametrize(
    ("date", "text"),
    [
        (datetime.date(2026, 11, 30), "Mon 30 Nov 2026"),
        # A one-digit day has no leading zero.
        (datetime.date(2026, 12, 3), "Thu 3 Dec 2026"),
        (datetime.date(2027, 1, 1), "Fri 1 Jan 2027"),
    ],
)
def test_format_date(date, text):
    assert format_date(date) == text


@pytest.mark.parametrize(
    ("hours", "text"), [(1, "1 hour"), (2, "2 hours"), (5, "5 hours")]
)
def test_format_hours(hours, text):
    assert format_hours(hours) == text


@pytest.mark.parametrize(
    ("minutes", "text"),
    [
        (0, "0 min"),
        (15, "15 min"),
        (45, "45 min"),
        (60, "1 h"),
        (150, "2 h 30 min"),
        (300, "5 h"),
    ],
)
def test_format_minutes(minutes, text):
    assert format_minutes(minutes) == text


def test_negative_minutes_are_rejected():
    with pytest.raises(ValueError, match="cannot be negative"):
        format_minutes(-15)
