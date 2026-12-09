# Design: Bayesian Network for Study Planning

This document describes the Bayesian network in
[`planner/network.py`](../planner/network.py): its variables, its structure,
every conditional probability table (CPT), and the reasoning behind each
number. It also covers how [`planner/decision.py`](../planner/decision.py)
queries the network and turns the answer into a decision, and how
[`planner/study_plan.py`](../planner/study_plan.py) splits the day's study
time between the topics. All tables below are printed directly from the code,
so they match the model exactly.

## 1. Variables

The student describes one exam with **3 or 4 topics** (each with a name and
Easy or Hard). Inside the network the topics are named by letter, A to D, in
the order the student lists them. Each topic adds two variables,
`Difficulty_X` and `Mastery_X`, and four variables are always there, so a
network has **10 discrete variables for 3 topics and 12 for 4**.

The default network has **3 topics, so 10 variables**. It is the network used
for the demo students and for every result in [`results.md`](results.md)
except the one 4-topic example. A fourth topic adds one more copy of the same
`Difficulty → Mastery` pair with the same CPT, so it brings no new hand-chosen
probabilities.

**Why 3 or 4 topics.** The assignment asks for a network over 3 or more
concepts with about 10 variables or fewer. Three topics give exactly 10
variables. Four topics (12 variables) is a small, deliberate step over that
guideline so that a slightly bigger exam can be planned; the network stays
small enough to explain table by table. Fewer than 3 topics would fall below
the assignment's minimum, and more than 4 would move further away from the
size it asks for.

| Variable | States | Parents | Role | Meaning |
|---|---|---|---|---|
| `Difficulty_X` (X = A to D, one per topic) | Easy, Hard | (none) | Evidence | How hard topic X is for this student |
| `DaysLeft` | Few, Many | (none) | Evidence | Days until the exam. **Few** means 3 days or fewer. |
| `Action` | Intense, Light, Rest | (none) | Decision | Today's study action, set by the planner |
| `Mastery_X` (X = A to D, one per topic) | Low, High | `Difficulty_X`, `Action` | Hidden | How well topic X is known after today |
| `Stress` | Low, High | `Action`, `DaysLeft` | **Query** | The student's stress level |
| `ExamSuccess` | Fail, Pass | every `Mastery_X`, `Stress` | **Query** | Whether the student passes the exam |

The three actions are:

| Action | Meaning | Calendar event (course "COSC 329") |
|---|---|---|
| **Intense** | Mandatory 5-hour study block today | "COSC 329: Intense study block", 5 hours |
| **Light** | 1-hour review session today | "COSC 329: Light review session", 1 hour |
| **Rest** | No studying today | All-day "COSC 329: Rest day" |

The event description lists the topics to focus on and the time for each
(see section 6).

## 2. Structure

The structure for the default 3 topics (A, B, C):

```mermaid
flowchart TD
    DA[Difficulty_A] --> MA[Mastery_A]
    DB[Difficulty_B] --> MB[Mastery_B]
    DC[Difficulty_C] --> MC[Mastery_C]
    ACT[Action] --> MA
    ACT --> MB
    ACT --> MC
    ACT --> S[Stress]
    DL[DaysLeft] --> S
    MA --> ES[ExamSuccess]
    MB --> ES
    MC --> ES
    S --> ES
```

With 4 topics there is a fourth pair, `Difficulty_D → Mastery_D`; `Action`
points to every `Mastery_X`, and every `Mastery_X` points to `ExamSuccess`.
The rest of the graph does not change.

Why these edges:

- **Difficulty → Mastery:** a hard topic is less likely to be mastered than
  an easy one, whatever the student does.
- **Action → Mastery:** more study time today means a better chance of
  mastering each topic.
- **Action → Stress:** a long, mandatory study block is tiring. A day off is
  relaxing, but only if there is time to spare.
- **DaysLeft → Stress:** a close deadline raises stress regardless of the
  action.
- **Mastery → ExamSuccess:** the more topics the student knows, the more
  likely they pass.
- **Stress → ExamSuccess:** high stress hurts exam performance, for example
  through anxiety, poor sleep and mistakes under pressure.

