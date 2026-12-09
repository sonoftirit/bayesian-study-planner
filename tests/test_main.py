"""Checks the command-line program. Answers are typed by a fake input()."""

import datetime
import subprocess
import sys
from pathlib import Path

import pytest

import planner.main as main_module
from planner.calendar_client import describe_calendar_error
from planner.main import (
    days_left_state,
    describe_exam,
    format_plan,
    format_study_time,
    main,
    parse_difficulty,
    parse_exam_date,
    parse_topic_count,
    parse_yes_no,
    vancouver_today,
)
from planner.scenarios import ALL_SCENARIOS, SCENARIOS
from planner.study_plan import (
    Topic,
    TopicTime,
    format_minutes,
    make_plan,
    plan_from_evidence,
    session_minutes,
)

TODAY = datetime.date(2026, 11, 28)  # a Saturday
FAKE_LINK = "https://calendar.google.com/event?eid=test"
REPO_ROOT = Path(__file__).resolve().parents[1]

# A full set of answers: COSC 329, exam in 2 days, three topics, decline.
ANSWERS = [
    "COSC 329",
    "2026-11-30",
    "3",
    "Probability",
    "easy",
    "Bayes",
    "hard",
    "Testing",
    "easy",
    "n",
]


def in_days(days):
    return TODAY + datetime.timedelta(days=days)


def answers_with(index, *replacement):
    """ANSWERS with the answer at `index` replaced by `replacement`."""
    return [*ANSWERS[:index], *replacement, *ANSWERS[index + 1 :]]


@pytest.fixture
def calendar_calls(monkeypatch):
    """Fix today's date and replace Google Calendar with a fake.

    Returns the list of plans the program tried to add to the calendar.
    """
    calls = []

    def fake_add_plan(plan):
        calls.append(plan)
        return {"htmlLink": FAKE_LINK}

    monkeypatch.setattr(main_module, "vancouver_today", lambda: TODAY)
    monkeypatch.setattr(main_module, "add_plan_to_calendar", fake_add_plan)
    return calls


@pytest.fixture
def run(calendar_calls, monkeypatch, capsys):
    """Run main() with the given arguments and typed answers.

    Returns the exit code and everything printed. When the answers run out,
    input() raises EOFError, just like the real one at the end of the input.
    """

    def _run(args, answers):
        typed = iter(answers)

        def fake_input(prompt):
            print(prompt, end="")
            answer = next(typed, None)
            if answer is None:
                raise EOFError
            return answer

        monkeypatch.setattr("builtins.input", fake_input)
        code = main(args)
        return code, capsys.readouterr().out

    return _run


# --- Today and DaysLeft ------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "expected"),
    [(0, "Few"), (1, "Few"), (3, "Few"), (4, "Many"), (30, "Many")],
)
def test_days_left_boundary_is_three_days(days, expected):
    assert days_left_state(in_days(days), TODAY) == expected


def test_days_left_rejects_a_past_exam():
    with pytest.raises(ValueError, match="past"):
        days_left_state(in_days(-1), TODAY)


def test_today_follows_vancouver_not_utc():
    # 05:00 UTC on 29 Nov is still the evening of 28 Nov in Vancouver.
    now = datetime.datetime(2026, 11, 29, 5, 0, tzinfo=datetime.UTC)
    today = vancouver_today(now)

    assert today == datetime.date(2026, 11, 28)
    # A plain date, not a datetime, because the calendar code insists on one.
    assert type(today) is datetime.date


def test_today_uses_the_current_time_by_default():
    assert type(vancouver_today()) is datetime.date


# --- Reading answers ---------------------------------------------------------


def test_exam_date_is_read_as_a_date():
    assert parse_exam_date(" 2026-12-10 ", TODAY) == datetime.date(2026, 12, 10)


