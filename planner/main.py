"""Command-line program: recommend today's study action and add it to the calendar.

Usage:
    python -m planner.main                        # answer a few questions
    python -m planner.main --scenario struggling  # run a predefined student
"""

import argparse
import datetime
from zoneinfo import ZoneInfo

from planner.calendar_client import (
    EVENT_TYPES,
    STUDY_START,
    TIME_ZONE,
    create_event_for_action,
)
from planner.decision import best_action
from planner.network import CONCEPTS, difficulty_node
from planner.scenarios import SCENARIOS

FEW_DAYS_MAX = 3  # "Few" days left means the exam is at most 3 days away


# --- Turning answers into evidence -------------------------------------------


def vancouver_today():
    """Today's date in Vancouver, whatever time zone the computer is set to."""
    return datetime.datetime.now(ZoneInfo(TIME_ZONE)).date()


def days_left_state(exam_date, today):
    """Return "Few" if the exam is at most FEW_DAYS_MAX days away, else "Many"."""
    days = (exam_date - today).days
    if days < 0:
        raise ValueError("The exam date cannot be in the past.")
    return "Few" if days <= FEW_DAYS_MAX else "Many"


def parse_exam_date(text, today):
    """Read a YYYY-MM-DD date that is today or later."""
    try:
        exam_date = datetime.date.fromisoformat(text.strip())
    except ValueError:
        # Python's own message ("Invalid isoformat string") is not helpful.
        raise ValueError(
            f"Type the date as YYYY-MM-DD, for example {today.isoformat()}."
        ) from None
    if exam_date < today:
        raise ValueError("The exam date cannot be in the past.")
    return exam_date


def parse_difficulty(text):
    """Read "easy" or "hard" (or just "e" / "h"), in any capitalisation."""
    answers = {"easy": "Easy", "e": "Easy", "hard": "Hard", "h": "Hard"}
    answer = text.strip().lower()
    if answer not in answers:
        raise ValueError('Type "easy" or "hard".')
    return answers[answer]


def parse_yes_no(text):
    """Read a yes/no answer as True or False."""
    answer = text.strip().lower()
    if answer in ("y", "yes"):
        return True
    if answer in ("n", "no"):
        return False
    raise ValueError('Type "y" or "n".')


def ask(question, parse):
    """Ask until `parse` accepts the answer, explaining each mistake."""
    while True:
        try:
            return parse(input(question))
        except ValueError as error:
            print(f"  {error}")


def collect_evidence(today):
    """Ask for the exam date and each concept's difficulty.

    Returns the evidence for the network and the number of days until the exam.
    """
    exam_date = ask("Exam date (YYYY-MM-DD): ", lambda t: parse_exam_date(t, today))
    evidence = {
        difficulty_node(concept): ask(
            f"How hard is concept {concept} for you? (easy/hard): ", parse_difficulty
        )
        for concept in CONCEPTS
    }
    evidence["DaysLeft"] = days_left_state(exam_date, today)
    return evidence, (exam_date - today).days


# --- Showing the result ------------------------------------------------------


def describe_days(days_until):
    if days_until == 0:
        return "the exam is today"
    unit = "day" if days_until == 1 else "days"
    return f"{days_until} {unit} until the exam"


def describe_event(action):
    """How the action will appear in the calendar, in words."""
    event_type = EVENT_TYPES[action]
    if event_type.hours is None:
        return f'all-day "{event_type.title}" today'
    unit = "hour" if event_type.hours == 1 else "hours"
    return (
        f'"{event_type.title}", {event_type.hours} {unit} '
        f"from {STUDY_START:%H:%M} today"
    )


def format_report(evidence, decision, days_until=None):
    """The evidence, the expected utility of every action, and the choice."""
    lines = ["", "Evidence"]
    for variable, state in evidence.items():
        if variable == "DaysLeft" and days_until is not None:
            state = f"{state} ({describe_days(days_until)})"
        lines.append(f"  {variable:<14}{state}")

    lines += ["", "Expected utility (out of 100)"]
    for action, eu in decision.expected_utilities.items():
        marker = "  <- best" if action == decision.action else ""
        lines.append(f"  {action:<9}{eu:6.2f}{marker}")

    lines += [
        "",
        f"Recommendation: {decision.action} ({describe_event(decision.action)})",
    ]
    return "\n".join(lines)


# --- Calendar ----------------------------------------------------------------


def add_to_calendar(action, date):
    """Create the event and report the outcome. Returns the exit code."""
    try:
        event = create_event_for_action(action, date)
    except FileNotFoundError:
        print(
            "Could not add the event: credentials.json was not found. "
            'See "Set up Google Calendar access" in the README.'
        )
        return 1
    except Exception as error:
        # Many different things can fail here (no internet, a cancelled
        # login, an error from Google). They all mean the same to the user:
        # the event was not added. Report it instead of crashing.
        print(f"Could not add the event ({type(error).__name__}): {error}")
        return 1
    print(f"Added to your Study Planner calendar: {event['htmlLink']}")
    return 0


# --- Program -----------------------------------------------------------------


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="python -m planner.main",
        description="Recommend today's study action and add it to Google Calendar.",
    )
    parser.add_argument(
        "--scenario",
        choices=SCENARIOS,
        help="run a predefined student instead of answering questions",
    )
    return parser.parse_args(argv)


def main(argv=None):
    """Run the planner. Returns the exit code (0 means success)."""
    args = parse_args(argv)
    today = vancouver_today()
    try:
        if args.scenario:
            print(f"Scenario: {args.scenario} student")
            evidence, days_until = dict(SCENARIOS[args.scenario]), None
        else:
            evidence, days_until = collect_evidence(today)

        decision = best_action(evidence)
        print(format_report(evidence, decision, days_until))
        print()

        if ask("Add this to Google Calendar? (y/n): ", parse_yes_no):
            return add_to_calendar(decision.action, today)
        print("Nothing was added to your calendar.")
        return 0
    except KeyboardInterrupt, EOFError:
        # Ctrl+C, or the input ran out: stop quietly instead of a traceback.
        print("\nCancelled.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
