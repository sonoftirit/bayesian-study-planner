"""Checks the web page with Streamlit's test runner, without opening a browser.

Today's date is fixed and Google Calendar is replaced by a fake, so these
tests need no Google account and no network.
"""

import contextlib
import datetime
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import planner.gui as gui
from planner.gui import escape_markdown
from planner.network import MAX_TOPICS, MIN_TOPICS

TODAY = datetime.date(2026, 11, 28)
FAKE_LINK = "https://calendar.google.com/event?eid=test"
APP_FILE = Path(__file__).resolve().parents[1] / "app.py"
STRUGGLING = [
    ("Bayes' theorem", "Hard"),
    ("Markov chains", "Hard"),
    ("Sampling", "Hard"),
]
RELAXED = [("Bayes' theorem", "Easy"), ("Markov chains", "Easy"), ("Sampling", "Easy")]


def set_today(monkeypatch, day):
    monkeypatch.setattr(gui, "vancouver_today", lambda: day)


@pytest.fixture
def app(monkeypatch):
    """The page after its first run, with today fixed to TODAY."""
    set_today(monkeypatch, TODAY)
    # The first plan builds the Bayesian network, which can take a few
    # seconds; the default 3-second limit is too tight for that.
    return AppTest.from_file(str(APP_FILE), default_timeout=60).run()


@pytest.fixture
def calendar_calls(monkeypatch):
    """Replace Google Calendar with a fake that records each plan it gets."""
    calls = []

    def fake_add(plan):
        calls.append(plan)
        return {"htmlLink": FAKE_LINK}

    monkeypatch.setattr(gui, "add_plan_to_calendar", fake_add)
    return calls


def topic_row_ids(at):
    return at.session_state.topic_rows


def fill_form(at, course="COSC 329", days=2, topics=STRUGGLING):
    """Type the answers into the page (adding rows if needed) without submitting."""
    at.text_input(key="course").set_value(course)
    exam_date = None if days is None else TODAY + datetime.timedelta(days=days)
    at.date_input(key="exam_date").set_value(exam_date)
    while len(topic_row_ids(at)) < len(topics):
        at.button(key="add_topic").click().run()
    for row_id, (name, difficulty) in zip(topic_row_ids(at), topics, strict=False):
        at.text_input(key=f"topic_name_{row_id}").set_value(name)
        at.segmented_control(key=f"topic_difficulty_{row_id}").set_value(difficulty)
    return at


def make_plan(at, **answers):
    fill_form(at, **answers)
    return at.button(key="make_plan").click().run()


def all_markdown(at):
    return "\n".join(element.value for element in at.markdown)


def all_page_text(at):
    """Every markdown, caption and message on the page, as Streamlit got it."""
    elements = [*at.markdown, *at.caption, *at.success, *at.info, *at.error]
    return "\n".join(element.value for element in elements)


def as_displayed(markdown):
    """Undo escape_markdown, giving the text a browser shows to the user."""
    text = markdown.replace(gui.ESCAPED_COLON, ":")
    return re.sub(r"\\(.)", r"\1", text)


def calendar_button(at):
    return at.button(key="add_to_calendar")


def metrics(at):
    return {metric.label: metric.value for metric in at.metric}


# --- Loading -----------------------------------------------------------------


def test_page_loads_with_three_empty_topic_rows(app):
    assert not app.exception
    assert app.title[0].value == "Bayesian Study Planner"
    assert len(topic_row_ids(app)) == MIN_TOPICS == 3
    for row_id in topic_row_ids(app):
        name = app.text_input(key=f"topic_name_{row_id}")
        assert name.value == ""
        assert name.placeholder.startswith("e.g. ")
    # No plan until the button is pressed.
    assert not app.metric
    assert app.session_state.plan is None


def test_exam_date_cannot_be_before_today(app):
    assert app.date_input(key="exam_date").min == TODAY


# --- Making a plan -----------------------------------------------------------


def test_struggling_student_gets_an_intense_day_with_topic_times(app):
    make_plan(app, days=2, topics=STRUGGLING)

    assert not app.exception
    assert not app.error
    text = all_markdown(app)
    assert "Intense study day" in text
    assert "5 hours of study, starting at 10:00" in text
    assert metrics(app)["Study time today"] == "5 h"
    assert metrics(app)["Chance of passing"].endswith("%")
    # One bar per topic, each with the topic's name and time.
    assert len(app.get("progress")) == 3
    for name, _ in STRUGGLING:
        assert f"**{escape_markdown(name)}** · Hard" in text
    assert "**1 h 45 min**" in text
    assert app.toast[0].value.startswith("Your plan is ready")


def test_relaxed_student_gets_a_rest_day(app):
    make_plan(app, days=21, topics=RELAXED)

    assert not app.exception
    assert "Rest day" in all_markdown(app)
    assert metrics(app)["Study time today"] == "0 min"
    assert any("No studying today" in box.value for box in app.success)
    assert not app.get("progress")


