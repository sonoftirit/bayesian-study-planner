"""Checks the predefined demo scenarios and the actions the planner picks."""

import pytest

from planner.decision import best_action, validate_evidence
from planner.scenarios import ALL_SCENARIOS, EXTRA_SCENARIOS, SCENARIOS

# What the assignment expects for each demo student. These are checked against
# the model's output; the planner itself never looks at this table.
EXPECTED_ACTIONS = {
    "struggling": "Intense",
    "average": "Light",
    "advanced": "Rest",
}

# The winner must beat the runner-up by at least this many utility points, so a
# small change to one probability cannot quietly flip a demo result.
MIN_MARGIN = 1.0

DIFFICULTIES = ["Difficulty_A", "Difficulty_B", "Difficulty_C"]


def test_the_three_demo_scenarios_exist():
    assert set(SCENARIOS) == set(EXPECTED_ACTIONS)


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_evidence_is_valid(name):
    validate_evidence(SCENARIOS[name])


def test_scenarios_match_the_assignment_profiles():
    struggling = SCENARIOS["struggling"]
    average = SCENARIOS["average"]
    advanced = SCENARIOS["advanced"]

    assert all(struggling[d] == "Hard" for d in DIFFICULTIES)
    assert struggling["DaysLeft"] == "Few"
    assert {average[d] for d in DIFFICULTIES} == {"Easy", "Hard"}  # mixed
    assert average["DaysLeft"] == "Many"
    assert all(advanced[d] == "Easy" for d in DIFFICULTIES)
    assert advanced["DaysLeft"] == "Many"


@pytest.mark.parametrize(("name", "expected"), EXPECTED_ACTIONS.items())
def test_scenario_gets_the_expected_action(name, expected):
    assert best_action(SCENARIOS[name]).action == expected


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_winner_is_clear(name):
    eus = sorted(best_action(SCENARIOS[name]).expected_utilities.values())
    assert eus[-1] - eus[-2] >= MIN_MARGIN


# --- Extra scenarios for docs/results.md -------------------------------------

# Each extra scenario: the demo student it starts from, the one thing it
# changes, and the action the results document reports for it.
EXTRA_EXPECTATIONS = {
    "advanced-exam-soon": ("advanced", "DaysLeft", "Light"),
    "average-exam-soon": ("average", "DaysLeft", "Light"),
    "struggling-more-time": ("struggling", "DaysLeft", "Intense"),
    "two-hard-concepts": ("average", "Difficulty_C", "Intense"),
}


def test_every_extra_scenario_is_checked():
    assert set(EXTRA_SCENARIOS) == set(EXTRA_EXPECTATIONS)


def test_extra_scenarios_do_not_replace_the_demo_students():
    # No extra scenario may reuse (and so hide) a demo student's name.
    assert not set(SCENARIOS) & set(EXTRA_SCENARIOS)
    assert set(ALL_SCENARIOS) == set(SCENARIOS) | set(EXTRA_SCENARIOS)


@pytest.mark.parametrize("name", EXTRA_SCENARIOS)
def test_extra_scenario_changes_exactly_one_thing(name):
    base, changed, _ = EXTRA_EXPECTATIONS[name]
    validate_evidence(EXTRA_SCENARIOS[name])
    differences = {
        variable
        for variable, state in EXTRA_SCENARIOS[name].items()
        if SCENARIOS[base][variable] != state
    }
    assert differences == {changed}


@pytest.mark.parametrize("name", EXTRA_SCENARIOS)
def test_extra_scenario_gets_the_documented_action(name):
    _, _, expected = EXTRA_EXPECTATIONS[name]
    eus = best_action(EXTRA_SCENARIOS[name]).expected_utilities
    ranked = sorted(eus.values())

    assert max(eus, key=eus.get) == expected
    assert ranked[-1] - ranked[-2] >= MIN_MARGIN
