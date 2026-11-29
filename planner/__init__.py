"""Bayesian study planner: picks today's study action and adds it to Google Calendar."""

import warnings

# pgmpy 1.1.2 warns, as soon as it is imported, about one of its own modules
# that this project never uses. Hide that one warning so it does not clutter
# the program's output. This runs before any planner module imports pgmpy.
warnings.filterwarnings(
    "ignore",
    message="`pgmpy.estimators.StructureScore` is deprecated",
    category=FutureWarning,
)