def test_plan_survives_a_rerun(app):
    make_plan(app)
    app.run()

    assert "Intense study day" in all_markdown(app)


def test_changing_an_answer_after_planning_shows_a_note(app):
    make_plan(app)
    assert not app.info

    app.text_input(key="course").set_value("COSC 330").run()

    assert "changed your answers" in app.info[0].value


def test_invalid_answers_after_a_good_plan_hide_the_old_plan(app):
    make_plan(app)
    assert app.metric

    make_plan(app, course="   ")

    assert len(app.error) == 1
    assert app.session_state.plan is None
    assert not app.metric
    assert "Intense study day" not in all_markdown(app)


# --- Friendly validation -----------------------------------------------------


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ({"course": "   "}, "course"),
        (
            {
                "topics": [
                    ("Bayes' theorem", "Hard"),
                    ("", "Easy"),
                    ("Sampling", "Easy"),
                ]
            },
            "topic",
        ),
        (
            {"topics": [("Sampling", "Hard"), ("sampling", "Easy"), ("Bayes", "Easy")]},
            "sampling",
        ),
        ({"days": None}, "date of your exam"),
    ],
    ids=["empty course", "empty topic name", "duplicate names", "no date"],
)
def test_invalid_answers_show_a_message_instead_of_a_plan(app, answers, expected):
    make_plan(app, **answers)

    assert not app.exception
    assert len(app.error) == 1
    assert expected.lower() in app.error[0].value.lower()
    assert app.session_state.plan is None
    assert not app.metric


# --- Adding and removing topics ----------------------------------------------


def test_page_asks_for_three_or_four_topics(app):
    captions = [caption.value for caption in app.caption]
    assert any(text.startswith("Add 3 or 4 topics") for text in captions)
    assert app.caption[-1].value == "3 of 4 topics"


def test_add_topic_stops_at_four(app):
    assert not app.button(key="add_topic").disabled
    app.button(key="add_topic").click().run()

    assert len(topic_row_ids(app)) == MAX_TOPICS == 4
    # The test runner, like a browser, refuses clicks on a disabled button.
    assert app.button(key="add_topic").disabled
    assert app.caption[-1].value == "4 of 4 topics"


def test_topic_callbacks_refuse_to_pass_the_limits(monkeypatch):
    # The disabled buttons are the guard the user sees; the callbacks refuse
    # too, in case they are ever called another way.
    state = SimpleNamespace(topic_rows=[0, 1, 2, 3], next_topic_row=4)
    monkeypatch.setattr(gui.st, "session_state", state)

    gui.add_topic()
    assert state.topic_rows == [0, 1, 2, 3]

    state.topic_rows = [0, 1, 2]
    gui.remove_topic(1)
    assert state.topic_rows == [0, 1, 2]


def test_remove_topic_stops_at_three(app):
    # Three rows is the minimum, so none of them can be removed yet.
    for row_id in topic_row_ids(app):
        assert app.button(key=f"remove_topic_{row_id}").disabled

    app.button(key="add_topic").click().run()
    for row_id in topic_row_ids(app):
        assert not app.button(key=f"remove_topic_{row_id}").disabled

    app.button(key=f"remove_topic_{topic_row_ids(app)[0]}").click().run()

    assert len(topic_row_ids(app)) == 3
    for row_id in topic_row_ids(app):
        assert app.button(key=f"remove_topic_{row_id}").disabled


def test_removing_a_row_keeps_the_other_answers(app):
    app.button(key="add_topic").click().run()
    first, middle, third, last = topic_row_ids(app)
    for row_id, name in zip((first, middle, third, last), "ABCD", strict=True):
        app.text_input(key=f"topic_name_{row_id}").set_value(f"Topic {name}")

    app.button(key=f"remove_topic_{middle}").click().run()

    assert topic_row_ids(app) == [first, third, last]
    assert app.text_input(key=f"topic_name_{first}").value == "Topic A"
    assert app.text_input(key=f"topic_name_{third}").value == "Topic C"
    assert app.text_input(key=f"topic_name_{last}").value == "Topic D"


def test_four_topics_can_be_planned(app):
    topics = [(f"Topic {letter}", "Hard") for letter in "ABCD"]
    make_plan(app, days=2, topics=topics)

    assert not app.exception
    assert not app.error
    assert len(app.get("progress")) == 4
    assert len(app.session_state.plan.evidence) == 5  # 4 topics + DaysLeft


# --- Google Calendar ---------------------------------------------------------


def test_calendar_button_adds_the_plan_once(app, calendar_calls):
    make_plan(app)
    calendar_button(app).click().run()

    assert not app.exception
    assert calendar_calls == [app.session_state.plan]
    assert f"[Open the event]({FAKE_LINK})" in app.success[0].value
    # The same plan cannot be added twice.
    assert calendar_button(app).disabled
    app.run()
    assert len(calendar_calls) == 1

    # Making the very same plan again still counts as already added.
    app.button(key="make_plan").click().run()
    assert calendar_button(app).disabled
    assert len(calendar_calls) == 1