def test_exam_today_is_allowed():
    assert parse_exam_date("2026-11-28", TODAY) == TODAY


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("next friday", "YYYY-MM-DD"),
        ("2026-13-01", "YYYY-MM-DD"),
        ("2026-02-30", "YYYY-MM-DD"),
        ("", "YYYY-MM-DD"),
        ("2026-11-27", "past"),
    ],
)
def test_bad_exam_dates_are_explained(text, message):
    with pytest.raises(ValueError, match=message):
        parse_exam_date(text, TODAY)


@pytest.mark.parametrize(("text", "expected"), [("3", 3), (" 4 ", 4)])
def test_topic_count_answers(text, expected):
    assert parse_topic_count(text) == expected


@pytest.mark.parametrize(
    "text", ["0", "1", "2", "5", "6", "-1", "three", "2.5", "3.0", ""]
)
def test_bad_topic_count_is_explained(text):
    with pytest.raises(ValueError) as error:
        parse_topic_count(text)
    assert str(error.value) == "Type 3 or 4."


@pytest.mark.parametrize(
    ("text", "expected"),
    [("easy", "Easy"), (" HARD ", "Hard"), ("e", "Easy"), ("H", "Hard")],
)
def test_difficulty_answers(text, expected):
    assert parse_difficulty(text) == expected


@pytest.mark.parametrize("text", ["medium", "", "eh"])
def test_bad_difficulty_is_explained(text):
    with pytest.raises(ValueError, match='"easy" or "hard"'):
        parse_difficulty(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("y", True), ("YES", True), (" n ", False), ("no", False)],
)
def test_yes_no_answers(text, expected):
    assert parse_yes_no(text) is expected


def test_bad_yes_no_is_explained():
    with pytest.raises(ValueError, match='"y" or "n"'):
        parse_yes_no("maybe")


# --- Scenarios ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("struggling", "Intense"),
        ("average", "Light"),
        ("advanced", "Rest"),
        ("two-hard-concepts", "Intense"),  # an extra scenario runs too
    ],
)
def test_scenario_prints_its_recommendation(run, calendar_calls, name, expected):
    code, out = run(["--scenario", name], ["n"])

    assert code == 0
    assert out.startswith(f"Scenario: {name}\n")
    assert f"Recommendation: {expected} (" in out
    assert "Nothing was added to your calendar." in out
    assert calendar_calls == []


@pytest.mark.parametrize("name", ALL_SCENARIOS)
def test_every_scenario_runs_and_plans_its_topics(run, name):
    code, out = run(["--scenario", name], ["n"])

    assert code == 0
    assert "Today's study plan" in out
    assert "  Topic A  " in out


def test_scenario_shows_its_evidence_with_topic_names(run):
    _, out = run(["--scenario", "average"], ["n"])

    # Whole lines, using topic names rather than network variable names.
    for line in ["  Topic A  Easy", "  Topic B  Hard", "  Topic C  Easy"]:
        assert f"\n{line}\n" in out
    assert "Difficulty_A" not in out


@pytest.mark.parametrize(
    ("name", "exam_line"),
    [
        ("struggling", "Demo course: exam in 3 days or fewer (DaysLeft: Few)"),
        ("advanced", "Demo course: exam in more than 3 days (DaysLeft: Many)"),
    ],
)
def test_scenario_shows_days_left_not_a_made_up_date(run, name, exam_line):
    _, out = run(["--scenario", name], ["n"])

    assert f"\n{exam_line}\n" in out
    assert "exam on" not in out