Difficulty does **not** point directly to `ExamSuccess`. Its effect on the exam
goes entirely through mastery: a hard topic only hurts you if you have not
mastered it. Stress is likewise not affected by difficulty. This keeps the
network small and each CPT easy to explain.

## 3. CPTs and justifications

### 3.1 Root nodes (priors)

| Variable | Prior | Justification |
|---|---|---|
| every `Difficulty_X` | Easy 0.50, Hard 0.50 | Always observed (the student says how hard each topic is), so the prior never affects a query. Uniform means no built-in assumption. |
| `DaysLeft` | Few 0.50, Many 0.50 | Always observed (computed from the exam date). Uniform for the same reason. |
| `Action` | Intense 1/3, Light 1/3, Rest 1/3 | The decision variable. It is always set as evidence when querying, so a uniform prior simply means the model favours no action in advance. |

### 3.2 `Mastery_X` given `Difficulty_X` and `Action`

The same table is used for every topic.

| Difficulty | Action | P(Low) | P(High) | Justification |
|---|---|:---:|:---:|---|
| Easy | Intense | 0.05 | 0.95 | An easy topic plus a full study block is almost certainly mastered. |
| Easy | Light | 0.08 | 0.92 | One hour is plenty to refresh an easy topic, so it is nearly as good as an intense block. |
| Easy | Rest | 0.12 | 0.88 | Easy topics are mostly known already. Skipping one day loses little. |
| Hard | Intense | 0.10 | 0.90 | Five focused hours are usually enough to master a hard topic. It stays a little below Easy + Intense (0.95) because hard material is never certain. |
| Hard | Light | 0.40 | 0.60 | One hour helps with a hard topic but often is not enough. A little better than a coin flip. |
| Hard | Rest | 0.75 | 0.25 | Without study, a hard topic usually stays poorly understood. |

**Pattern:** for every action, Easy is more likely to be mastered than Hard.
For every difficulty, Intense > Light > Rest. The *gap* between actions is
much larger for hard topics (0.90 vs 0.25) than for easy ones (0.95 vs 0.88).
This is the key effect the planner exploits: studying pays off most where the
material is hard. The same gap decides how the study time is split between
topics (section 6).

### 3.3 `Stress` given `Action` and `DaysLeft`

| Action | DaysLeft | P(Low) | P(High) | Justification |
|---|---|:---:|:---:|---|
| Intense | Few | 0.30 | 0.70 | A 5-hour mandatory block right before the exam is the classic cramming situation, so stress is most likely high. |
| Intense | Many | 0.50 | 0.50 | Still a long, tiring day, but with time to spare it feels less desperate. Even odds. |
| Light | Few | 0.65 | 0.35 | A short review keeps the student on track. Some stress remains because the exam is close. |
| Light | Many | 0.80 | 0.20 | A short, manageable session with plenty of time left: stress is usually low. |
| Rest | Few | 0.60 | 0.40 | Resting lowers effort, but taking a day off with the exam 3 days away or less causes guilt and worry. That is more stress than a light review. |
| Rest | Many | 0.95 | 0.05 | A day off with plenty of time left is the most relaxing option. |

**Pattern:** for every action, Few days left is more stressful than Many.
Intense is always the most stressful action. Rest is only the calmest choice
when the exam is far away.

### 3.4 `ExamSuccess` given every `Mastery_X` and `Stress`

This table has one column for every combination of its parents' states:
**2^(N+1) columns** for N topics, so 16 for 3 topics and 32 for 4. Instead
of typing those numbers by hand, the table is generated from a simple rule
(`pass_probability` in `network.py`):

1. Work out the **share** of topics mastered: k out of N.
2. Read the base pass probability for **low stress** off this anchor table,
   which is set at the shares 0, 1/3, 2/3 and 1:

   | Share of topics mastered | 0 | 1/3 | 2/3 | 1 |
   |---|:---:|:---:|:---:|:---:|
   | P(Pass \| low stress) | 0.10 | 0.35 | 0.70 | 0.95 |

   A share between two anchors lies on the straight line between them
   (linear interpolation, see below).
3. If stress is **high**, subtract **0.15**, but never go below **0.05**.