def test_calendar_remembers_the_event_even_if_the_run_is_cut_short(
    app, calendar_calls, monkeypatch
):
    """A click or an edit during the Google login stops the run at the next
    Streamlit call, here as the spinner closes. The event exists by then, so
    the page must still know it was added and never add it again."""

    @contextlib.contextmanager
    def spinner_that_is_cut_short(text):
        yield
        raise RuntimeError("the run was stopped")

    make_plan(app)
    monkeypatch.setattr(gui.st, "spinner", spinner_that_is_cut_short)
    calendar_button(app).click().run()
    assert app.exception  # the run really did stop early

    app.run()

    assert len(calendar_calls) == 1
    assert calendar_button(app).disabled
    assert app.success[0].value.startswith(gui.CALENDAR_ADDED)


def test_changed_answers_disable_the_calendar_button(app, calendar_calls):
    make_plan(app)

    app.text_input(key="course").set_value("COSC 330").run()

    # Adding now would put the old plan, not the one on the form, in the calendar.
    assert calendar_button(app).disabled
    assert gui.OUT_OF_DATE_CAPTION in [caption.value for caption in app.caption]
    assert calendar_calls == []


def test_a_click_that_arrives_with_an_edit_adds_nothing(app, calendar_calls):
    """A quick edit and click can reach the page together, before the button
    is disabled. The click must not add the plan the user just changed."""
    make_plan(app)

    calendar_button(app).click()
    app.text_input(key="course").set_value("COSC 330").run()

    assert calendar_calls == []
    assert calendar_button(app).disabled


def test_a_plan_made_on_an_earlier_day_cannot_be_added(
    app, calendar_calls, monkeypatch
):
    """For example the page was left open past midnight."""
    yesterday = TODAY - datetime.timedelta(days=1)
    set_today(monkeypatch, yesterday)
    make_plan(app)
    assert not calendar_button(app).disabled

    set_today(monkeypatch, TODAY)
    app.run()

    assert app.date_input(key="exam_date").value is not None  # answers unchanged
    assert "was made on Fri 27 Nov 2026" in app.info[0].value
    assert calendar_button(app).disabled
    assert calendar_calls == []


def test_event_without_a_link_shows_no_link(app, monkeypatch):
    monkeypatch.setattr(gui, "add_plan_to_calendar", lambda plan: {})
    make_plan(app)
    calendar_button(app).click().run()

    assert not app.exception
    assert app.success[0].value == gui.CALENDAR_ADDED
    assert "None" not in app.success[0].value


def test_calendar_failure_shows_a_friendly_message(app, monkeypatch):
    def no_credentials(plan):
        raise FileNotFoundError("credentials.json")

    monkeypatch.setattr(gui, "add_plan_to_calendar", no_credentials)
    make_plan(app)
    app.button(key="add_to_calendar").click().run()

    assert not app.exception
    assert "credentials.json was not found" in app.error[0].value
    # Nothing was added, so the user can try again.
    assert not app.button(key="add_to_calendar").disabled


# --- User text is shown exactly as typed ---------------------------------------

MARKDOWN_LOOKALIKES = [":smile:", ":material/home:", "a & b", "a&amp;b", "**bold**"]


@pytest.mark.parametrize("name", MARKDOWN_LOOKALIKES)
def test_course_and_topic_names_are_shown_literally(app, name):
    topics = [(name, "Hard"), ("Markov chains", "Hard"), ("Sampling", "Easy")]
    make_plan(app, course=name, topics=topics)

    assert not app.exception
    assert not app.error
    page = all_page_text(app)
    # Streamlit got an escaped version, never the raw markdown...
    assert name not in page
    # ...which a browser shows exactly as typed (course, topic and calendar).
    assert as_displayed(page).count(name) >= 3


def test_a_topic_name_in_an_error_is_shown_literally(app):
    make_plan(app, topics=[(":smile:", "Hard"), (":SMILE:", "Easy"), ("X", "Easy")])

    message = app.error[0].value
    assert ":smile:" not in message
    assert '"&#58;SMILE&#58;"' in message


@pytest.mark.parametrize(
    ("text", "escaped"),
    [
        ("x_1 * y_1", r"x\_1 \* y\_1"),
        ("$5 and $6", r"\$5 and \$6"),
        (":smile:", "&#58;smile&#58;"),
        ("a&amp;b", r"a\&amp;b"),
        ("Bayes' theorem", "Bayes' theorem"),
    ],
)
def test_escape_markdown(text, escaped):
    assert escape_markdown(text) == escaped
    assert as_displayed(escaped) == text
