"""Checks that docs/results.md still matches the model.

Every table in the document is rebuilt here from the model and compared row by
row, so a changed number, a missing row or a stale extra row all fail. The
"Chosen: ..." sentences, the near-tie figures, the margins quoted for the
4-topic student and the calendar table are checked too. The rest of the prose
is not; update it by hand when the tables change.
"""

import datetime
from itertools import product
from pathlib import Path

import pytest

from planner.calendar_client import EVENT_TYPES, STUDY_START
from planner.decision import (
    best_action,
    high_stress_chance,
    pass_chance,
    query_outcomes,
)
from planner.network import ACTIONS, CONCEPTS, difficulty_node, topic_ids
from planner.scenarios import ALL_SCENARIOS, EXTRA_SCENARIOS, SCENARIOS
from planner.study_plan import Topic, format_minutes, make_plan

RESULTS = Path(__file__).resolve().parents[1] / "docs" / "results.md"

# The demo student each extra scenario starts from (see planner/scenarios.py).
BASE_SCENARIO = {
    "advanced-exam-soon": "advanced",
    "average-exam-soon": "average",
    "struggling-more-time": "struggling",
    "two-hard-concepts": "average",
}

# The 4-topic student in the "More topics" section, in the order typed in.
FOUR_TOPICS = (
    Topic("Probability", "Easy"),
    Topic("Bayes' theorem", "Hard"),
    Topic("Bayesian networks", "Hard"),
    Topic("Utility", "Easy"),
)
FOUR_TOPICS_HEADING = "## More topics: a 4-topic student"
# Any fixed day works: only the distance to the exam (2 days: Few) matters.
TODAY = datetime.date(2026, 12, 1)


# --- Rebuilding the tables from the model ------------------------------------


def margin(eus):
    """How far the best action is ahead of the second best.

    Uses the values rounded as printed, so the document's arithmetic adds up.
    """
    ranked = sorted(round(eu, 2) for eu in eus.values())
    return f"{ranked[-1] - ranked[-2]:.2f}"


def eu_cell(eu, is_best):
    return f"**{eu:.2f}**" if is_best else f"{eu:.2f}"


def summary_rows():
    rows = []
    for name, evidence in ALL_SCENARIOS.items():
        decision = best_action(evidence)
        eus = decision.expected_utilities
        cells = [eu_cell(eus[a], a == decision.action) for a in ACTIONS]
        states = [evidence[difficulty_node(c)] for c in CONCEPTS]
        states.append(evidence["DaysLeft"])
        rows.append(
            f"| `{name}` | {', '.join(states)} | {' | '.join(cells)} | "
            f"{decision.action} | {margin(eus)} |"
        )
    return rows


def detail_rows(name):
    evidence = ALL_SCENARIOS[name]
    decision = best_action(evidence)
    rows = []
    for action in ACTIONS:
        outcomes = query_outcomes(evidence, action)
        p_pass = outcomes[("Pass", "Low")] + outcomes[("Pass", "High")]
        p_high = outcomes[("Pass", "High")] + outcomes[("Fail", "High")]
        eu = eu_cell(decision.expected_utilities[action], action == decision.action)
        rows.append(f"| {action} | {p_pass:.3f} | {p_high:.2f} | {eu} |")
    return rows


def evidence_with_hard_concepts(hard_count, days_left):
    """Mark the first `hard_count` concepts as hard. Which ones does not
    matter, only how many (checked by the last test in this file)."""
    evidence = {
        difficulty_node(c): "Hard" if i < hard_count else "Easy"
        for i, c in enumerate(CONCEPTS)
    }
    evidence["DaysLeft"] = days_left
    return evidence


def decision_map_rows():
    rows = []
    for hard_count in range(len(CONCEPTS) + 1):
        cells = []
        for days_left in ["Many", "Few"]:
            decision = best_action(evidence_with_hard_concepts(hard_count, days_left))
            cells.append(f"{decision.action} (+{margin(decision.expected_utilities)})")
        rows.append(f"| {hard_count} | {' | '.join(cells)} |")
    return rows


def four_topic_plan(topics=FOUR_TOPICS):
    exam_date = TODAY + datetime.timedelta(days=2)
    return make_plan("COSC 329", exam_date, topics, TODAY)


def four_topic_input_rows():
    """Each topic with the network letter it gets and its difficulty as the
    network sees it (read back from the plan's evidence)."""
    plan = four_topic_plan()
    letters = topic_ids(len(plan.topics))
    return [
        f"| {topic.name} ({letter}) | {plan.evidence[difficulty_node(letter)]} |"
        for topic, letter in zip(plan.topics, letters, strict=True)
    ]


def four_topic_detail_rows():
    decision = four_topic_plan().decision
    rows = []
    for action in ACTIONS:
        outcomes = decision.outcomes[action]
        p_pass = pass_chance(outcomes)
        p_high = high_stress_chance(outcomes)
        eu = eu_cell(decision.expected_utilities[action], action == decision.action)
        rows.append(f"| {action} | {p_pass:.3f} | {p_high:.2f} | {eu} |")
    return rows


