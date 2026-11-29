"""Checks that every number in docs/results.md still matches the model.

The tables in the document were printed with the helpers below. If a CPT or
the utility table changes, these tests fail until the document is updated.
"""

from itertools import product
from pathlib import Path

import pytest

from planner.decision import best_action, query_outcomes
from planner.network import ACTIONS, CONCEPTS, difficulty_node
from planner.scenarios import ALL_SCENARIOS

RESULTS = Path(__file__).resolve().parents[1] / "docs" / "results.md"


def margin(eus):
    """How far the best action is ahead of the second best."""
    ranked = sorted(eus.values())
    return ranked[-1] - ranked[-2]


def summary_row(name):
    """One row of the summary table, e.g. "| struggling | Hard, ... |"."""
    evidence = ALL_SCENARIOS[name]
    decision = best_action(evidence)
    cells = [
        f"**{eu:.2f}**" if action == decision.action else f"{eu:.2f}"
        for action, eu in decision.expected_utilities.items()
    ]
    states = ", ".join(evidence.values())
    return (
        f"| `{name}` | {states} | {' | '.join(cells)} | "
        f"{decision.action} | {margin(decision.expected_utilities):.2f} |"
    )


def detail_rows(name):
    """The per-action rows of one scenario's own table."""
    evidence = ALL_SCENARIOS[name]
    decision = best_action(evidence)
    rows = []
    for action in ACTIONS:
        outcomes = query_outcomes(evidence, action)
        p_pass = outcomes[("Pass", "Low")] + outcomes[("Pass", "High")]
        p_high = outcomes[("Pass", "High")] + outcomes[("Fail", "High")]
        eu = f"{decision.expected_utilities[action]:.2f}"
        if action == decision.action:
            eu = f"**{eu}**"
        rows.append(f"| {action} | {p_pass:.3f} | {p_high:.2f} | {eu} |")
    return rows


def decision_map_rows():
    """The best action for 0-3 hard concepts, with many or few days left."""
    rows = []
    for hard_count in range(len(CONCEPTS) + 1):
        cells = []
        for days_left in ["Many", "Few"]:
            # Which concepts are hard does not matter, only how many (see the
            # test below), so mark the first `hard_count` concepts as hard.
            evidence = {
                difficulty_node(c): "Hard" if i < hard_count else "Easy"
                for i, c in enumerate(CONCEPTS)
            }
            evidence["DaysLeft"] = days_left
            decision = best_action(evidence)
            cells.append(
                f"{decision.action} (+{margin(decision.expected_utilities):.2f})"
            )
        rows.append(f"| {hard_count} | {' | '.join(cells)} |")
    return rows


@pytest.fixture(scope="module")
def document():
    return RESULTS.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ALL_SCENARIOS)
def test_summary_table_matches_the_model(document, name):
    assert summary_row(name) in document


@pytest.mark.parametrize("name", ALL_SCENARIOS)
def test_scenario_table_matches_the_model(document, name):
    section = document.split(f"### `{name}`")[1].split("\n### ")[0]
    for row in detail_rows(name):
        assert row in section


def test_decision_map_matches_the_model(document):
    for row in decision_map_rows():
        assert row in document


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
