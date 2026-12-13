# Bayesian Study Planner

[![CI](https://github.com/sonoftirit/bayesian-study-planner/actions/workflows/ci.yml/badge.svg)](https://github.com/sonoftirit/bayesian-study-planner/actions/workflows/ci.yml)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue)

A study planner that decides **what kind of study day a student should have**
before an exam, says **how long to spend on each topic**, and adds the plan to
their Google Calendar. You describe your course, the exam date and the exam
topics (each Easy or Hard for you), in a web page or on the command line.
Instead of a fixed rule like "study 2 hours a day", the planner reasons under
uncertainty: a hand-built **Bayesian network** (pgmpy) estimates how likely the
student is to pass and how stressed they are likely to be for each possible
action, and a **utility function** picks the action with the highest expected
utility. The result (an intense study block, a light review session or a rest
day) becomes an event in a dedicated "Study Planner" calendar through the
Google Calendar API, named after the course and listing the topics to study.

> Term project for **COSC 329: Learning Analytics** (Option 3: Bayesian
> Calendar, one-person version).

---

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Example output](#example-output)
- [Results](#results)
- [Getting started](#getting-started)
- [Running the planner](#running-the-planner)
- [Tests and quality](#tests-and-quality)
- [Project structure](#project-structure)
- [Project status](#project-status)
- [Limitations](#limitations)
- [Known issues](#known-issues)
- [Tech stack](#tech-stack)

---

## Features

- **Your own course and topics.** Give the course a name and list 3 or 4 exam
  topics in your own words, each marked Easy or Hard for you.
- **Bayesian network with 10 or 12 variables** (10 for 3 topics, 12 for 4).
  Every probability is chosen by hand and justified in the
  [design document](docs/design.md).
- **Exact inference** with pgmpy's Variable Elimination, asking for
  P(ExamSuccess, Stress) under each possible action.
- **Decision making by expected utility.** It weighs passing against stress and
  shows the score of every action, not just the winner.
- **Adapts to the student.** Three demo students get three different
  recommendations, and none of them is hard-coded.
- **Study time per topic.** The day's session is split between the topics in
  15-minute blocks, with the most time for the topics where studying helps
  most.
- **Web interface and command line.** A simple web page (Streamlit) and a
  command-line program, both using the same planning code, so they always give
  the same answer.
- **Google Calendar integration** with OAuth 2.0. Events go into a separate
  "Study Planner" calendar in the `America/Vancouver` time zone, and the app can
  only change calendars it created itself. The event title names the course
  (for example "COSC 329: Light review session") and its description lists the
  topics with their times.
- **Friendly to use.** The command line asks a few questions and explains
  mistyped answers before asking again, and the web page says what to fix when
  an answer is missing or wrong. Problems such as a missing credentials file
  or a failed login are reported in plain words instead of a traceback. There
  is also a `--scenario` mode for demos.
- **Well tested.** It has 450+ automated tests with 99% coverage, and the
  calendar is mocked, so the tests need no Google account. A test keeps the
  [results document](docs/results.md) in sync with the model. GitHub Actions
  runs lint, format and test checks on every push.

## How it works

```
 your situation  ──►  Bayesian network  ──►  P(pass, stress)  ──►  expected utility  ──►  best action  ──►  time per topic  ──►  Google Calendar
 (topics,              (pgmpy)               for each action        for each action
  difficulty,
  days left)
```

### 1. Inputs

- **The course name.** It is used in the plan and the calendar event.
- **The exam date.** This becomes `DaysLeft`: *Few* (3 days or fewer) or
  *Many*.
- **3 or 4 exam topics**, each with a name and how hard it is for you:
  *Easy* or *Hard*. Inside the network the topics are called A, B, C (and D)
  in the order you list them.

### 2. The Bayesian network

The network for 3 topics (A, B, C), which has 10 variables. A fourth topic
adds one more `Difficulty → Mastery` pair, so 12 variables in total. The
planner stops at 4 topics because the assignment asks for 3 or more concepts
and a network of about 10 variables, and 12 is only a small step over that.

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

| Variable | States | Depends on | Meaning |
|---|---|---|---|
| `Difficulty_A` ... `Difficulty_D` (one per topic) | Easy, Hard | (none) | How hard each topic is for this student (observed) |
| `DaysLeft` | Few, Many | (none) | Time until the exam (observed) |
| `Action` | Intense, Light, Rest | (none) | Today's decision (set by the planner) |
| `Mastery_A` ... `Mastery_D` (one per topic) | Low, High | Difficulty, Action | How well each topic is known after today |
| `Stress` | Low, High | Action, DaysLeft | Student stress level |
| `ExamSuccess` | Fail, Pass | Every Mastery node, Stress | Whether the student passes |

**The pass rule.** The chance of passing depends on the *share* of topics
mastered, not on which ones. Four anchor values are set by hand: 0.10 with no
topics mastered, 0.35 with a third, 0.70 with two thirds and 0.95 with all of
them. Any other share lies on the straight line between the two nearest
anchors (for example 3 of 4 topics gives 0.7625). High stress then takes off
0.15, but never below 0.05. With 3 topics this is exactly the original table,
and mastering one more topic always raises the chance of passing.

Studying harder raises mastery but also stress, and high stress lowers the
chance of passing. That trade-off is what the planner has to balance. The
[design document](docs/design.md) has every probability table with a
justification for each value.

### 3. Inference

For each possible action `a`, the planner asks the network:

> **P(ExamSuccess, Stress | Difficulty of every topic, DaysLeft, Action = a)**

pgmpy's **Variable Elimination** computes this exactly. The evidence must set
every observed variable to a valid state, or the planner stops with a clear
error. Without this check, pgmpy would quietly average over a missing variable
and return a plausible but wrong answer.

### 4. Utility and decision

Each outcome gets a utility score. Passing matters most, and low stress is a
bonus:

| | Stress = Low | Stress = High |
|---|:---:|:---:|
| **Pass** | 100 | 70 |
| **Fail** | 20 | 0 |

The **expected utility** of an action is the average utility, weighted by how
likely each outcome is:

```
EU(a) = Σ  P(success, stress | evidence, a) × U(success, stress)
```

The planner recommends the action with the highest expected utility.

### 5. Study time per topic

The recommended session (5 hours for Intense, 1 hour for Light, none for Rest)
is split between the topics. Each topic gets time in proportion to how much
the action raises its chance of being mastered, compared with resting. That
gain is much larger for hard topics (0.65 with Intense) than for easy ones
(0.07), so hard topics get most of the time. Time is handed out in whole
15-minute blocks, and the blocks left over after rounding go to the topics
closest to the next block, so the times always add up to the full session.
This split is a simple rule built on the network's numbers, not inference.

### 6. Calendar

| Action | Calendar event (for the course "COSC 329") |
|---|---|
| **Intense** | "COSC 329: Intense study block", 10:00 to 15:00 (5 hours) |
| **Light** | "COSC 329: Light review session", 10:00 to 11:00 (1 hour) |
| **Rest** | All-day "COSC 329: Rest day" |

The event description lists the topics to focus on and the time for each, for
example "- Bayes: 45 min". The event is added for today, in a calendar called
"Study Planner". The planner finds that calendar, or creates it the first
time, so your main calendar stays clean. It asks Google for only two
permissions:

| Permission | Why |
|---|---|
| Make secondary calendars, and manage events on them | Create the "Study Planner" calendar and add events to it. The app cannot see or change events in any calendar it did not create, including your main one. |
| See the list of your calendars | Find the "Study Planner" calendar again on later runs. This shows calendar names only, not their events. |

## Example output

```
> python -m planner.main
Course name: COSC 329
Exam date (YYYY-MM-DD): 2026-12-10
How many topics are on the exam? (3-4): 3
Name of topic 1: Probability
How hard is "Probability" for you? (easy/hard): easy
Name of topic 2: Bayes
How hard is "Bayes" for you? (easy/hard): hard
Name of topic 3: Testing
How hard is "Testing" for you? (easy/hard): easy

COSC 329: exam on Thu 10 Dec 2026 (2 days away)

Topics
  Probability  Easy
  Bayes        Hard
  Testing      Easy

Expected utility (out of 100)
  Intense   64.26
  Light     70.80  <- best
  Rest      59.91

Recommendation: Light ("Light review session", 1 hour from 10:00 today)
  If you follow it: 75% chance of passing, 35% chance of high stress

Today's study plan (1 h in total)
  Bayes        45 min
  Probability  15 min
  No time today: Testing

Add this to Google Calendar? (y/n): y
Added to your Study Planner calendar: https://www.google.com/calendar/event?eid=...
```

The hard topic gets most of the hour. The easy topics get the one 15-minute
block left over; it goes to the one listed first, so "Testing" gets no time
today.

## Results

The planner was run on three predefined students (in
[`planner/scenarios.py`](planner/scenarios.py)). The scenarios contain only the
evidence. The recommendations come out of the network and the utility
function. Expected utility of each action, out of 100:

| Scenario | Evidence (A, B, C, days left) | Intense | Light | Rest | Chosen |
|---|---|:---:|:---:|:---:|:---:|
| Struggling student | Hard, Hard, Hard, Few | **62.3** | 56.5 | 32.0 | Intense |
| Average student | Easy, Hard, Easy, Many | 72.2 | **76.6** | 73.0 | Light |
| Advanced student | Easy, Easy, Easy, Many | 73.1 | 83.2 | **86.5** | Rest |

- **Struggling:** with every concept hard, only intense study gives a good
  chance of passing (0.77 against 0.26 for resting), and that is worth the
  stress.
- **Average:** intense study adds little for one hard concept but makes high
  stress much more likely. A one-hour review is the best balance.
- **Advanced:** the chance of passing is about the same for every action, so
  the choice comes down to stress, and a rest day is the calmest.

The [results document](docs/results.md) explains each result in detail. It
adds four scenarios that each change one thing about a demo student, such as
the same student with the exam closer, a table of the decision for every
possible situation, and an example student with 4 topics, including how the
study time is split.

## Getting started

### Prerequisites

- [Python 3.14](https://www.python.org/downloads/)
- [Git](https://git-scm.com/downloads)
- A Google account (only needed for the calendar; the planner and the tests
  work without one)

### 1. Clone and install

On Windows, in PowerShell (`py` is the Python launcher that comes with the
Python installer):

```powershell
git clone https://github.com/sonoftirit/bayesian-study-planner.git
cd bayesian-study-planner
py -V:3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

If PowerShell says that running scripts is disabled, allow scripts for your
user account once with
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then activate again.

On macOS or Linux, create the environment with `python3.14 -m venv .venv` and
activate it with `source .venv/bin/activate`.

You can now [run the planner](#running-the-planner) and the
[tests](#tests-and-quality). Only adding events to your calendar needs the
next step.

### 2. Set up Google Calendar access

The planner needs its own OAuth client to talk to your calendar. This is a
one-time setup in the [Google Cloud Console](https://console.cloud.google.com/),
signed in with the Google account whose calendar you want to use:

1. **Create a project.** Open the project picker at the top of the page,
   click **New project**, give it a name (for example `study-planner`) and
   click **Create**. Make sure the new project is selected.
2. **Enable the Calendar API.** Go to **APIs & Services → Library**, search
   for **Google Calendar API**, open it and click **Enable**.
3. **Configure the consent screen.** Go to
   [**Google Auth Platform**](https://console.cloud.google.com/auth/overview)
   and click **Get started**. Enter an app name and your email, choose the
   audience **External**, add your email as the contact, accept the policy and
   click **Create**.
4. **Add yourself as a test user.** On the **Audience** page, leave the
   publishing status as **Testing**. Under **Test users**, click
   **Add users**, enter your own Google address and save.
5. **Create the OAuth client.** On the **Clients** page, click
   **Create client**, choose the application type **Desktop app**, give it a
   name and click **Create**.
6. **Download the client file.** In the dialog that appears after creating the
   client, click **Download JSON** straight away, because Google may not let
   you download the secret later. The file is named something like
   `client_secret_....json`. Rename it to `credentials.json` and move it into
   the project folder. On Windows, turn on **File name extensions** (File
   Explorer → View → Show) first, so the file does not become
   `credentials.json.json`.

`credentials.json` and `token.json` (your saved login) are listed in
`.gitignore`, so Git ignores them and they are never committed.

### 3. Test the connection

```powershell
python -m planner.calendar_client
```

The first run opens your browser to log in:

- Log in with the Google account you added as a test user.
- Google warns that it **hasn't verified this app**. This is expected for a
  personal project in testing mode. Click **Continue**.
- Tick **both** permission boxes and click **Continue**. The planner needs both
  of them.

The program then finds or creates the "Study Planner" calendar and prints its
ID. It does not add any events. Your login is saved in `token.json`, so later
runs don't open the browser.

While the app is in testing mode, Google ends the saved login after 7 days. The
planner notices this and opens the browser login again.

## Running the planner

Run these from the project folder (where `credentials.json` is), with the
virtual environment active.

### Use the web interface

```powershell
streamlit run app.py
```

This starts a small web server on your own computer and opens the planner in
your browser at <http://localhost:8501>. If the browser does not open by
itself, open that address yourself.

![The plan for a 4-topic exam: a light review, the chance of passing and of high stress, and 30 minutes on each hard topic](docs/images/gui-plan.jpg)

On the page you can:

- type the course name and pick the exam date;
- add 3 or 4 topics, give each a name and mark it Easy or Hard
  (**Add topic** adds a row, the cross removes one);
- press **Make my plan** to see today's recommendation, your chance of passing
  and of high stress, the minutes for each topic, and a chart comparing the
  expected score of every option;
- open **How was this decided?** for a short explanation;
- press **Add to Google Calendar** to add the event (this uses the same
  `credentials.json` and login as the command line).

If something is missing or wrong, such as a topic without a name, the page says
what to fix. To stop the web server, go back to the terminal and press
**Ctrl+C**.

### Use the command line

```powershell
python -m planner.main
```

The planner asks for the course name, the exam date, how many topics the exam
has (3 or 4), and then each topic's name and how hard it is for you (see the
[example output](#example-output)). It then shows the expected utility of every
action, its recommendation with the chance of passing and of high stress, and
the minutes for each topic, and asks whether to add it to Google Calendar. A
mistyped answer is explained and asked again, and Ctrl+C stops the program at
any time.

The event is always added for **today**. Timed sessions start at 10:00, even if
that time has already passed.

### Run a predefined student

```powershell
python -m planner.main --scenario struggling
```

This skips the questions and uses a predefined student with three topics
(named "Topic A", "Topic B" and "Topic C" in a course called "Demo course").
It is handy for demos. The three demo students are `struggling`, `average` and
`advanced`. The extra scenarios from the [results document](docs/results.md),
such as `advanced-exam-soon`, work the same way, and
`python -m planner.main --help` lists every name. Answer `n` to the calendar
question to see the recommendation without adding anything.

## Tests and quality

```powershell
pytest -v --cov=planner   # tests with a coverage report
ruff check .              # lint
ruff format --check .     # formatting
```

What the tests cover:

- **The network.** It is a valid model, every probability table adds up to 1,
  and the structure matches the design.
- **Inference and decisions.** Expected utilities are checked against hand
  calculations, the demo students get Intense, Light and Rest, and the
  decision is checked for all 16 possible combinations of evidence with 3
  topics. The network is built and checked for both 3 and 4 topics,
  and with 3 topics the pass table must be exactly the original one.
- **The study plan.** Input checks (course name, topic names, duplicates), the
  time split in 15-minute blocks, rounding and ties, and that the times always
  add up to the whole session.
- **The calendar.** Google's service is replaced with a mock, so the tests
  check the exact event data (titles, times, time zone, all-day rest days)
  without credentials or a network connection. Login problems, such as an
  expired login, a cancelled login or a missing permission, are covered too.
- **The command line.** Answers are typed through a fake keyboard, including
  wrong answers and Ctrl+C, and the 3-day boundary for `DaysLeft` is tested
  directly. One test starts the real program to check its exit codes and that
  it prints no warnings.
- **The web interface.** The page is run with Streamlit's `AppTest`, which
  fills in the form, presses the buttons and reads the result without opening
  a browser. Google Calendar is replaced by a fake here too.
- **The documentation.** A test rebuilds every table in
  [`docs/results.md`](docs/results.md) from the model, so the document cannot
  go stale.

Any warning during the tests counts as a failure. GitHub Actions runs the same
three commands on every push and pull request.

### Testing criteria

The project counts as working when all of these hold:

| Criterion | How it is checked | Current result |
|---|---|---|
| Every unit test passes, with no warnings | `pytest` (warnings are turned into failures in `pyproject.toml`) | 454 passed |
| The code is almost fully exercised by the tests | `pytest --cov=planner` | 99% coverage |
| The model is valid | every CPT sums to 1 and pgmpy's `check_model()` passes | passes |
| Expected utilities are right | compared with values worked out by hand from the CPTs | passes |
| The planner adapts to the student | struggling → Intense, average → Light, advanced → Rest | passes |
| The written results match the code | `tests/test_results_doc.py` rebuilds every table in `docs/results.md` | passes |
| The right calendar event is sent | a fake Google service records the exact event (title, times, time zone, description) | passes |
| The code is clean | `ruff check .` and `ruff format --check .` | no problems |

### Test cases and data

There is no training data: the model is hand-crafted, so nothing is learned.
The test cases are the student scenarios in
[`planner/scenarios.py`](planner/scenarios.py) (3 demo students and 4 extra
ones), all 16 combinations of evidence for 3 topics, and a 4-topic example.
Their inputs and results are listed in [`docs/results.md`](docs/results.md).
The tests themselves are in [`tests/`](tests/).

## Project structure

```
bayesian-study-planner/
├── .github/workflows/ci.yml   # CI: lint, format check and tests on every push
├── .streamlit/config.toml     # web interface settings (colours, no usage statistics)
├── docs/
│   ├── design.md              # variables, structure, every CPT, the time split
│   └── results.md             # every scenario's EU table, explanation, limitations
├── planner/
│   ├── __init__.py
│   ├── network.py             # Bayesian network for 3-4 topics (build_model)
│   ├── decision.py            # inference, utility, expected utility, best_action
│   ├── study_plan.py          # checks the input, makes the plan, splits the time
│   ├── formatting.py          # writes minutes as text, e.g. "2 h 30 min"
│   ├── scenarios.py           # predefined demo students (evidence only)
│   ├── calendar_client.py     # Google login, Study Planner calendar, events
│   ├── main.py                # command-line program (python -m planner.main)
│   └── gui.py                 # the web page (started through app.py)
├── tests/
│   ├── test_package.py
│   ├── test_network.py
│   ├── test_decision.py
│   ├── test_study_plan.py
│   ├── test_formatting.py
│   ├── test_scenarios.py
│   ├── test_calendar_client.py
│   ├── test_main.py
│   ├── test_gui.py            # the web page, run with Streamlit's AppTest
│   └── test_results_doc.py    # keeps docs/results.md in sync with the model
├── app.py                     # starts the web interface (streamlit run app.py)
├── pyproject.toml             # ruff and pytest settings
├── requirements.txt           # runtime dependencies (pinned)
└── requirements-dev.txt       # testing and linting tools (pinned)
```

## Project status

Every feature in the original project plan is finished. The table maps each
one to the files that build it and the tests that check it.

| Feature in the original plan | Status | Code | Tests |
|---|---|---|---|
| Bayesian network of about 10 variables: difficulty of 3+ concepts, days left, stress, mastery, exam success | Done (10 variables for 3 topics, 12 for 4) | `planner/network.py` | `tests/test_network.py` |
| Hand-crafted CPTs with a reason for every number | Done | `planner/network.py`, explained in [`docs/design.md`](docs/design.md) | `tests/test_network.py` |
| Inference task with documented query variables (`ExamSuccess`, `Stress`), using a built-in algorithm | Done (pgmpy Variable Elimination) | `planner/decision.py` | `tests/test_decision.py` |
| 3 actions: Intense 5-hour block, Light 1-hour review, Rest day | Done | `planner/decision.py` | `tests/test_decision.py` |
| Utility function over exam success and stress; expected utility of each action; best action taken | Done | `planner/decision.py` | `tests/test_decision.py` |
| Google Calendar integration | Done (OAuth, own "Study Planner" calendar) | `planner/calendar_client.py` | `tests/test_calendar_client.py` |
| Student scenarios (struggling, average, advanced) that lead to different actions | Done (3 demo students and 4 extra scenarios) | `planner/scenarios.py` | `tests/test_scenarios.py`, `tests/test_results_doc.py` |
| Command-line program | Done | `planner/main.py` | `tests/test_main.py` |
| Results with an EU table for every scenario | Done | [`docs/results.md`](docs/results.md) | `tests/test_results_doc.py` |
| CI: lint and tests on every push | Done | `.github/workflows/ci.yml` | runs all of the above |

Added after the plan:

| Extra feature | Status | Code | Tests |
|---|---|---|---|
| Course name and 3 or 4 named topics | Done | `planner/study_plan.py` | `tests/test_study_plan.py` |
| Study time per topic, in 15-minute blocks | Done | `planner/study_plan.py`, `planner/formatting.py` | `tests/test_study_plan.py`, `tests/test_formatting.py` |
| Web interface | Done | `app.py`, `planner/gui.py` | `tests/test_gui.py` |

Bugs and open problems are listed under [Known issues](#known-issues). There
are no known wrong results in the model or the decision.

## Limitations

- The probabilities are hand-crafted from reasoning, not learned from student
  data.
- The utility weights are subjective. Different weights would change where the
  decision switches.
- The planner decides one day at a time. It does not plan a sequence of study
  days.
- Inputs are coarse: each topic is only Easy or Hard, and days left is only
  Few or Many.
- The split of study time between topics is a simple rule based on the
  network's numbers, not something learned or inferred.

The [results document](docs/results.md#limitations) discusses these in more
detail.

## Known issues

These are things that do not work as well as they should, or that have not
been checked yet:

- **Duplicate events.** Nothing stops the same plan from being added twice.
  The web page refuses a second click for the plan on screen, but running the
  command line twice, or reloading the page, adds a second event.
- **Event time.** Events are always added for today, and study sessions always
  start at 10:00, even when that time has already passed.
- **Date box on the web page.** Typing a whole date into the exam date box with
  the keyboard can put the digits in the wrong part of the field. Picking the
  day from the calendar pop-up works.
- **Google login.** While the Google Cloud app is in testing mode, Google ends
  the saved login after 7 days, so the browser asks you to log in again.
- **Start folder.** Both the web page and the command line look for
  `credentials.json` and `token.json` in the folder they were started from,
  so they must be started from the project folder.
- **Not yet checked by hand.** The automated tests check the exact event data
  with a fake Google service. Events with the new course-name titles (for
  example "COSC 329: Light review session") have not yet been added to a real
  Google Calendar.
- **Demo students.** `--scenario` runs use the course name "Demo course" and
  the topic names "Topic A", "Topic B" and "Topic C", so their calendar events
  carry those names too.

## Tech stack

| Purpose | Tool |
|---|---|
| Language | Python 3.14 |
| Bayesian network and inference | [pgmpy](https://pgmpy.org/) |
| Web interface | [Streamlit](https://streamlit.io/), with an [Altair](https://altair-viz.github.io/) chart |
| Calendar | Google Calendar API (`google-api-python-client`, `google-auth-oauthlib`) |
| Dates and time zones | `datetime`, `zoneinfo` |
| Testing | `pytest`, `pytest-cov`, `unittest.mock`, Streamlit's `AppTest` |
| Linting and formatting | `ruff` |
| Continuous integration | GitHub Actions |