With 3 topics the shares are exactly 0, 1/3, 2/3 and 1, so the rule is simply
"0, 1, 2 or 3 topics mastered gives 0.10, 0.35, 0.70 or 0.95".

**The interpolation formula.** Call the anchors a0 = 0.10, a1 = 0.35,
a2 = 0.70 and a3 = 0.95. With k of N topics mastered:

- position p = 3 × k / N (0 for nothing mastered, 3 for everything);
- i = the whole part of p, but at most 2 (the anchor just below p);
- P(Pass | low stress) = a_i + (a_(i+1) − a_i) × (p − i).

**Worked example: 4 topics, 3 mastered.** The share is 3/4, so
p = 3 × 3/4 = 2.25 and i = 2: the value lies 25% of the way from a2 = 0.70 to
a3 = 0.95. P(Pass | low stress) = 0.70 + (0.95 − 0.70) × 0.25 = **0.7625**,
and with high stress 0.7625 − 0.15 = **0.6125**. The shares for 4 topics are
0, 1/4, 1/2, 3/4 and 1, so p = 0, 0.75, 1.5, 2.25 and 3:

- 1 of 4: 0.10 + (0.35 − 0.10) × 0.75 = 0.2875
- 2 of 4: 0.35 + (0.70 − 0.35) × 0.5 = 0.525
- 3 of 4: 0.70 + (0.95 − 0.70) × 0.25 = 0.7625

Both numbers of topics side by side:

| Topics mastered | Share | P(Pass \| low stress) | P(Pass \| high stress) |
|---|:---:|:---:|:---:|
| 0 of 3 | 0 | 0.10 | 0.05 |
| 1 of 3 | 1/3 | 0.35 | 0.20 |
| 2 of 3 | 2/3 | 0.70 | 0.55 |
| 3 of 3 | 1 | 0.95 | 0.80 |
| 0 of 4 | 0 | 0.10 | 0.05 |
| 1 of 4 | 1/4 | 0.2875 | 0.1375 |
| 2 of 4 | 1/2 | 0.525 | 0.375 |
| 3 of 4 | 3/4 | 0.7625 | 0.6125 |
| 4 of 4 | 1 | 0.95 | 0.80 |

(With no topic mastered and high stress, 0.10 − 0.15 would be negative, so the
0.05 floor applies.)

Justification:

- **Base values.** The exam covers its topics equally, so only the count of
  mastered topics matters, not which ones. Knowing nothing still leaves a small
  chance of passing (0.10) from partial marks and lucky guesses. Knowing
  everything is not a 100% guarantee (0.95) because careless mistakes happen.
  With 3 topics, each extra mastered topic adds roughly 0.25 to 0.35, and the
  biggest jump is from 1 to 2 topics, which is where a typical pass mark
  (around 50%) is crossed.
- **Why the share, with straight lines in between.** The anchor values were
  tuned for 3 topics (section 7), and this rule keeps them:
  - **The 3-topic model is unchanged.** With 3 topics every share falls exactly
    on an anchor, so the table below, the demo students and every 3-topic
    number in [`results.md`](results.md) stay exactly as they were.
  - **The same share means the same thing for 3 or 4 topics.** Every topic
    mastered gives 0.95 and none gives 0.10 either way, and the 4-topic
    values fall between the 3-topic ones (for example 1 of 4 at 0.2875 lies
    between 0 of 3 and 1 of 3). A student is not punished or rewarded for
    splitting a course into 3 or 4 topics.
  - **Monotone.** The anchors rise, and a straight line between rising points
    also rises, so mastering one more topic always raises P(Pass).
  - **Valid probabilities.** Every value lies between the lowest and highest
    anchor (0.10 and 0.95) before the stress penalty, and the floor keeps it at
    0.05 or more after it.
  - **No new hand-typed numbers.** The 4-topic table has 32 columns; deriving
    them from four anchors keeps every one of them explainable.
- **Stress penalty (0.15).** High stress hurts performance, but less than
  missing a whole topic does (with 3 topics). So the penalty is about half the
  gain from one extra mastered topic.
- **Floor (0.05).** Keeps every probability valid and non-zero. Without it,
  "nothing mastered and high stress" would give 0.10 − 0.15 = −0.05.

