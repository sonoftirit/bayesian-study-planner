"""Checks the command-line program. Answers are typed by a fake input()."""

import datetime
from zoneinfo import ZoneInfo

import pytest

import planner.main as main_module
from planner.decision import best_action
from planner.main import (
    days_left_state,
    format_report,
    main,
    parse_difficulty,
    parse_exam_date,
    parse_yes_no,
)
from planner.scenarios import SCENARIOS

TODAY = datetime.date(2026, 11, 28)


def in_days(days):
    return TODAY + datetime.timedelta(days=days)


@pytest.fixture
def run(monkeypatch, capsys):
    """Run main() with the given arguments and typed answers.

    Returns the exit code, everything printed, and the calls that would have
    gone to Google Calendar (none are really made).
    """
    calendar_calls = []

    def fake_create_event(action, date):
        calendar_calls.append((action, date))
        return {"htmlLink": "https://calendar.google.com/event?eid=test"}

    monkeypatch.setattr(main_module, "vancouver_today", lambda: TODAY)
    monkeypatch.setattr(main_module, "create_event_for_action", fake_create_event)

    def _run(args, answers):
        typed = iter(answers)

        def fake_input(prompt):
            print(prompt, end="")
            answer = next(typed, None)
            if answer is None:
                raise EOFError  # what input() does when the input runs out
            return answer

        monkeypatch.setattr("builtins.input", fake_input)
        code = main(args)
        return code, capsys.readouterr().out, calendar_calls

    return _run


# --- DaysLeft ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "expected"),
    [(0, "Few"), (1, "Few"), (3, "Few"), (4, "Many"), (30, "Many")],
)
def test_days_left_boundary_is_three_days(days, expected):
    assert days_left_state(in_days(days), TODAY) == expected


def test_today_is_a_plain_date_in_vancouver():
    today = main_module.vancouver_today()
    # A plain date, not a datetime, because the calendar code insists on one.
    assert type(today) is datetime.date
    vancouver_now = datetime.datetime.now(ZoneInfo("America/Vancouver"))
    # Allow for the test running exactly at midnight.
    assert abs((today - vancouver_now.date()).days) <= 1


def test_days_left_rejects_a_past_exam():
    with pytest.raises(ValueError, match="past"):
        days_left_state(in_days(-1), TODAY)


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
    [("struggling", "Intense"), ("average", "Light"), ("advanced", "Rest")],
)
def test_scenario_prints_its_recommendation(run, name, expected):
    code, out, calendar_calls = run(["--scenario", name], ["n"])

    assert code == 0
    assert f"Scenario: {name} student" in out
    assert f"Recommendation: {expected} (" in out
    assert "Nothing was added to your calendar." in out
    assert calendar_calls == []


def test_scenario_uses_the_predefined_evidence(run):
    _, out, _ = run(["--scenario", "average"], ["n"])

    for variable, state in SCENARIOS["average"].items():
        assert f"{variable:<14}{state}" in out


def test_unknown_scenario_is_rejected_with_the_valid_names(run, capsys):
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


def test_questions_build_the_evidence_and_add_the_event(run):
    # Exam in 2 days with every concept hard: the struggling student.
    code, out, calendar_calls = run([], ["2026-11-30", "hard", "h", "Hard", "y"])

    assert code == 0
    assert "DaysLeft      Few (2 days until the exam)" in out
    assert "Recommendation: Intense (" in out
    assert calendar_calls == [("Intense", TODAY)]
    assert "Added to your Study Planner calendar:" in out


def test_bad_answers_are_explained_and_asked_again(run):
    answers = ["soon", "2026-11-01", "2026-12-20", "medium", "easy", "easy", "e"]
    code, out, _ = run([], [*answers, "maybe", "n"])

    assert code == 0
    assert "Type the date as YYYY-MM-DD" in out
    assert "The exam date cannot be in the past." in out
    assert 'Type "easy" or "hard".' in out
    assert 'Type "y" or "n".' in out
    assert "DaysLeft      Many (22 days until the exam)" in out


def test_report_shows_every_action_and_marks_the_best():
    evidence = SCENARIOS["advanced"]
    decision = best_action(evidence)

    report = format_report(evidence, decision)

    for action, eu in decision.expected_utilities.items():
        assert f"{action:<9}{eu:6.2f}" in report
    assert "Rest      86.53  <- best" in report
    assert report.count("<- best") == 1
    assert 'Recommendation: Rest (all-day "Rest day" today)' in report


@pytest.mark.parametrize(
    ("days", "phrase"),
    [(0, "the exam is today"), (1, "1 day until"), (5, "5 days until")],
)
def test_days_until_the_exam_reads_naturally(days, phrase):
    evidence = {
        **SCENARIOS["advanced"],
        "DaysLeft": days_left_state(in_days(days), TODAY),
    }
    report = format_report(evidence, best_action(evidence), days)
    assert phrase in report


# --- Problems the program must survive ---------------------------------------


def test_running_out_of_input_cancels_cleanly(run):
    code, out, calendar_calls = run([], ["2026-12-01"])

    assert code == 1
    assert "Cancelled." in out
    assert calendar_calls == []


def test_ctrl_c_cancels_cleanly(run, monkeypatch):
    def press_ctrl_c(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", press_ctrl_c)
    code = main([])

    assert code == 1


def test_calendar_failure_is_reported_not_raised(run, monkeypatch):
    def no_internet(action, date):
        raise OSError("network is unreachable")

    monkeypatch.setattr(main_module, "create_event_for_action", no_internet)
    code, out, _ = run(["--scenario", "advanced"], ["y"])

    assert code == 1
    assert "Could not add the event (OSError): network is unreachable" in out


def test_missing_credentials_file_points_to_the_setup_steps(run, monkeypatch):
    def no_credentials(action, date):
        raise FileNotFoundError("credentials.json")

    monkeypatch.setattr(main_module, "create_event_for_action", no_credentials)
    code, out, _ = run(["--scenario", "advanced"], ["y"])

    assert code == 1
    assert "credentials.json was not found" in out
    assert "README" in out
