"""Today's study plan: what to do today and how to split the study time.

This is the one place that turns what the user typed (course, exam date and
topics) into a plan. The command-line program and the GUI both call
make_plan, so they always check the input the same way and always agree.
"""

import datetime
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from planner.calendar_client import EVENT_TYPES, TIME_ZONE
from planner.decision import Decision, best_action, query_outcomes, validate_evidence
from planner.decision import high_stress_chance as chance_of_high_stress
from planner.decision import pass_chance as chance_of_passing

# Re-exported, so the interfaces can import everything about a plan from here.
from planner.formatting import format_minutes as format_minutes
from planner.network import (
    DIFFICULTY_STATES,
    MAX_TOPICS,
    MIN_TOPICS,
    difficulty_node,
    mastery_high_probability,
    topic_ids,
)

FEW_DAYS_MAX = 3  # "Few" days left means the exam is at most 3 days away
COURSE_NAME_MAX = 60
TOPIC_NAME_MAX = 40
BLOCK_MINUTES = 15  # study time is handed out in whole blocks of this length

# Scenarios only give DaysLeft, not a date. These stand-in distances (in days)
# give their plans an exam date that matches DaysLeft.
SCENARIO_DAYS_UNTIL_EXAM = {"Few": 2, "Many": 14}


@dataclass(frozen=True)
class Topic:
    """One exam topic as the user described it."""

    name: str
    difficulty: str  # "Easy" or "Hard"


@dataclass(frozen=True)
class TopicTime:
    """How long to study one topic today."""

    name: str
    difficulty: str
    minutes: int


@dataclass(frozen=True)
class StudyPlan:
    """Everything the planner worked out for today."""

    course: str
    exam_date: datetime.date
    today: datetime.date
    topics: tuple[Topic, ...]
    evidence: dict
    decision: Decision
    topic_times: tuple[TopicTime, ...]  # most minutes first

    @property
    def action(self):
        return self.decision.action

    @property
    def pass_chance(self):
        """P(ExamSuccess = Pass) if the student follows the recommendation."""
        return chance_of_passing(self._chosen_outcomes())

    @property
    def high_stress_chance(self):
        """P(Stress = High) if the student follows the recommendation."""
        return chance_of_high_stress(self._chosen_outcomes())

    @property
    def total_minutes(self):
        return sum(topic_time.minutes for topic_time in self.topic_times)

    @property
    def days_until_exam(self):
        return (self.exam_date - self.today).days

    def _chosen_outcomes(self):
        """The outcome probabilities of the recommended action.

        best_action already computed them; a Decision built by hand may not
        carry them, so they are computed again in that case.
        """
        if self.decision.outcomes is None:
            return query_outcomes(self.evidence, self.action)
        return self.decision.outcomes[self.action]


# --- Dates -------------------------------------------------------------------


def vancouver_today(now=None):
    """Today's date in Vancouver, whatever time zone the computer is set to.

    `now` is the current moment; the tests pass a fixed one.
    """
    if now is None:
        now = datetime.datetime.now(datetime.UTC)
    return now.astimezone(ZoneInfo(TIME_ZONE)).date()


def days_left_state(exam_date, today):
    """Return "Few" if the exam is at most FEW_DAYS_MAX days away, else "Many"."""
    days = (exam_date - today).days
    if days < 0:
        raise ValueError("The exam date cannot be in the past.")
    return "Few" if days <= FEW_DAYS_MAX else "Many"


# --- Checking what the user typed --------------------------------------------
# The messages are shown to the user as they are, in the terminal and the GUI,
# so they say what to fix in plain words.


def clean_course_name(text):
    """Return the course name without surrounding spaces."""
    name = (text or "").strip()
    if not name:
        raise ValueError("Give the course a name.")
    if len(name) > COURSE_NAME_MAX:
        raise ValueError(
            f"Shorten the course name: use at most {COURSE_NAME_MAX} characters."
        )
    return name


def clean_topic_name(text, position, earlier_names=()):
    """Return the name of topic number `position` without surrounding spaces.

    `earlier_names` are the names of the topics before it. Names must be
    unique ignoring capitals, because two topics called "Bayes" and "bayes"
    would be confusing in the plan and in the calendar. The command line
    checks each name with this as it is typed, so the user can fix just that
    answer; clean_topics uses it too, so the rules live in one place.
    """
    name = (text or "").strip()
    if not name:
        raise ValueError("Give each topic a name.")
    if len(name) > TOPIC_NAME_MAX:
        raise ValueError(
            f"Shorten the name of topic {position}: "
            f"use at most {TOPIC_NAME_MAX} characters."
        )
    if name.casefold() in {earlier.casefold() for earlier in earlier_names}:
        raise ValueError(f'Two topics are both called "{name}".')
    return name