The full resulting table for 3 topics:

| # | Mastery_A | Mastery_B | Mastery_C | Stress | Mastered | P(Fail) | P(Pass) |
|---|---|---|---|---|:---:|:---:|:---:|
| 1 | Low | Low | Low | Low | 0 | 0.90 | 0.10 |
| 2 | Low | Low | Low | High | 0 | 0.95 | 0.05 |
| 3 | Low | Low | High | Low | 1 | 0.65 | 0.35 |
| 4 | Low | Low | High | High | 1 | 0.80 | 0.20 |
| 5 | Low | High | Low | Low | 1 | 0.65 | 0.35 |
| 6 | Low | High | Low | High | 1 | 0.80 | 0.20 |
| 7 | Low | High | High | Low | 2 | 0.30 | 0.70 |
| 8 | Low | High | High | High | 2 | 0.45 | 0.55 |
| 9 | High | Low | Low | Low | 1 | 0.65 | 0.35 |
| 10 | High | Low | Low | High | 1 | 0.80 | 0.20 |
| 11 | High | Low | High | Low | 2 | 0.30 | 0.70 |
| 12 | High | Low | High | High | 2 | 0.45 | 0.55 |
| 13 | High | High | Low | Low | 2 | 0.30 | 0.70 |
| 14 | High | High | Low | High | 2 | 0.45 | 0.55 |
| 15 | High | High | High | Low | 3 | 0.05 | 0.95 |
| 16 | High | High | High | High | 3 | 0.20 | 0.80 |

## 4. Inference task

**Query variables:** `ExamSuccess` and `Stress`.

**Evidence:** one `Difficulty_X` for each topic, `DaysLeft`, and the action
being evaluated.

For **each** action `a` (Intense, Light, Rest), the planner computes the joint
distribution

> **P(ExamSuccess, Stress | Difficulty_A, ..., Difficulty_X, DaysLeft, Action = a)**

(with 3 topics: `Difficulty_A`, `Difficulty_B`, `Difficulty_C`) using pgmpy's
built-in **Variable Elimination** algorithm. This is exact inference: it sums
out the hidden `Mastery` nodes without any sampling or approximation. One
inference engine is built for each number of topics and reused.

Why these two variables, and why *jointly*:

- The assignment asks for a decision that balances **exam success** against
  **stress**, so those are the two outcomes the utility function scores.
- `Stress` is a parent of `ExamSuccess`, so the two are **not independent**.
  Querying them separately and multiplying would give wrong probabilities. The
  joint query returns the correct probability of each of the four
  combinations, which is exactly what the utility table needs.

In code, this is `query_outcomes(evidence, action)` in
[`planner/decision.py`](../planner/decision.py). It returns a dictionary such
as `{("Pass", "Low"): 0.26, ...}`.

**Worked example: struggling student** (3 topics, all Hard, Few days left):

| Action | Pass, Low stress | Pass, High stress | Fail, Low stress | Fail, High stress | P(Pass) |
|---|:---:|:---:|:---:|:---:|:---:|
| Intense | 0.262 | 0.506 | 0.038 | 0.194 | **0.767** |
| Light | 0.400 | 0.165 | 0.250 | 0.185 | 0.565 |
| Rest | 0.182 | 0.078 | 0.418 | 0.322 | 0.260 |

Each row sums to 1. Intense gives by far the best chance of passing, but mostly
with high stress. Weighing that trade-off is the job of the utility function in
section 5.

The results were cross-checked against an independent brute-force calculation
that multiplies all CPTs together and sums over the hidden variables. The two
agree to within 1e-15. The tests in `tests/test_decision.py` also compare one
case against a hand calculation.

## 5. Utility and decision

**Utility function** U(ExamSuccess, Stress):

| | Stress = Low | Stress = High |
|---|:---:|:---:|
| **Pass** | 100 | 70 |
| **Fail** | 20 | 0 |

Passing is what matters most (a pass with high stress still scores 70, far
above any fail). Low stress is a bonus worth 20 to 30 points, so the planner
will accept a slightly lower chance of passing in exchange for a much calmer
student.

**Expected utility** of an action is the utility of each outcome weighted by
its probability from section 4:

