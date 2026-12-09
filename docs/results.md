# Results: how the planner adapts to different students

This document shows what the planner recommends for different students and
why. Each scenario is a set of evidence (how hard each concept is, and whether
the exam is close). For every scenario the planner computes the expected
utility (EU) of each action and picks the highest; nothing is hard-coded.

All numbers come from the model in [`planner/network.py`](../planner/network.py)
and the utility table in [`docs/design.md`](design.md#5-utility-and-decision).
The test file [`tests/test_results_doc.py`](../tests/test_results_doc.py)
rebuilds every table below from the model, and checks each "Chosen" sentence,
so it fails if the document no longer matches the model.

To reproduce a scenario, run it by name (any name below works in place of
`struggling`) and answer `n` to leave the calendar unchanged:

```powershell
python -m planner.main --scenario struggling
```

## Contents

- [Summary](#summary)
- [The demo students](#the-demo-students)
- [Extra scenarios: changing one thing](#extra-scenarios-changing-one-thing)
- [Every possible situation](#every-possible-situation)
- [More topics: a 4-topic student](#more-topics-a-4-topic-student)
- [Limitations](#limitations)
- [Calendar output](#calendar-output)

## Summary

Expected utility out of 100. The best action's value is in bold. "Margin" is
how far the best action is ahead of the second best (using the rounded values
shown).

| Scenario | Difficulty A, B, C, days left | EU Intense | EU Light | EU Rest | Chosen | Margin |
|---|---|:---:|:---:|:---:|:---:|:---:|
| `struggling` | Hard, Hard, Hard, Few | **62.33** | 56.51 | 32.02 | Intense | 5.82 |
| `average` | Easy, Hard, Easy, Many | 72.16 | **76.57** | 72.95 | Light | 3.62 |
| `advanced` | Easy, Easy, Easy, Many | 73.13 | 83.18 | **86.53** | Rest | 3.35 |
| `advanced-exam-soon` | Easy, Easy, Easy, Few | 65.21 | **77.27** | 72.86 | Light | 4.41 |
| `average-exam-soon` | Easy, Hard, Easy, Few | 64.26 | **70.80** | 59.91 | Light | 6.54 |
| `struggling-more-time` | Hard, Hard, Hard, Many | **70.17** | 61.94 | 42.72 | Intense | 8.23 |
| `two-hard-concepts` | Easy, Hard, Hard, Many | **71.17** | 69.31 | 57.00 | Intense | 1.86 |

The three demo students get three different actions, as the assignment
requires: **struggling → Intense, average → Light, advanced → Rest**.

## The demo students

Each table shows, for every action, the probability of passing, the
probability of high stress, and the resulting expected utility.

### `struggling`

**Evidence:** all three concepts Hard, few days left (3 or fewer).

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.767 | 0.70 | **62.33** |
| Light | 0.565 | 0.35 | 56.51 |
| Rest | 0.260 | 0.40 | 32.02 |

**Chosen: Intense.** With every concept hard, only focused study gives a good
chance of mastering them, so Intense raises P(Pass) from 0.26 (Rest) to 0.77.
It is also the most stressful option, but the gain in passing is worth far more
than the stress penalty. Resting is the worst choice: it leaves the hard
concepts mostly unmastered (each has only a 0.25 chance) and, this close to the
exam, is not even calming.

### `average`

**Evidence:** concepts A and C Easy, concept B Hard, many days left.

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.824 | 0.50 | 72.16 |
| Light | 0.774 | 0.20 | **76.57** |
| Rest | 0.678 | 0.05 | 72.95 |

**Chosen: Light.** Intense still gives the best chance of passing, but with
only one hard concept the extra 0.05 is small, and it comes with a 0.50 chance
of high stress instead of 0.20. Rest is the calmest but leaves the hard
concept under-learned. A one-hour review is the best balance.

### `advanced`

**Evidence:** all three concepts Easy, many days left.

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.837 | 0.50 | 73.13 |
| Light | 0.858 | 0.20 | 83.18 |
| Rest | 0.849 | 0.05 | **86.53** |

**Chosen: Rest.** The easy concepts are already well known, so P(Pass) is
almost the same for every action. Intense even has the *lowest* P(Pass): the
little it adds to mastery is outweighed by the extra stress, which lowers the
chance of passing. The decision therefore comes down to stress, and a rest day
with plenty of time left is by far the calmest.

## Extra scenarios: changing one thing

Each extra scenario starts from a demo student and changes exactly one piece of
evidence, to show which inputs the decision reacts to.

### `advanced-exam-soon`

**Change:** the advanced student, but with **few** days left instead of many.

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.807 | 0.70 | 65.21 |
| Light | 0.836 | 0.35 | **77.27** |
| Rest | 0.796 | 0.40 | 72.86 |

**Chosen: Light (was Rest).** Taking the day off when the exam is 3 or fewer
days away is not relaxing in this model: P(High stress) for Rest jumps from 0.05 to 0.40,
higher than for a short review (0.35). With the main benefit of resting gone,
a light review wins, by 4.41 points.

### `average-exam-soon`

**Change:** the average student, but with **few** days left.

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.794 | 0.70 | 64.26 |
| Light | 0.751 | 0.35 | **70.80** |
| Rest | 0.626 | 0.40 | 59.91 |

**Chosen: Light (unchanged), with a larger margin** (6.54 instead of 3.62).
A close exam raises stress for every action, but unevenly: Intense goes from
0.50 to 0.70 and Rest from 0.05 to 0.40, while Light only goes from 0.20 to
0.35. Light is affected least, so its lead grows.

### `struggling-more-time`

**Change:** the struggling student, but with **many** days left.

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.797 | 0.50 | **70.17** |
| Light | 0.586 | 0.20 | 61.94 |
| Rest | 0.298 | 0.05 | 42.72 |

**Chosen: Intense (unchanged), with a larger margin** (8.23 instead of 5.82).
Mastery does not depend on days left, so each action's effect on learning is
the same as for `struggling`. What changes is stress: every action is calmer
with more time, but Intense gains the most (0.70 → 0.50, against 0.35 → 0.20
for Light), so its lead grows. Note that the model
decides one day at a time; it does not plan to spread study over the extra
days (see [Limitations](#limitations)).

### `two-hard-concepts`

**Change:** the average student, but concept C is also **Hard**.

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.811 | 0.50 | **71.17** |
| Light | 0.680 | 0.20 | 69.31 |
| Rest | 0.477 | 0.05 | 57.00 |

**Chosen: Intense (was Light).** One more hard concept makes a one-hour review
too little: P(Pass) with Light drops from 0.77 to 0.68, while Intense stays
above 0.8. With many days left, this is where the planner switches from Light
to Intense (with few days left, two hard concepts still give Light; see the
next section). The margin (1.86) is smaller than for the demo students,
because this student sits between `average` (one hard concept) and
`struggling-more-time` (three).

## Every possible situation

There are 16 possible combinations of evidence (2 difficulty levels for each of
3 concepts, times 2 for days left). Only the **number** of hard concepts
matters, not which ones: all three concepts share the same CPT, and the exam
result depends on how many are mastered. (A test checks this.) That leaves 8
distinct situations:

| Hard concepts | Many days left | Few days left |
|---|:---:|:---:|
| 0 | Rest (+3.35) | Light (+4.41) |
| 1 | Light (+3.62) | Light (+6.54) |
| 2 | Intense (+1.86) | Light (+0.38) |
| 3 | Intense (+8.23) | Intense (+5.82) |

Each cell is the best action and its margin over the second best.

What this shows:

- **More hard concepts means more study.** With many days left the decision
  goes Rest → Light → Intense as concepts get harder.
- **A close exam discourages both extremes.** With few days left, resting is
  stressful and an intense day is very stressful (P(High stress) 0.70). Light
  wins unless every concept is hard.
- **Two hard concepts with few days left is a near tie.** Light leads Intense
  by only 0.38 points (63.68 vs 63.30). Changing P(Mastery = High | Hard,
  Intense) from 0.90 to 0.91 is already enough to flip it to Intense. In this
  situation the model has no real preference, so it is deliberately not used
  as a demo scenario.

## More topics: a 4-topic student

Everything above uses the default 3 topics (called concepts A, B and C). The
planner also accepts a fourth topic; P(Pass) then depends on the *share* of
topics mastered (see [`design.md`](design.md#34-examsuccess-given-every-mastery_x-and-stress)).
This example is a student with **4 topics, 2 of them hard**, and the exam
**2 days away** (few days left):

| Topic (network letter) | Difficulty |
|---|---|
| Probability (A) | Easy |
| Bayes' theorem (B) | Hard |
| Bayesian networks (C) | Hard |
| Utility (D) | Easy |

| Action | P(Pass) | P(High stress) | Expected utility |
|---|:---:|:---:|:---:|
| Intense | 0.787 | 0.70 | 63.78 |
| Light | 0.704 | 0.35 | **67.22** |
| Rest | 0.525 | 0.40 | 52.26 |

**Chosen: Light**, by 3.44 points. Compare the 3-topic students with few days
left: with 1 of 3 topics hard Light wins clearly (Light by 6.54), and with
2 of 3 hard it is a near tie (Light by only 0.38). Here half the topics are
hard, a share between those two, and the margin lies between them too. Light
still wins because the exam is close: Intense would raise P(Pass) from 0.70 to
0.79, but at a 0.70 chance of high stress. With a third hard topic (Utility
also Hard, so 3 of 4), the planner switches to Intense (by 1.21 points).

How the one-hour Light session is split (largest first, as the planner prints
it):

| Topic | Difficulty | Time today |
|---|---|:---:|
| Bayes' theorem | Hard | 30 min |
| Bayesian networks | Hard | 30 min |
| Probability | Easy | 0 min |
| Utility | Easy | 0 min |

One hour is four 15-minute blocks. A light review raises P(Mastery = High) by
0.35 for a hard topic and by only 0.04 for an easy one, so each hard topic's
exact share is 4 × 0.35 / 0.78 = 1.79 blocks and each easy topic's is 0.21.
That gives one whole block to each hard topic; the two blocks left over go to
the largest leftovers (0.79 each), which are the two hard topics again. The
easy topics get no time today. This split is a simple rule on top of the
network, not inference (see
[`design.md`](design.md#6-splitting-the-study-time-between-topics)).

To reproduce it, run `python -m planner.main` (or use the web page) with any
course name, an exam date 2 days from today, 4 topics, and the topics above
in this order.

## Limitations

- **The CPTs are hand-crafted**, not learned from student data. They follow
  sensible directions of effect (see [`design.md`](design.md)), but the exact
  numbers are judgement calls, and the results above depend on them.
- **The utility weights are subjective.** For example, valuing a calm pass at
  100 and a stressed pass at 70 decides how much stress the planner will
  accept. Different weights would move the boundaries in the table above.
- **One day at a time.** The planner picks today's action only. It does not
  plan a sequence of days, so it cannot reason "study lightly today because
  there is time for more later".
- **Stress counts twice.** High stress lowers the chance of passing (by 0.15)
  *and* scores lower in the utility table (70 instead of 100 for a pass). This
  is intended (stress hurts performance and is unpleasant in itself), but it
  makes the planner quite stress-averse, as the `advanced` result shows.
- **Concepts are independent and equally important.** Mastering one concept
  does not help with another, and every concept counts the same towards
  passing.
- **Coarse inputs.** Each concept is only Easy or Hard, and days left is only
  Few or Many; a real student's situation is more varied.
- **The time split is a rule, not learned.** Minutes per topic follow each
  topic's mastery gain in 15-minute blocks. It is a simple heuristic on top of
  the network, not inference, and it does not model that a long session on one
  topic gives less and less back.
- **Four topics reuse the 3-topic tuning.** P(Pass) with 4 topics comes from
  straight lines between the four 3-topic anchors, not from separately
  justified values.
- **Only 3 or 4 topics.** The assignment asks for about 10 variables; 3 topics
  give 10 and 4 give 12, so larger exams have to be grouped into at most 4
  topics.
- **Fixed session times.** Timed sessions always start at 10:00 today, even if
  that time has passed.

## Calendar output

When the user answers `y`, the chosen action becomes one event in the
"Study Planner" Google Calendar (time zone `America/Vancouver`):

| Action | Event |
|---|---|
| Intense | "Intense study block", 10:00 to 15:00 |
| Light | "Light review session", 10:00 to 11:00 |
| Rest | All-day "Rest day" |

The title starts with the course name, for example "COSC 329: Light review
session", and the description lists the topics to focus on with their time
(topics with no time today are left out).

This was checked for real during development: a Light event (from
`python -m planner.main`) and an all-day Rest event were created, confirmed in
Google Calendar, and then deleted.
