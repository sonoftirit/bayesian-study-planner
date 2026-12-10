"""Web interface for the study planner. Start it with `streamlit run app.py`.

The page only collects the answers and shows the result. All planning happens
in make_plan, the same function the command-line program uses, so the two can
never disagree.
"""

import altair as alt
import streamlit as st

from planner.calendar_client import (
    EVENT_TYPES,
    STUDY_START,
    add_plan_to_calendar,
    describe_calendar_error,
)
from planner.formatting import format_date, format_hours, format_minutes
from planner.network import MAX_TOPICS, MIN_TOPICS, allowed_topic_counts
from planner.study_plan import (
    COURSE_NAME_MAX,
    TOPIC_NAME_MAX,
    Topic,
    make_plan,
    vancouver_today,
)

# --- Text and colours shown on the page --------------------------------------

APP_TITLE = "Bayesian Study Planner"
SUBTITLE = (
    "Tell it about your exam and how hard each topic feels. It weighs your "
    "chance of passing against your stress, then tells you how to spend today."
)
STARTING_TOPIC_ROWS = MIN_TOPICS
TOPIC_EXAMPLES = [
    "Bayes' theorem",
    "Conditional independence",
    "Variable elimination",
    "Markov chains",
    "Decision theory",
    "Sampling methods",
]
DIFFICULTIES = ["Easy", "Hard"]
# Widths of a topic row: name, Easy/Hard, remove. The rows stay side by side
# on a phone too (wrap=False), so the Easy/Hard buttons need enough room.
TOPIC_ROW_COLUMNS = [5, 3, 1]

ACTION_NAMES = {
    "Intense": "Intense study day",
    "Light": "Light review",
    "Rest": "Rest day",
}
ACTION_ICONS = {
    "Intense": ":material/local_fire_department:",
    "Light": ":material/menu_book:",
    "Rest": ":material/self_improvement:",
}
# The second half of the "why" sentence. The first half describes the student.
ACTION_REASONS = {
    "Intense": (
        "a long session raises your chance of passing the most, and that "
        "outweighs the extra stress"
    ),
    "Light": "a short review gives the best balance between passing and staying calm",
    "Rest": (
        "a day off keeps your stress low and costs very little in your chance "
        "of passing"
    ),
}

EXPLANATION = """
The planner uses a **Bayesian network**: a model of how the difficulty of each
topic and today's choice affect how well you will know each topic, and how
today's workload and the days left affect your stress. Knowing the topics and
staying calm together decide your chance of passing.

For each option (an intense study day, a light review or a rest day) it
calculates the exact probability of every outcome: passing or failing, with
low or high stress.

Each outcome has a score out of 100: pass with low stress 100, pass with
high stress 70, fail with low stress 20 and fail with high stress 0. The
option with the highest *expected* score (the scores weighted by their
probabilities) is recommended.

Finally, the study time is shared between your topics by how much today's
session helps each one, so hard topics get the most time.
"""

CALENDAR_SPINNER = (
    "Connecting to Google Calendar… a browser tab may open for you to log in"
)
CALENDAR_ADDED = "Added to your Study Planner calendar."
OUT_OF_DATE_CAPTION = (
    "Make your plan again first, so the calendar gets the plan for your "
    "current answers and today's date."
)

PRIMARY_COLOR = "#0F6E6E"  # keep in step with .streamlit/config.toml
MUTED_BAR_COLOR = "#C9D3DA"
TEXT_COLOR = "#1E2A32"

# Small style touches Streamlit's theme cannot set: an accent for the
# recommendation card and a softer subtitle.
CUSTOM_CSS = f"""
<style>
.st-key-recommendation_card {{
    background: #EEF6F5;
    border-left: 6px solid {PRIMARY_COLOR};
}}
.st-key-recommendation_card h3 {{
    color: {PRIMARY_COLOR};
    padding-top: 0;
}}
.st-key-header p {{
    font-size: 1.1rem;
    color: #4A5A66;
}}
</style>
"""


