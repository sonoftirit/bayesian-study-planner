"""The Bayesian network: structure and hand-crafted CPTs.

The network covers one exam with 3 or 4 topics. Topics are named by letter
(A, B, C, ...), and each topic contributes two variables:

    Difficulty_<id> -> Mastery_<id> -> ExamSuccess

Every Mastery node also depends on today's Action. Stress depends on Action
and DaysLeft, and ExamSuccess depends on every Mastery node plus Stress. So a
network for N topics has 2N + 4 variables: 3 topics give 10 and 4 give 12.
The course asks for at least 3 concepts and a network of about 10 variables,
which is why the planner allows only 3 or 4 topics.

Every probability below is explained in docs/design.md.
"""

from itertools import product

from pgmpy.factors.discrete import TabularCPD
from pgmpy.models import DiscreteBayesianNetwork

MIN_TOPICS = 3
MAX_TOPICS = 4
TOPIC_IDS = ["A", "B", "C", "D"]

# The default 3-topic set, used by the demo scenarios and docs/results.md.
CONCEPTS = TOPIC_IDS[:3]

DIFFICULTY_STATES = ["Easy", "Hard"]
DAYS_LEFT_STATES = ["Few", "Many"]
ACTIONS = ["Intense", "Light", "Rest"]
MASTERY_STATES = ["Low", "High"]
STRESS_STATES = ["Low", "High"]
EXAM_STATES = ["Fail", "Pass"]

# P(Mastery = High | Difficulty, Action). Easy topics are mostly known
# already, so the action matters little; hard topics need focused study.
P_MASTERY_HIGH = {
    ("Easy", "Intense"): 0.95,
    ("Easy", "Light"): 0.92,
    ("Easy", "Rest"): 0.88,
    ("Hard", "Intense"): 0.90,
    ("Hard", "Light"): 0.60,
    ("Hard", "Rest"): 0.25,
}

# P(Stress = High | Action, DaysLeft). Long sessions and close deadlines both
# raise stress; resting is calming only when there is time to spare.
P_STRESS_HIGH = {
    ("Intense", "Few"): 0.70,
    ("Intense", "Many"): 0.50,
    ("Light", "Few"): 0.35,
    ("Light", "Many"): 0.20,
    ("Rest", "Few"): 0.40,
    ("Rest", "Many"): 0.05,
}

# P(ExamSuccess = Pass) is generated from a rule instead of hand-typed
# numbers: it depends on the SHARE of topics mastered, minus a penalty for
# high stress. The four anchors sit at shares 0, 1/3, 2/3 and 1 (with three
# topics: 0, 1, 2 or 3 mastered); other shares lie on the straight line
# between the two neighbouring anchors (with four topics the shares are 0,
# 1/4, 1/2, 3/4 and 1).
P_PASS_LOW_STRESS = [0.10, 0.35, 0.70, 0.95]
HIGH_STRESS_PENALTY = 0.15
MIN_PASS_PROBABILITY = 0.05

# Every share k/N with N = 3 or 4 lands on a value with at most 4 decimals
# (for example 1 of 4 topics gives 0.2875), so rounding to 4 decimals only
# removes floating-point noise and never changes a real value.
DECIMALS = 4


def allowed_topic_counts():
    """The allowed topic counts as user-facing text, e.g. "3 or 4"."""
    if MAX_TOPICS == MIN_TOPICS + 1:
        return f"{MIN_TOPICS} or {MAX_TOPICS}"
    return f"{MIN_TOPICS} to {MAX_TOPICS}"


def check_topic_count(topic_count):
    """Raise ValueError unless `topic_count` is MIN_TOPICS to MAX_TOPICS."""
    if (
        isinstance(topic_count, bool)
        or not isinstance(topic_count, int)
        or not MIN_TOPICS <= topic_count <= MAX_TOPICS
    ):
        raise ValueError(
            f"The number of topics must be {allowed_topic_counts()}, "
            f"got {topic_count!r}."
        )


def topic_ids(count):
    """The letters naming the first `count` topics, e.g. 3 -> ["A", "B", "C"]."""
    check_topic_count(count)
    return TOPIC_IDS[:count]


def difficulty_node(topic_id):
    return f"Difficulty_{topic_id}"


def mastery_node(topic_id):
    return f"Mastery_{topic_id}"


def mastery_high_probability(difficulty, action):
    """P(Mastery = High | Difficulty, Action) for one topic."""
    key = (difficulty, action)
    if key not in P_MASTERY_HIGH:
        raise ValueError(
            f"Difficulty must be one of {DIFFICULTY_STATES} and action one of "
            f"{ACTIONS}, got {difficulty!r} and {action!r}."
        )
    return P_MASTERY_HIGH[key]


def two_state_rows(p_second):
    """CPT rows [P(first state), P(second state)] from P(second state) values.

    Rounding keeps values like 0.05 from showing up as 0.050000000000000044.
    """
    return [[round(1 - p, DECIMALS) for p in p_second], p_second]