> **EU(a) = Σ P(success, stress | evidence, Action = a) × U(success, stress)**

**Decision rule:** compute EU for Intense, Light and Rest, and choose the
highest. In code, `best_action(evidence)` returns the chosen action together
with all three EU values (and the outcome probabilities behind them, which the
planner uses to show the chance of passing and of high stress). On an exact
tie, the action listed first (Intense) wins, so the result is always
deterministic.

**Input checks:** the planner rejects evidence that is incomplete, contains
extra variables, or uses an unknown state. The number of topics is read from
the evidence: it must set `Difficulty_A`, `Difficulty_B`, ... for the first N
letters in order (3 or 4 topics), plus `DaysLeft`. Without this check, pgmpy would
quietly average over a missing variable such as `DaysLeft` and return a
plausible-looking but wrong recommendation.

**Hand-checked example** (advanced student, Rest): each Easy topic is
mastered with probability 0.88 and stress is High with probability 0.05. This
gives P(Pass, Low) = 0.8132, P(Pass, High) = 0.0353 and P(Fail, Low) = 0.1368,
so EU = 100 × 0.8132 + 70 × 0.0353 + 20 × 0.1368 = **86.53**. The full
derivation is in `tests/test_decision.py`, and the test checks the code gets
the same number.

### Demo scenarios

| Scenario | Evidence (A, B, C, DaysLeft) | EU Intense | EU Light | EU Rest | Chosen | Margin |
|---|---|:---:|:---:|:---:|:---:|:---:|
| Struggling | Hard, Hard, Hard, Few | **62.33** | 56.51 | 32.02 | Intense | 5.81 |
| Average | Easy, Hard, Easy, Many | 72.16 | **76.57** | 72.95 | Light | 3.62 |
| Advanced | Easy, Easy, Easy, Many | 73.13 | 83.18 | **86.53** | Rest | 3.35 |

Why each action wins:

- **Struggling → Intense.** Intense raises P(Pass) to 0.77, compared with 0.57
  for Light and 0.26 for Rest. It also has the highest chance of high stress
  (0.70), but with three hard topics and few days left, the gain in passing
  is worth far more than the stress penalty. Resting is the worst choice: it
  barely improves mastery and, this close to the exam, is not even calming
  (0.40 high stress).
- **Average → Light.** Intense still gives the best P(Pass) (0.82 vs 0.77),
  but only one topic is hard, so the extra pass chance is small. It comes
  with a 0.50 chance of high stress instead of 0.20, which costs more than it
  gains. Rest is the calmest (0.05) but leaves the hard topic under-learned
  (P(Pass) 0.68). A one-hour review is the best balance.
- **Advanced → Rest.** All topics are already easy, so P(Pass) is almost the
  same for every action (0.84 to 0.86). The decision therefore comes down to
  stress, and a rest day with plenty of time left is by far the calmest
  (0.05 vs 0.20 for Light and 0.50 for Intense).

None of these answers is stored anywhere in the code. `planner/scenarios.py`
holds only the evidence, and `tests/test_scenarios.py` checks that the model
produces these actions and that each winner leads by at least 1 utility point,
so a small change to one probability cannot quietly flip a demo result.

## 6. Splitting the study time between topics

Once the network has chosen the action, the planner also says how to spend
the session: minutes per topic for today. This is `allocate_study_time` in
[`planner/study_plan.py`](../planner/study_plan.py).

**The rule.** The session length comes from the calendar event: 300 minutes
for Intense, 60 for Light, 0 for Rest. Each topic gets a part of it in
proportion to its **mastery gain**: how much the chosen action raises its
P(Mastery = High) compared with resting, read from the table in section 3.2.

| Difficulty | Gain with Intense | Gain with Light |
|---|:---:|:---:|
| Easy | 0.95 − 0.88 = 0.07 | 0.92 − 0.88 = 0.04 |
| Hard | 0.90 − 0.25 = 0.65 | 0.60 − 0.25 = 0.35 |

So a hard topic gets about 9 times as much time as an easy one: studying it
helps far more.