# --- Small helpers -----------------------------------------------------------


# Characters that mean something in Streamlit's markdown. A backslash in front
# makes each one show as itself.
MARKDOWN_SPECIAL = "\\`*_{}[]()#+-.!|<>$~&"
# The HTML code for ":". A backslash is not enough for a colon: Streamlit finds
# icon names such as ":material/home:" before it looks at backslashes.
ESCAPED_COLON = "&#58;"


def escape_markdown(text):
    """Show user text literally, never as styling.

    Streamlit reads most text as markdown, so a course called "C_1 and C_2"
    would turn into italics, ":smile:" into an emoji and "a&amp;b" into
    "a&b". Course and topic names must appear exactly as typed.
    """
    escaped = []
    for char in text:
        if char == ":":
            escaped.append(ESCAPED_COLON)
        elif char in MARKDOWN_SPECIAL:
            escaped.append(f"\\{char}")
        else:
            escaped.append(char)
    return "".join(escaped)


def days_away(days):
    """For example "today", "tomorrow" or "6 days away"."""
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    return f"{days} days away"


def describe_session(action):
    """What the action means in practice, matching the calendar event."""
    hours = EVENT_TYPES[action].hours
    if hours is None:
        return "The whole day off, with no studying"
    return f"{format_hours(hours)} of study, starting at {STUDY_START:%H:%M}"


def explain_choice(plan):
    """One sentence on why this action was recommended."""
    hard = sum(topic.difficulty == "Hard" for topic in plan.topics)
    total = len(plan.topics)
    if hard == 0:
        topics_part = "none of your topics feel hard"
    elif total == 1:
        topics_part = "your topic feels hard"
    elif hard == total:
        topics_part = "all of your topics feel hard"
    else:
        verb = "feels" if hard == 1 else "feel"
        topics_part = f"{hard} of your {total} topics {verb} hard"
    days = plan.days_until_exam
    when = "is today" if days == 0 else f"is {days_away(days)}"
    return f"Because {topics_part} and the exam {when}, {ACTION_REASONS[plan.action]}."


def section_heading(text):
    """A card's heading, without the link icon Streamlit adds on hover."""
    st.markdown(f"#### {text}", anchors=False)


# --- Session state -----------------------------------------------------------


def init_state():
    """Set up what must survive Streamlit's reruns of this script."""
    state = st.session_state
    state.setdefault("topic_rows", list(range(STARTING_TOPIC_ROWS)))
    state.setdefault("next_topic_row", STARTING_TOPIC_ROWS)
    state.setdefault("plan", None)
    state.setdefault("plan_inputs", None)
    state.setdefault("calendar_plan", None)  # the plan already in the calendar
    state.setdefault("calendar_link", None)
    # The plan the user asked to add, until Google has answered.
    state.setdefault("calendar_request", None)


def add_topic():
    """Add an empty topic row. Each row has its own id, so removing one row
    never shifts the answers typed into the others."""
    state = st.session_state
    if len(state.topic_rows) < MAX_TOPICS:
        state.topic_rows.append(state.next_topic_row)
        state.next_topic_row += 1


def remove_topic(row_id):
    rows = st.session_state.topic_rows
    if len(rows) > MIN_TOPICS and row_id in rows:
        rows.remove(row_id)


# --- Page sections -----------------------------------------------------------


def render_header():
    with st.container(key="header"):
        st.title(APP_TITLE, anchor=False)
        st.markdown(SUBTITLE)


def render_exam_details(today):
    """Course name and exam date. Returns both as entered."""
    course_col, date_col = st.columns([3, 2])
    with course_col:
        course = st.text_input(
            "Course name",
            key="course",
            max_chars=COURSE_NAME_MAX,
            placeholder="e.g. COSC 329",
            help="The course the exam is for. It appears in the calendar event.",
        )
    with date_col:
        exam_date = st.date_input(
            "Exam date",
            value=None,
            min_value=today,
            key="exam_date",
            format="YYYY-MM-DD",
            help="The day of the exam. How close it is changes both how much "
            "studying helps and how stressed you are likely to feel.",
        )
    if exam_date is None:
        date_col.caption("Pick the day of your exam.")
    else:
        days = (exam_date - today).days
        date_col.caption(f"{format_date(exam_date)} · {days_away(days)}")
    return course, exam_date