def test_unknown_scenario_is_rejected_with_the_valid_names(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--scenario", "lazy"])

    assert exit_info.value.code == 2
    error = capsys.readouterr().err
    assert "invalid choice: 'lazy'" in error
    assert "struggling" in error


def test_running_a_scenario_does_not_change_it(run):
    before = {name: dict(evidence) for name, evidence in SCENARIOS.items()}
    run(["--scenario", "struggling"], ["y"])
    assert SCENARIOS == before


# --- Asking questions --------------------------------------------------------


def test_questions_are_asked_in_order(run):
    _, out = run([], ANSWERS)

    questions = [
        "Course name: ",
        "Exam date (YYYY-MM-DD): ",
        "How many topics are on the exam? (3-4): ",
        "Name of topic 1: ",
        'How hard is "Probability" for you? (easy/hard): ',
        "Name of topic 2: ",
        'How hard is "Bayes" for you? (easy/hard): ',
        "Name of topic 3: ",
        'How hard is "Testing" for you? (easy/hard): ',
        "Add this to Google Calendar? (y/n): ",
    ]
    positions = [out.index(question) for question in questions]
    assert positions == sorted(positions)


def test_questions_build_the_plan_and_add_the_event(run, calendar_calls):
    # Exam in 2 days with every topic hard: the struggling student.
    answers = ["COSC 329", "2026-11-30", "3"]
    answers += ["Probability", "hard", "Bayes", "h", "Testing", "Hard", "y"]
    code, out = run([], answers)

    assert code == 0
    assert "COSC 329: exam on Mon 30 Nov 2026 (2 days away)" in out
    assert "Recommendation: Intense (" in out
    # The event is for today, not for the exam day.
    [plan] = calendar_calls
    assert (plan.action, plan.today) == ("Intense", TODAY)
    assert f"Added to your Study Planner calendar: {FAKE_LINK}" in out


def test_four_named_topics_make_a_plan_for_the_calendar(run, calendar_calls):
    topics = [
        ("Probability", "easy"),
        ("Bayes' theorem", "hard"),
        ("Bayesian networks", "hard"),
        ("Decision theory", "easy"),
    ]
    answers = ["  COSC 329 ", "2026-11-30", "4"]
    for name, difficulty in topics:
        answers += [name, difficulty]
    code, out = run([], [*answers, "y"])

    assert code == 0
    [plan] = calendar_calls
    assert plan.course == "COSC 329"
    assert [(topic.name, topic.difficulty) for topic in plan.topics] == [
        (name, difficulty.title()) for name, difficulty in topics
    ]
    assert {time.name for time in plan.topic_times} == {name for name, _ in topics}
    assert plan.total_minutes == session_minutes(plan.action)
    assert sorted(plan.evidence) == [
        "DaysLeft",
        "Difficulty_A",
        "Difficulty_B",
        "Difficulty_C",
        "Difficulty_D",
    ]
    for time in plan.topic_times:
        if time.minutes > 0:
            assert f"  {time.name:<19}{format_minutes(time.minutes)}\n" in out


def test_byte_order_mark_from_piped_input_is_ignored(run, calendar_calls):
    # What `"n" | python -m planner.main --scenario average` sends in PowerShell.
    code, out = run(["--scenario", "average"], ["\ufeffn"])

    assert code == 0
    assert "Nothing was added to your calendar." in out

    # The first answer of the questions gets the same treatment.
    run([], ["\ufeffCOSC 329", *ANSWERS[1:-1], "y"])
    assert calendar_calls[0].course == "COSC 329"


@pytest.mark.parametrize(
    ("index", "bad", "message"),
    [
        (0, "", "Give the course a name."),
        (0, "x" * 61, "Shorten the course name: use at most 60 characters."),
        (1, "soon", "Type the date as YYYY-MM-DD, for example 2026-11-28."),
        (1, "2026-11-01", "The exam date cannot be in the past."),
        (2, "0", "Type 3 or 4."),
        (2, "2", "Type 3 or 4."),
        (2, "5", "Type 3 or 4."),
        (2, "three", "Type 3 or 4."),
        (3, "", "Give each topic a name."),
        (3, "x" * 41, "Shorten the name of topic 1: use at most 40 characters."),
        (5, "PROBABILITY", 'Two topics are both called "PROBABILITY".'),
        (5, " probability ", 'Two topics are both called "probability".'),
        (4, "medium", 'Type "easy" or "hard".'),
        (9, "maybe", 'Type "y" or "n".'),
    ],
)
def test_bad_answers_are_explained_and_asked_again(run, index, bad, message):
    code, out = run([], answers_with(index, bad, ANSWERS[index]))

    assert code == 0
    # The fake input() prints no newline, so the message follows the question.
    assert f":   {message}\n" in out
    # The plan still comes out of the good answer typed afterwards.
    assert "COSC 329: exam on Mon 30 Nov 2026 (2 days away)" in out
    assert "  Probability  Easy\n  Bayes        Hard\n  Testing      Easy" in out


@pytest.mark.parametrize(("days", "expected"), [(3, "Few"), (4, "Many")])
def test_typed_exam_date_uses_the_three_day_boundary(
    run, calendar_calls, days, expected
):
    run([], answers_with(1, in_days(days).isoformat())[:-1] + ["y"])

    assert calendar_calls[0].evidence["DaysLeft"] == expected


def test_a_plan_that_cannot_be_made_is_reported(run, calendar_calls, monkeypatch):
    def refuse(*args):
        raise ValueError("Add at least 3 topics.")

    monkeypatch.setattr(main_module, "make_plan", refuse)
    code, out = run([], ANSWERS)

    assert code == 1
    assert out.endswith("Add at least 3 topics.\n")
    assert calendar_calls == []


# --- The report --------------------------------------------------------------


def named_plan(*topics, days=2):
    """A plan for COSC 329 made from (name, difficulty) pairs."""
    return make_plan(
        "COSC 329",
        in_days(days),
        [Topic(name, difficulty) for name, difficulty in topics],
        TODAY,
    )


def test_report_lists_every_action_and_marks_only_the_best():
    plan = plan_from_evidence(SCENARIOS["advanced"], today=TODAY)

    report = format_plan(plan, exam_date_known=False)

    for action in plan.decision.expected_utilities:
        assert f"\n  {action:<9}" in report
    assert report.count("<- best") == 1
    assert "  Rest" in report.split("<- best")[0].splitlines()[-1]


def test_report_keeps_the_expected_utility_table_format():
    plan = plan_from_evidence(SCENARIOS["struggling"], today=TODAY)

    table = (
        "Expected utility (out of 100)\n"
        "  Intense   62.33  <- best\n"
        "  Light     56.51\n"
        "  Rest      32.02\n"
    )
    assert table in format_plan(plan, exam_date_known=False)


@pytest.mark.parametrize(
    ("scenario", "event"),
    [
        ("struggling", '"Intense study block", 5 hours from 10:00 today'),
        ("average", '"Light review session", 1 hour from 10:00 today'),
        ("advanced", 'all-day "Rest day" today'),
    ],
)
def test_report_describes_the_calendar_event(scenario, event):
    plan = plan_from_evidence(SCENARIOS[scenario], today=TODAY)
    report = format_plan(plan, exam_date_known=False)
    assert f"\nRecommendation: {plan.action} ({event})\n" in report


def test_report_shows_names_chances_and_minutes():
    plan = named_plan(("Probability", "Easy"), ("Bayes", "Hard"), ("Graphs", "Hard"))

    report = format_plan(plan)

    assert report.startswith("\nCOSC 329: exam on Mon 30 Nov 2026 (2 days away)\n")
    topics = "Topics\n  Probability  Easy\n  Bayes        Hard\n  Graphs       Hard\n"
    assert f"\n{topics}\n" in report
    # Whole percentages for the recommended action.
    chances = (
        f"  If you follow it: {plan.pass_chance:.0%} chance of passing, "
        f"{plan.high_stress_chance:.0%} chance of high stress\n"
    )
    assert f"\nRecommendation: {plan.action} (" in report
    assert chances in report
    # A Light day: one hour, split between the two hard topics.
    assert plan.action == "Light"
    assert report.endswith(
        "Today's study plan (1 h in total)\n"
        "  Bayes   30 min\n"
        "  Graphs  30 min\n"
        "  No time today: Probability"
    )


def test_struggling_student_passes_more_often_by_studying_intensely():
    # The README quotes this number: 0.77 when following the recommendation.
    plan = plan_from_evidence(SCENARIOS["struggling"], today=TODAY)
    assert "77% chance of passing" in format_plan(plan, exam_date_known=False)


def test_rest_day_says_there_is_no_studying_today():
    plan = plan_from_evidence(SCENARIOS["advanced"], today=TODAY)

    report = format_plan(plan, exam_date_known=False)

    assert plan.action == "Rest"
    assert report.endswith("Today's study plan\n  Rest day: no studying today.")
    assert "min" not in report.split("Today's study plan")[1]


def test_topics_without_time_today_share_one_line():
    times = (
        TopicTime("Bayes", "Hard", 45),
        TopicTime("Testing", "Easy", 15),
        TopicTime("Probability", "Easy", 0),
        TopicTime("Graphs", "Easy", 0),
    )

    assert format_study_time("Light", times) == (
        "Today's study plan (1 h in total)\n"
        "  Bayes    45 min\n"
        "  Testing  15 min\n"
        "  No time today: Probability, Graphs"
    )


@pytest.mark.parametrize(
    ("days", "phrase"),
    [
        (0, "exam on Sat 28 Nov 2026 (today)"),
        (1, "exam on Sun 29 Nov 2026 (1 day away)"),
        (5, "exam on Thu 3 Dec 2026 (5 days away)"),
    ],
)
def test_exam_line_reads_naturally(days, phrase):
    assert describe_exam(in_days(days), TODAY) == phrase


# --- Problems the program must survive ---------------------------------------


def test_running_out_of_input_cancels_cleanly(run, calendar_calls):
    code, out = run([], ["COSC 329", "2026-12-01"])

    assert code == 1
    assert out.endswith("\nCancelled.\n")
    assert calendar_calls == []


def test_ctrl_c_cancels_cleanly(calendar_calls, monkeypatch, capsys):
    def press_ctrl_c(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", press_ctrl_c)

    assert main([]) == 1
    assert "Cancelled." in capsys.readouterr().out
    assert calendar_calls == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            PermissionError("The Google login was cancelled."),
            "Could not add the event (PermissionError): The Google login was",
        ),
        (
            FileNotFoundError("credentials.json"),
            "credentials.json was not found in the folder you ran",
        ),
    ],
)
def test_calendar_failure_is_reported_not_raised(run, monkeypatch, error, expected):
    def failing_add(plan):
        raise error

    monkeypatch.setattr(main_module, "add_plan_to_calendar", failing_add)
    code, out = run(["--scenario", "advanced"], ["y"])

    assert code == 1
    assert expected in out
    assert out.endswith(describe_calendar_error(error) + "\n")


# --- The real program --------------------------------------------------------


def run_program(*args, typed=""):
    """Start `python -m planner.main` as a separate process, like a user."""
    return subprocess.run(
        [sys.executable, "-m", "planner.main", *args],
        input=typed,
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )


def test_real_program_exit_codes_and_clean_output():
    exam_date = vancouver_today() + datetime.timedelta(days=2)
    answers = ["COSC 329", exam_date.isoformat(), *ANSWERS[2:]]

    answered = run_program(typed="\n".join(answers) + "\n")
    declined = run_program("--scenario", "struggling", typed="n\n")
    cancelled = run_program("--scenario", "struggling", typed="")

    assert answered.returncode == 0
    assert "COSC 329: exam on" in answered.stdout
    assert "Today's study plan" in answered.stdout
    assert declined.returncode == 0
    assert "Recommendation: Intense (" in declined.stdout
    assert cancelled.returncode == 1
    assert "Cancelled." in cancelled.stdout
    # No warnings or tracebacks in front of the user.
    assert answered.stderr == ""
    assert declined.stderr == ""
    assert cancelled.stderr == ""