**Whole 15-minute blocks.** Times like "1 h 47 min" are not useful in a
calendar, so the session is handed out in blocks of 15 minutes (20 blocks for
Intense, 4 for Light). Each topic first gets the whole blocks of its exact
share. The blocks left over go to the topics with the largest leftover
fractions (the *largest remainder* method; on a tie, the topic listed first
wins). This way the minutes always add up to exactly the session length. A
Rest day gives every topic 0 minutes.

**Example: Intense with 2 hard topics and 1 easy topic.** The gains are 0.65,
0.65 and 0.07, which add up to 1.37. The 20 blocks are shared as
20 × 0.65 / 1.37 = 9.49, 9.49 and 20 × 0.07 / 1.37 = 1.02 blocks. The whole
blocks are 9, 9 and 1, which is 19, so one block is left. The leftover
fractions are 0.49, 0.49 and 0.02; the two hard topics tie, so the one listed
first gets the extra block.

| Topic | Difficulty | Exact share (blocks) | Whole blocks | + leftover | Time |
|---|---|:---:|:---:|:---:|:---:|
| First hard topic | Hard | 9.49 | 9 | +1 | 2 h 30 min |
| Second hard topic | Hard | 9.49 | 9 | | 2 h 15 min |
| Easy topic | Easy | 1.02 | 1 | | 15 min |

With Light and few blocks, easy topics can get no time at all: for 1 hard and
2 easy topics, the 4 blocks become 45, 15 and 0 minutes. With 4 topics, 2 hard
and 2 easy, each hard topic's share is 4 × 0.35 / 0.78 = 1.79 blocks and each
easy topic's 0.21, so the hard topics get 30 minutes each and the easy ones
none. The planner then lists those topics under "No time today".

**An honest note.** This split is a **heuristic layered on top of the
network**, not Bayesian inference. The network and the utility function decide
*whether* to study today (section 5); this rule only suggests *how* to spend
the time, using the network's own mastery table so that the two stay
consistent. It is not optimised: it does not, for example, model that the
fifth hour on one topic helps less than the first.

## 7. How the numbers were tuned

The assignment requires the planner to choose **different actions for
different students**, and the choice must come from the model rather than
being hard-coded. Before the CPTs were written into the code, candidate values
were checked by computing the expected utility of each action for the demo
students (see the utility function in section 5). The tuning was done with
the default 3 topics; the share rule in section 3.4 carries the result over to
4 topics without changing it.

| Change from the first draft | Reason |
|---|---|
| Hard + Light mastery raised from 0.45 to **0.60** | With 0.45 a one-hour review was nearly worthless for a hard topic, so an average student was always pushed to Intense. An hour of focused review realistically gives a better-than-even chance. |
| Hard + Intense raised from 0.80 to **0.90**, and Hard + Rest from 0.20 to **0.25** | Shifts the Hard row up while keeping the order Intense > Light > Rest and the large gap between them. A student who rests still remembers a little of a hard topic. The final step from 0.85 to 0.90 came from an independent review. At 0.85 the struggling student's Intense won by only 2.85 points, and changing one probability by 0.05 could flip it. At 0.90 the margin is 5.81, and the other two demo students are unaffected. |
| Rest + Few stress raised from 0.35 to **0.40** | Taking a day off right before the exam should worry the student a bit more than a short review does. With 0.35, Rest and Light were equally calm. |
| Easy + Light raised from 0.90 to **0.92**, and Easy + Rest from 0.85 to **0.88** | Easy topics are largely known already, so skipping a day should cost very little. With the lower values even an advanced student was told to study. |
| Light stress lowered (Few 0.40 → **0.35**, Many 0.20 unchanged) and Intense + Many raised from 0.45 to **0.50** | Makes the difference between a 1-hour and a 5-hour day more pronounced, which matches how tiring a mandatory 5-hour block is. |
| P(Pass) with 0 or 1 mastered lowered (0.15 → **0.10**, 0.40 → **0.35**), stress penalty raised from 0.10 to **0.15**, plus the **0.05 floor** | Makes mastery and stress matter more to the exam result, and keeps every probability valid. |

With the final values, all three demo students get a different action, each
with a clear margin. All values still follow the direction-of-effect patterns
described in section 3. The resulting expected utilities are in section 5,
and more scenarios, including a 4-topic student, are in
[`results.md`](results.md).