def render_topic_row(position, row_id, can_remove):
    """One topic: its name, how hard it feels, and a remove button."""
    name_col, level_col, remove_col = st.columns(
        TOPIC_ROW_COLUMNS, vertical_alignment="center", wrap=False
    )
    example = TOPIC_EXAMPLES[position % len(TOPIC_EXAMPLES)]
    name = name_col.text_input(
        f"Topic {position + 1} name",
        key=f"topic_name_{row_id}",
        max_chars=TOPIC_NAME_MAX,
        placeholder=f"e.g. {example}",
        label_visibility="collapsed",
    )
    difficulty = level_col.segmented_control(
        f"How hard is topic {position + 1}?",
        DIFFICULTIES,
        default="Easy",
        required=True,
        key=f"topic_difficulty_{row_id}",
        label_visibility="collapsed",
    )
    remove_col.button(
        "",
        icon=":material/close:",
        key=f"remove_topic_{row_id}",
        help=(
            "Remove this topic"
            if can_remove
            else f"You need at least {MIN_TOPICS} topics"
        ),
        type="tertiary",
        disabled=not can_remove,
        on_click=remove_topic,
        args=(row_id,),
    )
    return Topic(name=name, difficulty=difficulty)


def render_topics():
    """The topic rows (MIN_TOPICS to MAX_TOPICS of them) plus the "Add topic"
    button. Returns the topics."""
    rows = st.session_state.topic_rows
    name_head, level_head, _ = st.columns(TOPIC_ROW_COLUMNS, wrap=False)
    name_head.markdown(
        "**Topic**",
        help="A part of the course the exam covers, in your own words.",
    )
    level_head.markdown(
        "**How hard?**",
        help="Hard means you are not yet confident about it. Be honest: "
        "hard topics get more of today's study time.",
    )
    topics = [
        render_topic_row(position, row_id, can_remove=len(rows) > MIN_TOPICS)
        for position, row_id in enumerate(rows)
    ]
    add_col, count_col = st.columns(2, vertical_alignment="center", wrap=False)
    add_col.button(
        "Add topic",
        icon=":material/add:",
        key="add_topic",
        type="tertiary",
        disabled=len(rows) >= MAX_TOPICS,
        on_click=add_topic,
    )
    count_col.caption(f"{len(rows)} of {MAX_TOPICS} topics", text_alignment="right")
    return topics


def render_inputs(today):
    """The form. Returns (course, exam_date, topics, button_pressed)."""
    with st.container(border=True, key="inputs_card"):
        section_heading("Your exam")
        course, exam_date = render_exam_details(today)
        section_heading("Exam topics")
        st.caption(
            f"Add {allowed_topic_counts()} topics and say how hard each "
            "one feels to you right now."
        )
        topics = render_topics()
        pressed = st.button(
            "Make my plan",
            key="make_plan",
            type="primary",
            icon=":material/auto_awesome:",
            width="stretch",
        )
    return course, exam_date, topics, pressed


def plan_or_error(course, exam_date, topics, today):
    """Make the plan and remember it, or show what needs fixing."""
    state = st.session_state
    state.plan = None
    state.calendar_request = None  # a new plan needs a new click to be added
    if exam_date is None:
        st.error("Choose the date of your exam.", icon=":material/error:")
        return
    try:
        state.plan = make_plan(course, exam_date, topics, today)
    except ValueError as error:
        # make_plan's messages are written for the user, e.g. a duplicate
        # topic. They can quote a topic name, so escape it like other user text.
        st.error(escape_markdown(str(error)), icon=":material/error:")
        return
    state.plan_inputs = (course, exam_date, tuple(topics))
    # The results appear below the form, often out of sight on a laptop.
    st.toast("Your plan is ready. Scroll down to see it.", icon=":material/done:")


