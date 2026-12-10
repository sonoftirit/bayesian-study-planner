"""Small text helpers shared by the study plan, the calendar and the interfaces."""


def format_date(date):
    """For example "Mon 14 Dec 2026"."""
    return f"{date:%a} {date.day} {date:%b %Y}"


def format_hours(hours):
    """For example "1 hour" or "5 hours"."""
    unit = "hour" if hours == 1 else "hours"
    return f"{hours} {unit}"


def format_minutes(minutes):
    """For example "2 h 30 min", "45 min", "1 h" or "0 min"."""
    if minutes < 0:
        raise ValueError(f"minutes cannot be negative, got {minutes}.")
    hours, rest = divmod(minutes, 60)
    if hours == 0:
        return f"{rest} min"
    if rest == 0:
        return f"{hours} h"
    return f"{hours} h {rest} min"
