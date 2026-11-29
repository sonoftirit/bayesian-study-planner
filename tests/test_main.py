"""Checks the command-line program. Answers are typed by a fake input()."""

import datetime
import subprocess
import sys
from pathlib import Path

import pytest

import planner.main as main_module
from planner.decision import best_action
from planner.main import (
    days_left_state,
    describe_exam,
    format_report,
    main,
    parse_difficulty,
    parse_exam_date,
    parse_yes_no,
    vancouver_today,
)
from planner.scenarios import SCENARIOS

TODAY = datetime.date(2026, 11, 28)  # a Saturday
FAKE_LINK = "https://calendar.google.com/event?eid=test"
REPO_ROOT = Path(__file__).resolve().parents[1]


def in_days(days):
    return TODAY + datetime.timedelta(days=days)


@pytest.fixture
def calendar_calls(monkeypatch):
    """Fix today's date and replace Google Calendar with a fake.

    Returns the list of (action, date) events the program tried to create.
    """
    calls = []

    def fake_create_event(action, date):
        calls.append((action, date))
        return {"htmlLink": FAKE_LINK}

    monkeypatch.setattr(main_module, "vancouver_today", lambda: TODAY)
    monkeypatch.setattr(main_module, "create_event_for_action", fake_create_event)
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
    assert f"Scenario: {name}\n" in out
    assert f"Recommendation: {expected} (" in out
    assert "Nothing was added to your calendar." in out
    assert calendar_calls == []


def test_scenario_shows_exactly_the_predefined_evidence(run):
    _, out = run(["--scenario", "average"], ["n"])

    # Whole lines: a scenario has no exam date, so nothing follows the state.
    for variable, state in SCENARIOS["average"].items():
        assert f"  {variable:<14}{state}\n" in out


def test_unknown_scenario_is_rejected_with_the_valid_names(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--scenario", "lazy"])

    assert exit_info.value.code == 2
    error = capsys.readouterr().err
    assert "invalid choice: 'lazy'" in error
    assert "struggling" in error


def test_running_a_scenario_does_not_change_it(run):
    before = {name: dict(evidence) for name, evidence in SCENARIOS.items()}
    run(["--scenario", "struggling"], ["n"])
    assert SCENARIOS == before


# --- Asking questions --------------------------------------------------------


def test_questions_build_the_evidence_and_add_the_event(run, calendar_calls):
    # Exam in 2 days with every concept hard: the struggling student.
    code, out = run([], ["2026-11-30", "hard", "h", "Hard", "y"])

    assert code == 0
    assert "DaysLeft      Few (2 days until the exam on Mon 30 Nov 2026)" in out
    assert "Recommendation: Intense (" in out
    # The event is for today, not for the exam day.
    assert calendar_calls == [("Intense", TODAY)]
    assert f"Added to your Study Planner calendar: {FAKE_LINK}" in out


def test_byte_order_mark_from_piped_input_is_ignored(run):
    # What `"n" | python -m planner.main --scenario average` sends in PowerShell.
    code, out = run(["--scenario", "average"], ["﻿n"])

    assert code == 0
    assert "Nothing was added to your calendar." in out


def test_bad_answers_are_explained_and_asked_again(run):
    answers = ["soon", "2026-11-01", "2026-12-20", "medium", "easy", "easy", "e"]
    code, out = run([], [*answers, "maybe", "n"])

    assert code == 0
    assert "Type the date as YYYY-MM-DD" in out
    assert "The exam date cannot be in the past." in out
    assert 'Type "easy" or "hard".' in out
    assert 'Type "y" or "n".' in out
    assert "DaysLeft      Many (22 days until the exam on Sun 20 Dec 2026)" in out


# --- The report --------------------------------------------------------------


def test_report_lists_every_action_and_marks_only_the_best():
    evidence = SCENARIOS["advanced"]
    decision = best_action(evidence)

    report = format_report(evidence, decision)

    for action in decision.expected_utilities:
        assert f"\n  {action:<9}" in report
    assert report.count("<- best") == 1
    assert "  Rest" in report.split("<- best")[0].splitlines()[-1]


@pytest.mark.parametrize(
    ("scenario", "event"),
    [
        ("struggling", '"Intense study block", 5 hours from 10:00 today'),
        ("average", '"Light review session", 1 hour from 10:00 today'),
        ("advanced", 'all-day "Rest day" today'),
    ],
)
def test_report_describes_the_calendar_event(scenario, event):
    evidence = SCENARIOS[scenario]
    report = format_report(evidence, best_action(evidence))
    assert report.endswith(f"({event})")


@pytest.mark.parametrize(
    ("days", "phrase"),
    [
        (0, "the exam is today, Sat 28 Nov 2026"),
        (1, "1 day until the exam on Sun 29 Nov 2026"),
        (5, "5 days until the exam on Thu 3 Dec 2026"),
    ],
)
def test_exam_note_reads_naturally(days, phrase):
    assert describe_exam(in_days(days), TODAY) == phrase


# --- Problems the program must survive ---------------------------------------


def test_running_out_of_input_cancels_cleanly(run, calendar_calls):
    code, out = run([], ["2026-12-01"])

    assert code == 1
    assert "Cancelled." in out
    assert calendar_calls == []


def test_ctrl_c_cancels_cleanly(calendar_calls, monkeypatch, capsys):
    def press_ctrl_c(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", press_ctrl_c)

    assert main([]) == 1
    assert "Cancelled." in capsys.readouterr().out
    assert calendar_calls == []


def test_calendar_failure_is_reported_not_raised(run, monkeypatch):
    def cancelled_login(action, date):
        raise PermissionError("The Google login was cancelled.")

    monkeypatch.setattr(main_module, "create_event_for_action", cancelled_login)
    code, out = run(["--scenario", "advanced"], ["y"])

    assert code == 1
    expected = "Could not add the event (PermissionError): The Google login was"
    assert expected in out


def test_missing_credentials_file_points_to_the_setup_steps(run, monkeypatch):
    def no_credentials(action, date):
        raise FileNotFoundError("credentials.json")

    monkeypatch.setattr(main_module, "create_event_for_action", no_credentials)
    code, out = run(["--scenario", "advanced"], ["y"])

    assert code == 1
    assert "credentials.json was not found in the folder you ran" in out
    assert "README" in out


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
    declined = run_program("--scenario", "struggling", typed="n\n")
    cancelled = run_program("--scenario", "struggling", typed="")

    assert declined.returncode == 0
    assert "Recommendation: Intense (" in declined.stdout
    assert cancelled.returncode == 1
    assert "Cancelled." in cancelled.stdout
    # No warnings or tracebacks in front of the user.
    assert declined.stderr == ""
    assert cancelled.stderr == ""
