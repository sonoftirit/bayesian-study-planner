"""Command-line program: plan today's study for an exam and add it to the calendar.

Usage:
    python -m planner.main                        # answer a few questions
    python -m planner.main --scenario struggling  # run a predefined student

The questions are the course name, the exam date and the exam topics, each
with a name and how hard it is for you.
"""

import argparse
import datetime
from functools import partial

from planner.calendar_client import (
    EVENT_TYPES,
    STUDY_START,
    add_plan_to_calendar,
    describe_calendar_error,
)
from planner.formatting import format_date, format_hours
from planner.network import MAX_TOPICS, MIN_TOPICS, allowed_topic_counts
from planner.scenarios import ALL_SCENARIOS
from planner.study_plan import (
    FEW_DAYS_MAX,
    Topic,
    clean_course_name,
    clean_topic_name,
    format_minutes,
    make_plan,
    plan_from_evidence,
    vancouver_today,
)

# Not used in this module any more. It used to live here, so it is still
# offered from here for older imports; today only the tests import it this
# way. The "as" marks it as a deliberate re-export.
from planner.study_plan import days_left_state as days_left_state

# --- Reading answers ---------------------------------------------------------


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


def parse_topic_count(text):
    """Read how many topics the exam has: MIN_TOPICS to MAX_TOPICS (3 or 4)."""
    message = f"Type {allowed_topic_counts()}."
    try:
        count = int(text.strip())
    except ValueError:
        raise ValueError(message) from None
    if not MIN_TOPICS <= count <= MAX_TOPICS:
        raise ValueError(message)
    return count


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
        # PowerShell can put an invisible byte order mark (U+FEFF) in front of
        # text piped into the program; strip() does not remove it.
        answer = input(question).removeprefix("\ufeff")
        try:
            return parse(answer)
        except ValueError as error:
            print(f"  {error}")


# --- Asking the questions ----------------------------------------------------


def ask_topics():
    """Ask how many topics there are, then each one's name and difficulty."""
    count = ask(
        f"How many topics are on the exam? ({MIN_TOPICS}-{MAX_TOPICS}): ",
        parse_topic_count,
    )
    topics = []
    for position in range(1, count + 1):
        names = [topic.name for topic in topics]
        # The same rules make_plan checks later, but checking each name as it
        # is typed lets the user fix just that answer.
        name = ask(
            f"Name of topic {position}: ",
            partial(clean_topic_name, position=position, earlier_names=names),
        )
        difficulty = ask(
            f'How hard is "{name}" for you? (easy/hard): ', parse_difficulty
        )
        topics.append(Topic(name, difficulty))
    return topics


def ask_questions(today):
    """Ask everything make_plan needs. Returns (course, exam_date, topics)."""
    course = ask("Course name: ", clean_course_name)
    exam_date = ask("Exam date (YYYY-MM-DD): ", partial(parse_exam_date, today=today))
    return course, exam_date, ask_topics()


# --- Showing the plan --------------------------------------------------------


def describe_exam(exam_date, today):
    """For example "exam on Mon 30 Nov 2026 (2 days away)".

    Showing the date as understood lets the user spot a typo.
    """
    readable = format_date(exam_date)
    days = (exam_date - today).days
    if days == 0:
        return f"exam on {readable} (today)"
    unit = "day" if days == 1 else "days"
    return f"exam on {readable} ({days} {unit} away)"


def describe_days_left(days_left):
    """The exam line for a scenario, which has DaysLeft but no real date."""
    if days_left == "Few":
        return f"exam in {FEW_DAYS_MAX} days or fewer (DaysLeft: Few)"
    return f"exam in more than {FEW_DAYS_MAX} days (DaysLeft: Many)"


def describe_event(action):
    """How the action will appear in the calendar, in words."""
    event_type = EVENT_TYPES[action]
    if event_type.hours is None:
        return f'all-day "{event_type.title}" today'
    return (
        f'"{event_type.title}", {format_hours(event_type.hours)} '
        f"from {STUDY_START:%H:%M} today"
    )


def format_columns(rows):
    """Lines of two left-aligned columns, indented, wide enough for any name."""
    width = max(len(left) for left, _ in rows) + 2
    return [f"  {left:<{width}}{right}" for left, right in rows]


