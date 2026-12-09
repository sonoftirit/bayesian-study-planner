"""Checks that the network matches the design in docs/design.md.

Most checks use the default 3-topic network; the last section checks every
allowed topic count (3 or 4).
"""

from itertools import product

import numpy as np
import pytest

from planner.network import (
    ACTIONS,
    CONCEPTS,
    MAX_TOPICS,
    MIN_TOPICS,
    P_MASTERY_HIGH,
    P_PASS_LOW_STRESS,
    P_STRESS_HIGH,
    TOPIC_IDS,
    build_model,
    check_topic_count,
    mastery_high_probability,
    pass_probability,
    topic_ids,
)


@pytest.fixture(scope="module")
def model():
    return build_model()


def test_model_is_valid(model):
    assert model.check_model()


def test_model_size_fits_assignment(model):
    nodes = set(model.nodes())
    # The assignment allows up to 10 variables; this design uses exactly 10.
    assert len(nodes) == 10
    assert len([n for n in nodes if n.startswith("Difficulty_")]) >= 3


def test_edges_match_design(model):
    expected = {
        ("Difficulty_A", "Mastery_A"),
        ("Difficulty_B", "Mastery_B"),
        ("Difficulty_C", "Mastery_C"),
        ("Action", "Mastery_A"),
        ("Action", "Mastery_B"),
        ("Action", "Mastery_C"),
        ("Action", "Stress"),
        ("DaysLeft", "Stress"),
        ("Mastery_A", "ExamSuccess"),
        ("Mastery_B", "ExamSuccess"),
        ("Mastery_C", "ExamSuccess"),
        ("Stress", "ExamSuccess"),
    }
    assert set(model.edges()) == expected


def test_every_cpt_column_sums_to_one(model):
    for cpd in model.get_cpds():
        column_sums = cpd.get_values().sum(axis=0)
        assert np.allclose(column_sums, 1.0), cpd.variable


def test_every_probability_is_between_zero_and_one(model):
    for cpd in model.get_cpds():
        values = cpd.get_values()
        assert (values >= 0).all() and (values <= 1).all(), cpd.variable


def test_states_are_named(model):
    expected = {
        "DaysLeft": ["Few", "Many"],
        "Action": ACTIONS,
        "Stress": ["Low", "High"],
        "ExamSuccess": ["Fail", "Pass"],
    }
    for concept in CONCEPTS:
        expected[f"Difficulty_{concept}"] = ["Easy", "Hard"]
        expected[f"Mastery_{concept}"] = ["Low", "High"]
    for node, states in expected.items():
        assert model.get_cpds(node).state_names[node] == states, node


@pytest.mark.parametrize("concept", CONCEPTS)
def test_mastery_cpt_values_land_in_the_right_columns(model, concept):
    cpd = model.get_cpds(f"Mastery_{concept}")
    for (difficulty, action), p_high in P_MASTERY_HIGH.items():
        states = {
            f"Mastery_{concept}": "High",
            f"Difficulty_{concept}": difficulty,
            "Action": action,
        }
        assert cpd.get_value(**states) == pytest.approx(p_high)


def test_stress_cpt_values_land_in_the_right_columns(model):
    cpd = model.get_cpds("Stress")
    for (action, days_left), p_high in P_STRESS_HIGH.items():
        value = cpd.get_value(Stress="High", Action=action, DaysLeft=days_left)
        assert value == pytest.approx(p_high)


def test_exam_success_cpt_uses_the_pass_rule_in_all_16_columns(model):
    cpd = model.get_cpds("ExamSuccess")
    for a, b, c, stress in product(["Low", "High"], repeat=4):
        value = cpd.get_value(
            ExamSuccess="Pass", Mastery_A=a, Mastery_B=b, Mastery_C=c, Stress=stress
        )
        mastered = [a, b, c].count("High")
        assert value == pytest.approx(pass_probability(mastered, stress))


def test_pass_probability_rises_with_each_mastered_concept():
    for stress in ["Low", "High"]:
        values = [pass_probability(k, stress) for k in range(4)]
        assert values == sorted(values)
        assert len(set(values)) == 4


