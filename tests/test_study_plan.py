"""Checks the study plan: input checks, the time split and the whole plan."""

import datetime
from itertools import cycle, islice

import pytest

import planner.formatting
import planner.main as main_module
from planner.calendar_client import build_event
from planner.decision import (
    Decision,
    best_action,
    high_stress_chance,
    pass_chance,
    query_outcomes,
)
from planner.network import MAX_TOPICS, MIN_TOPICS
from planner.scenarios import ALL_SCENARIOS
from planner.study_plan import (
    COURSE_NAME_MAX,
    TOPIC_NAME_MAX,
    StudyPlan,
    Topic,
    TopicTime,
    allocate_study_time,
    clean_course_name,
    clean_topic_name,
    clean_topics,
    days_left_state,
    format_minutes,
    make_plan,
    plan_from_evidence,
    session_minutes,
    vancouver_today,
)

TODAY = datetime.date(2026, 11, 28)
TOPIC_COUNTS = list(range(MIN_TOPICS, MAX_TOPICS + 1))


def in_days(days):
    return TODAY + datetime.timedelta(days=days)


def topics_with(difficulties):
    """Topics named T1, T2, ... with the given difficulties."""
    return [
        Topic(f"T{number}", difficulty)
        for number, difficulty in enumerate(difficulties, start=1)
    ]


def with_fillers(*topics):
    """`topics` followed by valid topics "Y" and "Z", up to MIN_TOPICS topics,
    so a check on one topic is not hidden by the topic-count check."""
    fillers = [Topic("Y", "Easy"), Topic("Z", "Easy")]
    return [*topics, *fillers[: max(0, MIN_TOPICS - len(topics))]]


def minutes_by_name(times):
    return {time.name: time.minutes for time in times}


# --- Moved from main.py ------------------------------------------------------


def test_main_still_offers_the_moved_date_helpers():
    assert main_module.days_left_state is days_left_state
    assert main_module.vancouver_today is vancouver_today


@pytest.mark.parametrize(("days", "expected"), [(3, "Few"), (4, "Many")])
def test_days_left_boundary(days, expected):
    assert days_left_state(in_days(days), TODAY) == expected


# --- Course name -------------------------------------------------------------


def test_course_name_is_stripped():
    assert clean_course_name("  COSC 329 ") == "COSC 329"


def test_longest_course_name_is_allowed():
    name = "x" * COURSE_NAME_MAX
    assert clean_course_name(name) == name


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "Give the course a name."),
        ("   ", "Give the course a name."),
        (None, "Give the course a name."),
        ("x" * (COURSE_NAME_MAX + 1), "at most 60 characters"),
    ],
)
def test_bad_course_names_are_explained(text, message):
    with pytest.raises(ValueError, match=message):
        clean_course_name(text)


# --- Topics ------------------------------------------------------------------


def test_topics_are_cleaned():
    topics = [
        Topic("  Bayes' theorem ", "Hard"),
        Topic("Sampling", "Easy"),
        Topic(" Markov chains", "Easy"),
    ]

    assert clean_topics(topics) == (
        Topic("Bayes' theorem", "Hard"),
        Topic("Sampling", "Easy"),
        Topic("Markov chains", "Easy"),
    )


@pytest.mark.parametrize("count", TOPIC_COUNTS)
def test_three_or_four_topics_are_allowed(count):
    assert len(clean_topics(topics_with(["Easy"] * count))) == count


def test_longest_topic_name_is_allowed():
    name = "x" * TOPIC_NAME_MAX
    assert clean_topics(with_fillers(Topic(name, "Easy")))[0] == Topic(name, "Easy")