def format_topics(topics):
    """The topics as the user described them."""
    rows = [(topic.name, topic.difficulty) for topic in topics]
    return "\n".join(["Topics", *format_columns(rows)])


def format_expected_utilities(decision):
    """The expected utility of every action, marking the best one."""
    lines = ["Expected utility (out of 100)"]
    for action, eu in decision.expected_utilities.items():
        marker = "  <- best" if action == decision.action else ""
        lines.append(f"  {action:<9}{eu:6.2f}{marker}")
    return "\n".join(lines)


def format_recommendation(plan):
    """The chosen action and what it means for passing and for stress."""
    return (
        f"Recommendation: {plan.action} ({describe_event(plan.action)})\n"
        f"  If you follow it: {plan.pass_chance:.0%} chance of passing, "
        f"{plan.high_stress_chance:.0%} chance of high stress"
    )


def format_study_time(action, topic_times):
    """How to spend today's session, topic by topic (most time first)."""
    if action == "Rest":
        return "Today's study plan\n  Rest day: no studying today."
    studied = [time for time in topic_times if time.minutes > 0]
    skipped = [time.name for time in topic_times if time.minutes == 0]
    total = sum(time.minutes for time in studied)
    rows = [(time.name, format_minutes(time.minutes)) for time in studied]
    lines = [f"Today's study plan ({format_minutes(total)} in total)"]
    lines += format_columns(rows)
    if skipped:
        lines.append(f"  No time today: {', '.join(skipped)}")
    return "\n".join(lines)


def format_plan(plan, exam_date_known=True):
    """The whole report: exam, topics, expected utilities, choice and time.

    A scenario has no real exam date (plan_from_evidence makes one up to match
    DaysLeft), so for scenarios pass exam_date_known=False to show DaysLeft
    instead of a date that looks real.
    """
    if exam_date_known:
        exam = describe_exam(plan.exam_date, plan.today)
    else:
        exam = describe_days_left(plan.evidence["DaysLeft"])
    sections = [
        # Plain ASCII: a dash could be garbled when the output is piped.
        f"{plan.course}: {exam}",
        format_topics(plan.topics),
        format_expected_utilities(plan.decision),
        format_recommendation(plan),
        format_study_time(plan.action, plan.topic_times),
    ]
    return "\n" + "\n\n".join(sections)


# --- Calendar ----------------------------------------------------------------


def add_to_calendar(plan):
    """Create today's event and report the outcome. Returns the exit code."""
    try:
        event = add_plan_to_calendar(plan)
    except Exception as error:
        # Many different things can fail here (no internet, a cancelled
        # login, an error from Google). Report it instead of crashing.
        print(describe_calendar_error(error))
        return 1
    print(f"Added to your Study Planner calendar: {event['htmlLink']}")
    return 0


# --- Program -----------------------------------------------------------------


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="python -m planner.main",
        description="Plan today's study for an exam and add it to Google Calendar.",
    )
    parser.add_argument(
        "--scenario",
        choices=ALL_SCENARIOS,
        metavar="NAME",
        help="run a predefined student instead of answering questions. "
        f"NAME is one of: {', '.join(ALL_SCENARIOS)}",
    )
    return parser.parse_args(argv)


def main(argv=None):
    """Run the planner. Returns the exit code (0 means success)."""
    args = parse_args(argv)
    today = vancouver_today()
    try:
        if args.scenario:
            print(f"Scenario: {args.scenario}")
            plan = plan_from_evidence(ALL_SCENARIOS[args.scenario], today=today)
        else:
            course, exam_date, topics = ask_questions(today)
            try:
                plan = make_plan(course, exam_date, topics, today)
            except ValueError as error:
                # The answers were checked as they were typed, so this should
                # not happen; if it does, say why instead of a traceback.
                print(error)
                return 1

        print(format_plan(plan, exam_date_known=not args.scenario))
        print()

        if ask("Add this to Google Calendar? (y/n): ", parse_yes_no):
            return add_to_calendar(plan)
        print("Nothing was added to your calendar.")
        return 0
    # Python 3.14 allows listing several exceptions without brackets; this
    # catches both. Ctrl+C, or the input ran out: stop instead of a traceback.
    except KeyboardInterrupt, EOFError:
        print("\nCancelled.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