def clean_topics(topics):
    """Return the topics as a tuple, with names stripped of surrounding spaces."""
    topics = tuple(topics)
    if len(topics) < MIN_TOPICS:
        raise ValueError(f"Add at least {MIN_TOPICS} topics.")
    if len(topics) > MAX_TOPICS:
        raise ValueError(f"Use at most {MAX_TOPICS} topics.")

    cleaned = []
    for position, topic in enumerate(topics, start=1):
        earlier_names = [earlier.name for earlier in cleaned]
        name = clean_topic_name(topic.name, position, earlier_names)
        if topic.difficulty not in DIFFICULTY_STATES:
            raise ValueError(f'Choose Easy or Hard for "{name}".')
        cleaned.append(Topic(name, topic.difficulty))
    return tuple(cleaned)


# --- Splitting the study time ------------------------------------------------


def session_minutes(action):
    """Length of the calendar session for `action`, in minutes (Rest is 0)."""
    if action not in EVENT_TYPES:
        raise ValueError(f"Action must be one of {list(EVENT_TYPES)}, got {action!r}.")
    hours = EVENT_TYPES[action].hours
    return 0 if hours is None else hours * 60


def mastery_gain(difficulty, action):
    """How much `action` raises P(Mastery = High) compared with resting."""
    return mastery_high_probability(difficulty, action) - mastery_high_probability(
        difficulty, "Rest"
    )


def allocate_study_time(topics, action):
    """Split today's session across the topics.

    Each topic gets time in proportion to its mastery gain: how much the
    action raises its P(Mastery = High) over resting, read from the network's
    mastery table. Hard topics gain much more, so they get most of the time.
    This split is a simple rule layered on top of those probabilities, not
    inference: the network decides *whether* to study, this rule only
    suggests *how* to spend the time.

    Time is handed out in whole BLOCK_MINUTES blocks. Each topic first gets
    the whole blocks of its exact share; the blocks left over go to the
    largest leftover fractions (ties: the topic listed first), so the total
    is exactly the session length. Rest gives every topic 0 minutes.

    Returns TopicTimes sorted by minutes, most first; ties keep input order.
    """
    topics = tuple(topics)
    if not topics:
        raise ValueError("Add at least one topic.")
    total_blocks = session_minutes(action) // BLOCK_MINUTES

    gains = [mastery_gain(topic.difficulty, action) for topic in topics]
    if total_blocks == 0 or sum(gains) <= 0:
        # Nothing to split (Rest), or no topic would gain: share equally.
        gains = [1.0] * len(topics)
    shares = [total_blocks * gain / sum(gains) for gain in gains]

    blocks = [int(share) for share in shares]
    leftovers = [share - whole for share, whole in zip(shares, blocks, strict=True)]
    # Topics with the same difficulty have the same gain, so their shares come
    # from the very same arithmetic and their leftovers are exactly equal.
    # sorted() is stable, also with reverse=True, so equal leftovers keep
    # their input order.
    by_leftover = sorted(range(len(topics)), key=leftovers.__getitem__, reverse=True)
    for index in by_leftover[: total_blocks - sum(blocks)]:
        blocks[index] += 1

    times = [
        TopicTime(topic.name, topic.difficulty, count * BLOCK_MINUTES)
        for topic, count in zip(topics, blocks, strict=True)
    ]
    return tuple(sorted(times, key=lambda time: time.minutes, reverse=True))


# --- Making the plan ---------------------------------------------------------


def make_plan(course, exam_date, topics, today):
    """Check the input, recommend today's action and split the study time.

    This is the one planning function the command line and the GUI share.
    Raises ValueError with a message meant for the user if the input is wrong.
    """
    course = clean_course_name(course)
    days_left = days_left_state(exam_date, today)
    topics = clean_topics(topics)

    evidence = {
        difficulty_node(topic_id): topic.difficulty
        for topic_id, topic in zip(topic_ids(len(topics)), topics, strict=True)
    }
    evidence["DaysLeft"] = days_left
    return _plan(course, exam_date, today, topics, evidence)


def plan_from_evidence(evidence, course="Demo course", today=None, exam_date=None):
    """A plan for ready-made evidence, such as a predefined scenario.

    The topics are named "Topic A", "Topic B", ... after their network node.
    Without an exam date, one that matches DaysLeft is made up.
    """
    topic_count = validate_evidence(evidence)
    evidence = dict(evidence)  # a copy, so the shared scenario stays unchanged
    course = clean_course_name(course)
    if today is None:
        today = vancouver_today()
    if exam_date is None:
        days = SCENARIO_DAYS_UNTIL_EXAM[evidence["DaysLeft"]]
        exam_date = today + datetime.timedelta(days=days)
    if days_left_state(exam_date, today) != evidence["DaysLeft"]:
        raise ValueError("The exam date does not match DaysLeft in the evidence.")

    topics = tuple(
        Topic(f"Topic {topic_id}", evidence[difficulty_node(topic_id)])
        for topic_id in topic_ids(topic_count)
    )
    return _plan(course, exam_date, today, topics, evidence)


def _plan(course, exam_date, today, topics, evidence):
    """Run the decision and split the time; the input is already checked."""
    decision = best_action(evidence)
    return StudyPlan(
        course=course,
        exam_date=exam_date,
        today=today,
        topics=topics,
        evidence=evidence,
        decision=decision,
        topic_times=allocate_study_time(topics, decision.action),
    )