def test_high_stress_never_helps_and_stays_positive():
    for k in range(4):
        assert pass_probability(k, "High") <= pass_probability(k, "Low")
        assert pass_probability(k, "High") >= 0.05


def test_mastery_is_higher_for_easy_concepts_and_more_study():
    for action in ACTIONS:
        assert P_MASTERY_HIGH[("Easy", action)] > P_MASTERY_HIGH[("Hard", action)]
    for difficulty in ["Easy", "Hard"]:
        intense, light, rest = (P_MASTERY_HIGH[(difficulty, a)] for a in ACTIONS)
        assert intense > light > rest


def test_stress_is_higher_when_the_exam_is_close():
    for action in ACTIONS:
        assert P_STRESS_HIGH[(action, "Few")] > P_STRESS_HIGH[(action, "Many")]


# --- Any allowed number of topics --------------------------------------------


TOPIC_COUNTS = list(range(MIN_TOPICS, MAX_TOPICS + 1))


def test_only_three_or_four_topics_are_allowed():
    # The course asks for at least 3 concepts and a network of about 10
    # variables: 3 topics give 10 variables and 4 give 12.
    assert (MIN_TOPICS, MAX_TOPICS) == (3, 4)
    assert TOPIC_COUNTS == [3, 4]


@pytest.fixture(scope="module", params=TOPIC_COUNTS, ids=lambda n: f"{n}-topics")
def any_model(request):
    return request.param, build_model(request.param)


def test_topic_ids_are_the_first_letters():
    assert topic_ids(3) == CONCEPTS == ["A", "B", "C"]
    assert topic_ids(4) == TOPIC_IDS == ["A", "B", "C", "D"]


@pytest.mark.parametrize("count", [0, 1, 2, 5, 6, -1, 2.5, "3", True, None])
def test_topic_ids_rejects_a_bad_count(count):
    with pytest.raises(ValueError, match="number of topics"):
        topic_ids(count)


@pytest.mark.parametrize("count", [2, 5])
def test_one_below_or_above_the_limits_is_rejected(count):
    with pytest.raises(ValueError, match="number of topics must be 3 or 4, got"):
        check_topic_count(count)
    with pytest.raises(ValueError, match="number of topics"):
        build_model(count)


def test_four_topic_model_has_twelve_variables():
    nodes = set(build_model(4).nodes())
    assert len(nodes) == 12
    assert {"Difficulty_D", "Mastery_D"} <= nodes


def test_every_topic_count_builds_a_valid_model(any_model):
    topic_count, model = any_model
    assert model.check_model()
    assert len(model.nodes()) == 2 * topic_count + 4
    ids = topic_ids(topic_count)
    assert set(model.get_parents("ExamSuccess")) == {
        *(f"Mastery_{t}" for t in ids),
        "Stress",
    }
    for cpd in model.get_cpds():
        assert np.allclose(cpd.get_values().sum(axis=0), 1.0), cpd.variable


def test_exam_success_cpt_has_a_column_per_combination(any_model):
    topic_count, model = any_model
    cpd = model.get_cpds("ExamSuccess")
    assert cpd.get_values().shape == (2, 2 ** (topic_count + 1))
    ids = topic_ids(topic_count)
    for *masteries, stress in product(["Low", "High"], repeat=topic_count + 1):
        states = {f"Mastery_{t}": m for t, m in zip(ids, masteries, strict=True)}
        value = cpd.get_value(ExamSuccess="Pass", Stress=stress, **states)
        expected = pass_probability(masteries.count("High"), stress, topic_count)
        assert value == pytest.approx(expected)


def test_three_topic_cpt_is_the_original_16_column_table():
    # The table before topics became configurable: P(Pass) looked up by the
    # number of mastered concepts, with the 0.15 stress penalty and 0.05 floor.
    old_low = [0.10, 0.35, 0.70, 0.95]
    old_high = [0.05, 0.20, 0.55, 0.80]
    old_pass = [
        (old_high if stress == "High" else old_low)[(a, b, c).count("High")]
        for a, b, c, stress in product(["Low", "High"], repeat=4)
    ]
    old_fail = [round(1 - p, 2) for p in old_pass]

    values = build_model().get_cpds("ExamSuccess").get_values()

    assert values[1].tolist() == old_pass
    assert values[0].tolist() == old_fail


