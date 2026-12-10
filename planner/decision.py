"""Inference and decision: which action gives the best expected outcome.

Inference task: for an exam with N topics (3 or 4) and each action a, compute

    P(ExamSuccess, Stress | Difficulty_A, ..., Difficulty_<Nth letter>,
                            DaysLeft, Action=a)

ExamSuccess and Stress are the query variables. They are queried jointly
because the utility function scores each (ExamSuccess, Stress) pair. The
number of topics is read from the evidence: one Difficulty variable per topic.

Decision: the expected utility of an action is the probability-weighted
average of those scores, and the planner picks the action with the highest one.
"""

from functools import cache
from typing import NamedTuple

from pgmpy.inference import VariableElimination

from planner.network import (
    ACTIONS,
    DAYS_LEFT_STATES,
    DIFFICULTY_STATES,
    MAX_TOPICS,
    MIN_TOPICS,
    allowed_topic_counts,
    build_model,
    check_topic_count,
    difficulty_node,
    topic_ids,
)

QUERY_VARIABLES = ["ExamSuccess", "Stress"]

# U(ExamSuccess, Stress). Passing matters most; low stress is a bonus.
UTILITY = {
    ("Pass", "Low"): 100,
    ("Pass", "High"): 70,
    ("Fail", "Low"): 20,
    ("Fail", "High"): 0,
}


class Decision(NamedTuple):
    """The chosen action, the expected utility of every action, and (when
    filled by best_action) the query_outcomes result for every action."""

    action: str
    expected_utilities: dict[str, float]
    outcomes: dict[str, dict] | None = None


def evidence_states(topic_count):
    """The observed variables for `topic_count` topics and their allowed states.

    The planner always needs every one of them: if one were missing, pgmpy
    would quietly average over it and return a plausible-looking but wrong
    answer.
    """
    return {
        **{
            difficulty_node(topic_id): DIFFICULTY_STATES
            for topic_id in topic_ids(topic_count)
        },
        "DaysLeft": DAYS_LEFT_STATES,
    }


def get_inference(topic_count=3):
    """The inference engine for `topic_count` topics, built once and reused."""
    check_topic_count(topic_count)
    # A separate cached helper, so get_inference() and get_inference(3)
    # share one engine instead of being cached as two different calls.
    return _build_inference(topic_count)


@cache
def _build_inference(topic_count):
    return VariableElimination(build_model(topic_count))


def validate_evidence(evidence):
    """Raise ValueError unless `evidence` sets exactly the observed variables.

    The topic count is the number of Difficulty_* keys; they must be the first
    letters in order (Difficulty_A, Difficulty_B, ...) with no gaps. Returns
    the topic count so callers do not have to work it out again.
    """
    difficulty_keys = [
        key
        for key in evidence
        if isinstance(key, str) and key.startswith("Difficulty_")
    ]
    topic_count = len(difficulty_keys)
    if not MIN_TOPICS <= topic_count <= MAX_TOPICS:
        raise ValueError(
            f"Evidence must set {allowed_topic_counts()} Difficulty variables "
            f"(Difficulty_A, Difficulty_B, ... in order), got {topic_count}: "
            f"{sorted(difficulty_keys)}."
        )

    expected = evidence_states(topic_count)
    missing = expected.keys() - evidence.keys()
    unexpected = evidence.keys() - expected.keys()
    if missing or unexpected:
        raise ValueError(
            f"Evidence must set exactly {sorted(expected)}; "
            f"missing {sorted(missing)}, unexpected {sorted(unexpected, key=str)}."
        )
    for variable, state in evidence.items():
        if state not in expected[variable]:
            raise ValueError(
                f"{variable} must be one of {expected[variable]}, got {state!r}."
            )
    return topic_count


def query_outcomes(evidence, action):
    """Return P(ExamSuccess, Stress | evidence, Action=action) as a dict.

    `evidence` maps each Difficulty node and DaysLeft to a state, for example
    {"Difficulty_A": "Hard", ..., "DaysLeft": "Few"}. The result maps each
    (exam_success, stress) pair, such as ("Pass", "Low"), to its probability.
    """
    topic_count = validate_evidence(evidence)
    if action not in ACTIONS:
        raise ValueError(f"Action must be one of {ACTIONS}, got {action!r}.")

    joint = get_inference(topic_count).query(
        QUERY_VARIABLES,
        evidence={**evidence, "Action": action},
        joint=True,
        show_progress=False,
    )
    return {
        (success, stress): float(joint.get_value(ExamSuccess=success, Stress=stress))
        for success in joint.state_names["ExamSuccess"]
        for stress in joint.state_names["Stress"]
    }


def expected_utility(outcomes):
    """EU = sum of P(outcome) * U(outcome) over the four outcomes."""
    return sum(p * UTILITY[outcome] for outcome, p in outcomes.items())


def pass_chance(outcomes):
    """P(ExamSuccess = Pass) from a query_outcomes result."""
    return outcomes[("Pass", "Low")] + outcomes[("Pass", "High")]


def high_stress_chance(outcomes):
    """P(Stress = High) from a query_outcomes result."""
    return outcomes[("Pass", "High")] + outcomes[("Fail", "High")]


def best_action(evidence):
    """Score every action and return the one with the highest expected utility.

    On an exact tie the action listed first in ACTIONS wins, because max()
    keeps the first maximum it sees. That makes the result deterministic.
    """
    outcomes = {action: query_outcomes(evidence, action) for action in ACTIONS}
    expected_utilities = {
        action: expected_utility(outcomes[action]) for action in ACTIONS
    }
    action = max(expected_utilities, key=expected_utilities.get)
    return Decision(action, expected_utilities, outcomes)