def four_topic_time_rows():
    return [
        f"| {time.name} | {time.difficulty} | {format_minutes(time.minutes)} |"
        for time in four_topic_plan().topic_times
    ]


def calendar_rows():
    rows = []
    for action, event_type in EVENT_TYPES.items():
        if event_type.hours is None:
            rows.append(f'| {action} | All-day "{event_type.title}" |')
        else:
            start = datetime.datetime.combine(datetime.date.today(), STUDY_START)
            end = start + datetime.timedelta(hours=event_type.hours)
            rows.append(
                f'| {action} | "{event_type.title}", {start:%H:%M} to {end:%H:%M} |'
            )
    return rows


# --- Reading the document ----------------------------------------------------


@pytest.fixture(scope="module")
def document():
    return RESULTS.read_text(encoding="utf-8")


def section(document, name):
    """The text under the "### `name`" heading, up to the next heading."""
    heading = f"### `{name}`"
    assert document.count(heading) == 1, f"expected one section for {name}"
    after = document.split(heading)[1]
    return after.split("\n## ")[0].split("\n### ")[0]


def four_topic_section(document):
    """The text of the "More topics" section, up to the next heading."""
    assert document.count(FOUR_TOPICS_HEADING) == 1
    return document.split(FOUR_TOPICS_HEADING)[1].split("\n## ")[0]


def table(text, header_start):
    """The body rows of the one table whose header line starts as given."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith(header_start)]
    assert len(starts) == 1, f"expected one table starting {header_start!r}"
    rows = []
    for line in lines[starts[0] + 2 :]:  # skip the header and the |---| line
        if not line.startswith("|"):
            break
        rows.append(line)
    return rows


# --- Tests -------------------------------------------------------------------


def test_summary_table_matches_the_model(document):
    assert table(document, "| Scenario |") == summary_rows()


@pytest.mark.parametrize("name", ALL_SCENARIOS)
def test_scenario_table_matches_the_model(document, name):
    assert table(section(document, name), "| Action | P(Pass)") == detail_rows(name)


@pytest.mark.parametrize("name", SCENARIOS)
def test_demo_student_names_the_chosen_action(document, name):
    action = best_action(SCENARIOS[name]).action
    assert f"**Chosen: {action}.**" in section(document, name)


@pytest.mark.parametrize("name", EXTRA_SCENARIOS)
def test_extra_scenario_says_how_the_choice_changed(document, name):
    action = best_action(EXTRA_SCENARIOS[name]).action
    before = best_action(SCENARIOS[BASE_SCENARIO[name]]).action
    change = "unchanged" if action == before else f"was {before}"
    assert f"**Chosen: {action} ({change})" in section(document, name)


def test_decision_map_matches_the_model(document):
    assert table(document, "| Hard concepts |") == decision_map_rows()


def test_near_tie_figures_match_the_model(document):
    eus = best_action(evidence_with_hard_concepts(2, "Few")).expected_utilities
    assert f"({eus['Light']:.2f} vs {eus['Intense']:.2f})" in document


def test_four_topic_tables_match_the_model(document):
    text = four_topic_section(document)
    assert table(text, "| Topic (network letter) |") == four_topic_input_rows()
    assert table(text, "| Action | P(Pass)") == four_topic_detail_rows()
    assert table(text, "| Topic | Difficulty | Time today |") == four_topic_time_rows()


def test_four_topic_choice_and_margins_match_the_model(document):
    text = four_topic_section(document)
    decision = four_topic_plan().decision
    eus = decision.expected_utilities
    assert f"**Chosen: {decision.action}**, by {margin(eus)} points." in text
    # The 3-topic situations it is compared with: 1 and 2 of 3 hard, few days.
    one_hard = best_action(evidence_with_hard_concepts(1, "Few"))
    assert one_hard.action == "Light"
    assert f"(Light by {margin(one_hard.expected_utilities)})" in text
    near_tie = best_action(evidence_with_hard_concepts(2, "Few"))
    assert near_tie.action == "Light"
    assert f"(Light by only {margin(near_tie.expected_utilities)})" in text
    # One more hard topic: the fourth one, Utility, becomes hard as well.
    harder = four_topic_plan((*FOUR_TOPICS[:3], Topic("Utility", "Hard"))).decision
    switch = f"switches to Intense (by {margin(harder.expected_utilities)} points)"
    assert harder.action == "Intense"
    assert switch in text


def test_calendar_table_matches_the_event_types(document):
    assert table(document, "| Action | Event |") == calendar_rows()


def test_only_the_number_of_hard_concepts_matters():
    # The document's decision map relies on this: all concepts share one CPT,
    # and ExamSuccess counts mastered concepts, so swapping concepts changes
    # nothing.
    for days_left in ["Many", "Few"]:
        by_count = {}
        for states in product(["Easy", "Hard"], repeat=len(CONCEPTS)):
            evidence = {
                difficulty_node(c): s for c, s in zip(CONCEPTS, states, strict=True)
            }
            evidence["DaysLeft"] = days_left
            eus = best_action(evidence).expected_utilities
            by_count.setdefault(states.count("Hard"), []).append(eus)
        for results in by_count.values():
            for eus in results:
                assert eus == pytest.approx(results[0])