def render_recommendation(plan):
    with st.container(border=True, key="recommendation_card"):
        st.caption("TODAY'S RECOMMENDATION")
        st.markdown(
            f"### {ACTION_ICONS[plan.action]} {ACTION_NAMES[plan.action]}",
            anchors=False,
        )
        st.markdown(f":material/schedule: **{describe_session(plan.action)}**")
        st.markdown(explain_choice(plan))


def render_metrics(plan):
    pass_col, stress_col, time_col = st.columns(3)
    pass_col.metric(
        "Chance of passing",
        f"{plan.pass_chance:.0%}",
        help="The model's probability that you pass if you follow today's plan.",
        border=True,
    )
    stress_col.metric(
        "Chance of high stress",
        f"{plan.high_stress_chance:.0%}",
        help="The model's probability that you feel highly stressed.",
        border=True,
    )
    time_col.metric(
        "Study time today",
        format_minutes(plan.total_minutes),
        help="The length of today's session, shared between your topics.",
        border=True,
    )


def render_topic_times(plan):
    with st.container(border=True):
        section_heading("Today's study plan")
        if plan.total_minutes == 0:
            st.success(
                "No studying today. Rest, recharge and come back to your "
                "topics fresh tomorrow.",
                icon=":material/spa:",
            )
            return
        st.caption("Time per topic, shared by how much today's session helps each one.")
        for topic in plan.topic_times:
            render_topic_time(topic, plan.total_minutes)
        if any(topic.minutes == 0 for topic in plan.topic_times):
            st.caption(
                "Topics with 0 min can wait: today's short session goes where "
                "it helps the most."
            )


def render_topic_time(topic, total_minutes):
    """The topic's name and time on one line, a bar for its share below."""
    with st.container(gap=None):
        name_col, time_col = st.columns([3, 1], vertical_alignment="bottom", wrap=False)
        name_col.markdown(f"**{escape_markdown(topic.name)}** · {topic.difficulty}")
        time_col.markdown(
            f"**{format_minutes(topic.minutes)}**", text_alignment="right"
        )
        st.progress(topic.minutes / total_minutes)


def utility_chart(plan):
    """A bar per action, the recommended one in the accent colour."""
    rows = [
        {
            "option": ACTION_NAMES[action],
            "score": round(score, 1),
            "best": action == plan.action,
        }
        for action, score in plan.decision.expected_utilities.items()
    ]
    base = alt.Chart(alt.Data(values=rows)).encode(
        y=alt.Y(
            "option:N",
            sort=None,
            title=None,
            axis=alt.Axis(ticks=False, domain=False, labelPadding=8, labelFontSize=13),
        ),
        x=alt.X(
            "score:Q",
            scale=alt.Scale(domain=[0, 100]),
            title="Expected score (out of 100)",
            axis=alt.Axis(tickCount=5, domain=False, gridColor="#EEF1F4"),
        ),
    )
    bars = base.mark_bar(cornerRadiusEnd=4, height=24).encode(
        color=alt.when(alt.datum.best)
        .then(alt.value(PRIMARY_COLOR))
        .otherwise(alt.value(MUTED_BAR_COLOR)),
        tooltip=[
            alt.Tooltip("option:N", title="Option"),
            alt.Tooltip("score:Q", title="Expected score", format=".1f"),
        ],
    )
    labels = base.mark_text(align="left", dx=6, fontSize=13).encode(
        text=alt.Text("score:Q", format=".1f"),
        color=alt.value(TEXT_COLOR),
    )
    return (bars + labels).properties(height=160)


def render_comparison(plan):
    with st.container(border=True):
        section_heading("How the options compare")
        st.caption("Expected score of each option. Higher is better.")
        st.altair_chart(utility_chart(plan), width="stretch")


def render_explanation():
    with st.expander("How was this decided?", icon=":material/help:"):
        st.markdown(EXPLANATION)