def pass_probability(mastered_count, stress, topic_count=3):
    """P(ExamSuccess = Pass) given how many topics are mastered and the stress.

    With 3 topics this is exactly the anchor table; with other counts the
    share mastered is placed on the same scale and read off by straight-line
    interpolation, so "half the topics mastered" means the same everywhere.
    """
    check_topic_count(topic_count)
    if (
        isinstance(mastered_count, bool)
        or not isinstance(mastered_count, int)
        or not 0 <= mastered_count <= topic_count
    ):
        raise ValueError(
            f"Mastered topics must be a whole number from 0 to {topic_count}, "
            f"got {mastered_count!r}."
        )
    if stress not in STRESS_STATES:
        raise ValueError(f"Stress must be one of {STRESS_STATES}, got {stress!r}.")

    # Position on the anchor scale: 0 for no topics, 3 for all of them.
    segments = len(P_PASS_LOW_STRESS) - 1
    position = mastered_count * segments / topic_count
    left = min(int(position), segments - 1)
    low, high = P_PASS_LOW_STRESS[left], P_PASS_LOW_STRESS[left + 1]
    p = low + (high - low) * (position - left)

    if stress == "High":
        p = max(MIN_PASS_PROBABILITY, p - HIGH_STRESS_PENALTY)
    # Rounding keeps values like 0.2 from showing up as 0.19999999999999998.
    return round(p, DECIMALS)


def build_model(topic_count=3):
    """Build the network for `topic_count` topics with all CPTs checked."""
    ids = topic_ids(topic_count)
    edges = []
    for topic_id in ids:
        edges.append((difficulty_node(topic_id), mastery_node(topic_id)))
        edges.append(("Action", mastery_node(topic_id)))
        edges.append((mastery_node(topic_id), "ExamSuccess"))
    edges += [
        ("Action", "Stress"),
        ("DaysLeft", "Stress"),
        ("Stress", "ExamSuccess"),
    ]
    model = DiscreteBayesianNetwork(edges)

    model.add_cpds(
        *[_difficulty_cpd(topic_id) for topic_id in ids],
        _days_left_cpd(),
        _action_cpd(),
        *[_mastery_cpd(topic_id) for topic_id in ids],
        _stress_cpd(),
        _exam_success_cpd(ids),
    )
    model.check_model()
    return model


# Root nodes. Difficulty, DaysLeft and Action are always given as evidence,
# so their priors are uniform: they never affect a query result.


def _difficulty_cpd(topic_id):
    node = difficulty_node(topic_id)
    return TabularCPD(node, 2, [[0.5], [0.5]], state_names={node: DIFFICULTY_STATES})


def _days_left_cpd():
    return TabularCPD(
        "DaysLeft", 2, [[0.5], [0.5]], state_names={"DaysLeft": DAYS_LEFT_STATES}
    )


def _action_cpd():
    return TabularCPD(
        "Action", 3, [[1 / 3], [1 / 3], [1 / 3]], state_names={"Action": ACTIONS}
    )


# Child nodes. pgmpy orders CPT columns so the last parent changes fastest,
# which is the same order itertools.product produces.


def _mastery_cpd(topic_id):
    node = mastery_node(topic_id)
    parent = difficulty_node(topic_id)
    high = [P_MASTERY_HIGH[key] for key in product(DIFFICULTY_STATES, ACTIONS)]
    return TabularCPD(
        node,
        2,
        two_state_rows(high),
        evidence=[parent, "Action"],
        evidence_card=[2, 3],
        state_names={
            node: MASTERY_STATES,
            parent: DIFFICULTY_STATES,
            "Action": ACTIONS,
        },
    )


def _stress_cpd():
    high = [P_STRESS_HIGH[key] for key in product(ACTIONS, DAYS_LEFT_STATES)]
    return TabularCPD(
        "Stress",
        2,
        two_state_rows(high),
        evidence=["Action", "DaysLeft"],
        evidence_card=[3, 2],
        state_names={
            "Stress": STRESS_STATES,
            "Action": ACTIONS,
            "DaysLeft": DAYS_LEFT_STATES,
        },
    )


def _exam_success_cpd(ids):
    """One column per combination of mastery states and stress: 2^(N+1)."""
    mastery_parents = [mastery_node(topic_id) for topic_id in ids]
    passes = []
    for *masteries, stress in product(*[MASTERY_STATES] * len(ids), STRESS_STATES):
        passes.append(pass_probability(masteries.count("High"), stress, len(ids)))
    return TabularCPD(
        "ExamSuccess",
        2,
        two_state_rows(passes),
        evidence=[*mastery_parents, "Stress"],
        evidence_card=[2] * (len(ids) + 1),
        state_names={
            "ExamSuccess": EXAM_STATES,
            **{parent: MASTERY_STATES for parent in mastery_parents},
            "Stress": STRESS_STATES,
        },
    )