@pytest.mark.parametrize(
    ("topics", "message"),
    [
        ([], "Add at least 3 topics."),
        (topics_with(["Easy"] * 2), "Add at least 3 topics."),
        (topics_with(["Easy"] * 5), "Use at most 4 topics."),
        (with_fillers(Topic("  ", "Easy")), "Give each topic a name."),
        (
            with_fillers(Topic("A", "Easy"), Topic("", "Hard")),
            "Give each topic a name.",
        ),
        (
            with_fillers(Topic("A", "Easy"), Topic("x" * (TOPIC_NAME_MAX + 1), "Hard")),
            "Shorten the name of topic 2: use at most 40 characters.",
        ),
        (
            with_fillers(Topic("Bayes", "Easy"), Topic(" bayes ", "Hard")),
            'Two topics are both called "bayes".',
        ),
        # Neither name matches the other exactly, so only a check that
        # ignores capitals catches these.
        (
            with_fillers(Topic("bayes", "Easy"), Topic("BAYES", "Hard")),
            'Two topics are both called "BAYES".',
        ),
        (
            with_fillers(Topic(" bayes ", "Easy"), Topic("  BAYES", "Hard")),
            'Two topics are both called "BAYES".',
        ),
        (with_fillers(Topic("Bayes", "Medium")), 'Choose Easy or Hard for "Bayes".'),
        (with_fillers(Topic("Bayes", "easy")), 'Choose Easy or Hard for "Bayes".'),
    ],
)
def test_bad_topics_are_explained(topics, message):
    with pytest.raises(ValueError) as error:
        clean_topics(topics)
    assert str(error.value) == message


def test_topic_name_is_stripped():
    assert clean_topic_name("  Bayes' theorem ", 2, ["Probability"]) == (
        "Bayes' theorem"
    )


def test_topic_name_can_use_the_full_length():
    name = "x" * TOPIC_NAME_MAX
    assert clean_topic_name(name, 1) == name


@pytest.mark.parametrize(
    ("text", "earlier", "message"),
    [
        ("", [], "Give each topic a name."),
        (None, [], "Give each topic a name."),
        ("   ", ["Bayes"], "Give each topic a name."),
        ("x" * 41, [], "Shorten the name of topic 3: use at most 40 characters."),
        ("bayes", ["Probability", "Bayes"], 'Two topics are both called "bayes".'),
        (" BAYES ", ["bayes"], 'Two topics are both called "BAYES".'),
    ],
)
def test_bad_topic_names_are_explained(text, earlier, message):
    with pytest.raises(ValueError) as error:
        clean_topic_name(text, 3, earlier)
    assert str(error.value) == message


# --- Session length and minutes ----------------------------------------------


@pytest.mark.parametrize(
    ("action", "minutes"), [("Intense", 300), ("Light", 60), ("Rest", 0)]
)
def test_session_minutes_match_the_calendar_events(action, minutes):
    assert session_minutes(action) == minutes


def test_unknown_action_has_no_session():
    with pytest.raises(ValueError, match="Action must be one of"):
        session_minutes("Nap")


def test_format_minutes_is_offered_here_too():
    # The full checks are in test_formatting.py.
    assert format_minutes is planner.formatting.format_minutes


# --- Splitting the time ------------------------------------------------------

DIFFICULTY_MIXES = {
    "all easy": ["Easy"],
    "all hard": ["Hard"],
    "mixed": ["Hard", "Easy", "Easy"],
}


@pytest.mark.parametrize("action", ["Intense", "Light"])
@pytest.mark.parametrize("count", TOPIC_COUNTS)
@pytest.mark.parametrize("mix", DIFFICULTY_MIXES)
def test_whole_session_is_split_into_15_minute_blocks(action, count, mix):
    difficulties = list(islice(cycle(DIFFICULTY_MIXES[mix]), count))

    times = allocate_study_time(topics_with(difficulties), action)

    assert len(times) == count
    assert sum(time.minutes for time in times) == session_minutes(action)
    assert all(time.minutes % 15 == 0 for time in times)
    minutes = [time.minutes for time in times]
    assert minutes == sorted(minutes, reverse=True)


@pytest.mark.parametrize("count", TOPIC_COUNTS)
def test_rest_gives_no_study_time(count):
    times = allocate_study_time(topics_with(["Hard", "Easy"] * 2)[:count], "Rest")
    assert [time.minutes for time in times] == [0] * count


@pytest.mark.parametrize("action", ["Intense", "Light"])
def test_hard_topics_get_more_time_than_easy_ones(action):
    topics = topics_with(["Easy", "Hard", "Easy"])
    times = minutes_by_name(allocate_study_time(topics, action))
    assert times["T2"] > times["T1"]
    assert times["T2"] > times["T3"]


def test_intense_split_for_one_hard_and_two_easy_topics():
    # Gains over Rest: Hard 0.90 - 0.25 = 0.65, Easy 0.95 - 0.88 = 0.07.
    # 20 blocks * 0.65 / 0.79 = 16.46 blocks; each Easy topic 1.77 blocks.
    # The floors (16 + 1 + 1) leave 2 blocks for the largest fractions (Easy).
    times = allocate_study_time(topics_with(["Hard", "Easy", "Easy"]), "Intense")

    assert times == (
        TopicTime("T1", "Hard", 240),
        TopicTime("T2", "Easy", 30),
        TopicTime("T3", "Easy", 30),
    )