def request_calendar_event(plan):
    """The calendar button's callback: remember that this plan should be added.

    Streamlit runs callbacks before it draws the page again. Logging in to
    Google can take minutes, and a second click in that time must not add a
    second event, so a click is ignored while a request is still running or
    once the plan is already in the calendar.
    """
    state = st.session_state
    if state.calendar_request is None and state.calendar_plan != plan:
        state.calendar_request = plan


def send_plan_to_calendar(plan):
    """Add the event and save the result at once. Returns an error message or None.

    The result is saved before any other Streamlit call on purpose: a click or
    an edit made during the login stops this run at the next Streamlit call,
    and the page must still know that the event was added.
    """
    state = st.session_state
    try:
        event = add_plan_to_calendar(plan)
    except Exception as error:
        # Many things can go wrong (no credentials file, no internet, a
        # cancelled login). All mean the same: nothing was added.
        return describe_calendar_error(error)
    else:
        state.calendar_plan = plan
        state.calendar_link = event.get("htmlLink")
        return None
    finally:
        state.calendar_request = None


def render_calendar_added(link):
    message = CALENDAR_ADDED
    if link:
        message += f" [Open the event]({link})"
    st.success(message, icon=":material/event_available:")
    st.button(
        "Already added",
        key="add_to_calendar",
        icon=":material/check:",
        disabled=True,
    )


def render_calendar_button(plan, out_of_date):
    """Add the plan to Google Calendar, at most once per plan.

    An out-of-date plan (the answers changed, or it was made on an earlier
    day) cannot be added: the event would not match what the user now sees.
    """
    state = st.session_state
    with st.container(border=True):
        section_heading("Put it in your calendar")
        title = EVENT_TYPES[plan.action].title
        st.caption(
            f'Adds "{escape_markdown(plan.course)}: {title}" to the "Study '
            f'Planner" calendar in your Google account, on '
            f"{format_date(plan.today)}."
        )
        if state.calendar_plan == plan:
            render_calendar_added(state.calendar_link)
            return
        st.button(
            "Add to Google Calendar",
            key="add_to_calendar",
            icon=":material/calendar_add_on:",
            disabled=out_of_date,
            on_click=request_calendar_event,
            args=(plan,),
        )
        if out_of_date:
            st.caption(OUT_OF_DATE_CAPTION)
        if out_of_date or state.calendar_request != plan:
            state.calendar_request = None  # nothing to add for this plan
            return
        with st.spinner(CALENDAR_SPINNER):
            error_message = send_plan_to_calendar(plan)
        if error_message is not None:
            st.error(error_message, icon=":material/error:")
            return
        st.rerun()  # draw the section again, now showing it was added


def render_results(plan, inputs_changed, today):
    st.space("medium")
    st.subheader("Your plan for today", anchor=False)
    st.caption(
        f"{escape_markdown(plan.course)} · exam on {format_date(plan.exam_date)}"
        f" ({days_away(plan.days_until_exam)})"
    )
    made_earlier = plan.today != today  # e.g. the page was left open overnight
    if made_earlier:
        st.info(
            f"This plan was made on {format_date(plan.today)}. "
            "Press **Make my plan** to update it for today.",
            icon=":material/info:",
        )
    elif inputs_changed:
        st.info(
            "You have changed your answers since this plan was made. "
            "Press **Make my plan** to update it.",
            icon=":material/info:",
        )
    render_recommendation(plan)
    render_metrics(plan)
    render_topic_times(plan)
    render_comparison(plan)
    render_explanation()
    render_calendar_button(plan, out_of_date=made_earlier or inputs_changed)


def main():
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon=":material/school:",
        layout="centered",
    )
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    init_state()
    today = vancouver_today()

    render_header()
    course, exam_date, topics, pressed = render_inputs(today)
    if pressed:
        plan_or_error(course, exam_date, topics, today)

    plan = st.session_state.plan
    if plan is not None:
        inputs_changed = st.session_state.plan_inputs != (
            course,
            exam_date,
            tuple(topics),
        )
        render_results(plan, inputs_changed, today)
