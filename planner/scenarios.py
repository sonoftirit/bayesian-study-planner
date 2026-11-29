"""Predefined student profiles used for the demo and the results.

Each scenario is only evidence. The recommended action is never stored here:
it always comes from the network and the utility function.
"""

SCENARIOS = {
    # Every concept is hard and the exam is close.
    "struggling": {
        "Difficulty_A": "Hard",
        "Difficulty_B": "Hard",
        "Difficulty_C": "Hard",
        "DaysLeft": "Few",
    },
    # One hard concept among easy ones, with time to spare.
    "average": {
        "Difficulty_A": "Easy",
        "Difficulty_B": "Hard",
        "Difficulty_C": "Easy",
        "DaysLeft": "Many",
    },
    # Every concept is easy and the exam is far away.
    "advanced": {
        "Difficulty_A": "Easy",
        "Difficulty_B": "Easy",
        "Difficulty_C": "Easy",
        "DaysLeft": "Many",
    },
}

# Extra scenarios for docs/results.md. Each changes one thing about a demo
# student, to show how the decision reacts to that change.
EXTRA_SCENARIOS = {
    # The advanced student, but the exam is only a few days away.
    "advanced-exam-soon": {**SCENARIOS["advanced"], "DaysLeft": "Few"},
    # The average student, but the exam is only a few days away.
    "average-exam-soon": {**SCENARIOS["average"], "DaysLeft": "Few"},
    # The struggling student, but with plenty of time before the exam.
    "struggling-more-time": {**SCENARIOS["struggling"], "DaysLeft": "Many"},
    # The average student with a second hard concept: between `average`
    # (one hard concept) and `struggling-more-time` (three).
    "two-hard-concepts": {**SCENARIOS["average"], "Difficulty_C": "Hard"},
}

# Everything that `python -m planner.main --scenario` can run.
ALL_SCENARIOS = {**SCENARIOS, **EXTRA_SCENARIOS}