def test_leftover_block_goes_to_the_first_of_equal_topics():
    # Light: 4 blocks. Hard gets 3.26 blocks, each Easy 0.37 blocks; the one
    # leftover block goes to the Easy topic listed first.
    times = allocate_study_time(topics_with(["Easy", "Hard", "Easy"]), "Light")

    assert times == (
        TopicTime("T2", "Hard", 45),
        TopicTime("T1", "Easy", 15),
        TopicTime("T3", "Easy", 0),
    )


def test_equal_topics_keep_their_input_order():
    times = allocate_study_time(topics_with(["Hard"] * 3), "Intense")

    # 20 blocks over 3: 7, 7, 6, with the extra blocks going to the first two.
    assert [(time.name, time.minutes) for time in times] == [
        ("T1", 105),
        ("T2", 105),
        ("T3", 90),
    ]


def test_result_is_sorted_with_ties_in_input_order():
    topics = [
        Topic("e1", "Easy"),
        Topic("h1", "Hard"),
        Topic("e2", "Easy"),
        Topic("h2", "Hard"),
    ]

    times = allocate_study_time(topics, "Intense")

    assert [(time.name, time.minutes) for time in times] == [
        ("h1", 135),
        ("h2", 135),
        ("e1", 15),
        ("e2", 15),
    ]


def test_no_topics_cannot_be_split():
    with pytest.raises(ValueError, match="at least one topic"):
        allocate_study_time([], "Intense")


# --- The whole plan ----------------------------------------------------------

THREE_TOPICS = [
    Topic(" Bayes' theorem ", "Hard"),
    Topic("Sampling", "Easy"),
    Topic("Markov chains", "Hard"),
]


def test_plan_uses_the_network_decision():
    plan = make_plan(" COSC 329 ", in_days(2), THREE_TOPICS, TODAY)

    evidence = {
        "Difficulty_A": "Hard",
        "Difficulty_B": "Easy",
        "Difficulty_C": "Hard",
        "DaysLeft": "Few",
    }
    expected = best_action(evidence)
    assert plan.course == "COSC 329"
    assert plan.topics[0] == Topic("Bayes' theorem", "Hard")
    assert plan.evidence == evidence
    assert plan.action == expected.action
    assert plan.decision.expected_utilities == expected.expected_utilities
    assert plan.days_until_exam == 2
    assert plan.total_minutes == session_minutes(plan.action)
    assert {time.name for time in plan.topic_times} == {
        "Bayes' theorem",
        "Sampling",
        "Markov chains",
    }


def test_plan_chances_come_from_the_recommended_action():
    plan = make_plan("COSC 329", in_days(10), THREE_TOPICS, TODAY)

    outcomes = query_outcomes(plan.evidence, plan.action)
    assert plan.pass_chance == pytest.approx(pass_chance(outcomes))
    assert plan.high_stress_chance == pytest.approx(high_stress_chance(outcomes))
    assert 0 <= plan.pass_chance <= 1
    assert 0 <= plan.high_stress_chance <= 1


# One predefined student for each action, so the chances are checked to come
# from the recommended action whichever action that is.
SCENARIO_FOR_ACTION = {"Intense": "struggling", "Light": "average", "Rest": "advanced"}


@pytest.mark.parametrize("action", SCENARIO_FOR_ACTION)
def test_chances_match_the_recommended_action(action):
    plan = plan_from_evidence(ALL_SCENARIOS[SCENARIO_FOR_ACTION[action]], today=TODAY)

    assert plan.action == action
    outcomes = query_outcomes(plan.evidence, action)
    assert plan.pass_chance == pytest.approx(pass_chance(outcomes))
    assert plan.high_stress_chance == pytest.approx(high_stress_chance(outcomes))


@pytest.mark.parametrize("action", SCENARIO_FOR_ACTION)
def test_chances_are_computed_when_the_decision_has_no_outcomes(action):
    evidence = ALL_SCENARIOS[SCENARIO_FOR_ACTION[action]]
    full = plan_from_evidence(evidence, today=TODAY)
    assert full.action == action
    decision = Decision(full.action, full.decision.expected_utilities)
    plan = StudyPlan(
        course=full.course,
        exam_date=full.exam_date,
        today=full.today,
        topics=full.topics,
        evidence=full.evidence,
        decision=decision,
        topic_times=full.topic_times,
    )

    assert plan.pass_chance == pytest.approx(full.pass_chance)
    assert plan.high_stress_chance == pytest.approx(full.high_stress_chance)