# Hand-calculated: the share mastered is placed on the anchor scale
# (0, 1/3, 2/3, 1 -> 0.10, 0.35, 0.70, 0.95) and read off the straight line.
# With 4 topics the shares are 0, 1/4, 1/2, 3/4 and 1:
#   1/4 is 3/4 of the way from share 0 to 1/3:   0.10 + 0.75 * 0.25 = 0.2875
#   1/2 is 1/2 of the way from 1/3 to 2/3:       0.35 + 0.50 * 0.35 = 0.525
#   3/4 is 1/4 of the way from 2/3 to 1:         0.70 + 0.25 * 0.25 = 0.7625
# High stress subtracts 0.15 but never goes below 0.05:
#   0.10 -> 0.05 (floor), 0.2875 -> 0.1375, 0.525 -> 0.375,
#   0.7625 -> 0.6125, 0.95 -> 0.80.
@pytest.mark.parametrize(
    ("topic_count", "low_stress", "high_stress"),
    [
        (3, [0.10, 0.35, 0.70, 0.95], [0.05, 0.20, 0.55, 0.80]),
        (
            4,
            [0.10, 0.2875, 0.525, 0.7625, 0.95],
            [0.05, 0.1375, 0.375, 0.6125, 0.80],
        ),
    ],
)
def test_pass_probability_interpolates_between_the_anchors(
    topic_count, low_stress, high_stress
):
    for mastered in range(topic_count + 1):
        low = pass_probability(mastered, "Low", topic_count)
        high = pass_probability(mastered, "High", topic_count)
        assert low == low_stress[mastered]
        assert high == pytest.approx(high_stress[mastered], abs=1e-12)


@pytest.mark.parametrize("topic_count", TOPIC_COUNTS)
def test_pass_probability_never_drops_with_more_mastered_topics(topic_count):
    for stress in ["Low", "High"]:
        values = [
            pass_probability(k, stress, topic_count) for k in range(topic_count + 1)
        ]
        assert values == sorted(values)
        assert values[0] >= 0.05 and values[-1] <= 0.95


@pytest.mark.parametrize("topic_count", TOPIC_COUNTS)
def test_pass_probability_rounding_only_removes_float_noise(topic_count):
    # Every share k/N with N = 3 or 4 has an exact value with at most 4 decimals,
    # so the rounded result must equal the unrounded straight-line value.
    for k in range(topic_count + 1):
        position = 3 * k / topic_count
        left = min(int(position), 2)
        low, high = P_PASS_LOW_STRESS[left], P_PASS_LOW_STRESS[left + 1]
        exact = low + (high - low) * (position - left)
        assert pass_probability(k, "Low", topic_count) == pytest.approx(
            exact, abs=1e-12
        )


@pytest.mark.parametrize(
    ("mastered", "stress", "topic_count", "message"),
    [
        (-1, "Low", 3, "Mastered topics"),
        (4, "Low", 3, "Mastered topics"),
        (1.0, "Low", 3, "Mastered topics"),
        (5, "Low", 4, "Mastered topics"),
        (0, "Low", 0, "number of topics"),
        (0, "Low", 2, "number of topics"),
        (0, "Low", 5, "number of topics"),
        (1, "high", 3, "Stress must be one of"),
    ],
)
def test_pass_probability_rejects_bad_arguments(mastered, stress, topic_count, message):
    with pytest.raises(ValueError, match=message):
        pass_probability(mastered, stress, topic_count)


def test_mastery_high_probability_reads_the_table():
    for (difficulty, action), p_high in P_MASTERY_HIGH.items():
        assert mastery_high_probability(difficulty, action) == p_high


@pytest.mark.parametrize(("difficulty", "action"), [("easy", "Rest"), ("Hard", "Nap")])
def test_mastery_high_probability_rejects_bad_input(difficulty, action):
    with pytest.raises(ValueError, match="Difficulty must be one of"):
        mastery_high_probability(difficulty, action)