def test_course_name_in_the_event_title_is_stripped():
    # make_plan already strips the course; the calendar does it too, for
    # callers that build an event directly.
    event = build_event("Intense", TODAY, course="  COSC 329 ")
    assert event["summary"] == "COSC 329: Intense study block"


@pytest.mark.parametrize("count", TOPIC_COUNTS)
def test_plan_works_for_three_or_four_topics(count):
    plan = make_plan("COSC 329", in_days(1), topics_with(["Hard"] * count), TODAY)

    assert len(plan.topic_times) == count
    assert plan.total_minutes == session_minutes(plan.action)
    assert len(plan.evidence) == count + 1


def test_exam_today_is_allowed():
    assert make_plan("COSC 329", TODAY, THREE_TOPICS, TODAY).days_until_exam == 0


def test_past_exam_date_is_rejected():
    with pytest.raises(ValueError) as error:
        make_plan("COSC 329", in_days(-1), THREE_TOPICS, TODAY)
    assert str(error.value) == "The exam date cannot be in the past."


@pytest.mark.parametrize(
    ("course", "topics", "message"),
    [
        ("", THREE_TOPICS, "Give the course a name."),
        ("COSC 329", [], "Add at least 3 topics."),
        ("COSC 329", THREE_TOPICS[:2], "Add at least 3 topics."),
        ("COSC 329", topics_with(["Hard"] * 5), "Use at most 4 topics."),
    ],
)
def test_plan_input_is_checked(course, topics, message):
    with pytest.raises(ValueError, match=message):
        make_plan(course, in_days(5), topics, TODAY)


# --- Plans for the predefined scenarios --------------------------------------


@pytest.mark.parametrize("name", ALL_SCENARIOS)
def test_scenario_plan_matches_the_network_decision(name):
    evidence = ALL_SCENARIOS[name]

    plan = plan_from_evidence(evidence, today=TODAY)

    assert plan.action == best_action(evidence).action
    assert plan.evidence == evidence
    assert plan.evidence is not evidence  # the shared scenario stays unchanged
    assert plan.course == "Demo course"
    assert [topic.name for topic in plan.topics] == ["Topic A", "Topic B", "Topic C"]
    assert days_left_state(plan.exam_date, TODAY) == evidence["DaysLeft"]
    assert plan.total_minutes == session_minutes(plan.action)


def test_evidence_with_four_topics_gives_four_named_topics():
    evidence = {
        "Difficulty_A": "Hard",
        "Difficulty_B": "Easy",
        "Difficulty_C": "Easy",
        "Difficulty_D": "Hard",
        "DaysLeft": "Few",
    }

    plan = plan_from_evidence(evidence, today=TODAY)

    assert plan.topics == (
        Topic("Topic A", "Hard"),
        Topic("Topic B", "Easy"),
        Topic("Topic C", "Easy"),
        Topic("Topic D", "Hard"),
    )
    assert plan.action == best_action(evidence).action


@pytest.mark.parametrize("topic_count", [2, 5])
def test_evidence_with_too_few_or_too_many_topics_is_rejected(topic_count):
    letters = "ABCDE"[:topic_count]
    evidence = {f"Difficulty_{letter}": "Hard" for letter in letters}
    evidence["DaysLeft"] = "Few"

    with pytest.raises(ValueError, match="3 or 4 Difficulty variables"):
        plan_from_evidence(evidence, today=TODAY)


def test_scenario_plan_accepts_a_matching_exam_date():
    plan = plan_from_evidence(
        ALL_SCENARIOS["average"], "COSC 329", TODAY, exam_date=in_days(20)
    )
    assert plan.course == "COSC 329"
    assert plan.days_until_exam == 20


def test_scenario_plan_rejects_an_exam_date_that_contradicts_days_left():
    with pytest.raises(ValueError, match="does not match DaysLeft"):
        plan_from_evidence(
            ALL_SCENARIOS["struggling"], today=TODAY, exam_date=in_days(20)
        )


def test_scenario_plan_uses_today_in_vancouver_by_default():
    plan = plan_from_evidence(ALL_SCENARIOS["advanced"])
    assert plan.today == vancouver_today()
