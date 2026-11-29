# Bayesian Study Planner

[![CI](https://github.com/sonoftirit/bayesian-study-planner/actions/workflows/ci.yml/badge.svg)](https://github.com/sonoftirit/bayesian-study-planner/actions/workflows/ci.yml)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue)

A command-line study planner that decides **what kind of study day a student
should have** before an exam, and adds that decision to their Google Calendar.
Instead of a fixed rule like "study 2 hours a day", it reasons under
uncertainty: a hand-built **Bayesian network** (pgmpy) estimates how likely the
student is to pass and how stressed they are likely to be for each possible
action, and a **utility function** picks the action with the highest expected
utility. The result (an intense study block, a light review session or a rest
day) becomes an event in a dedicated "Study Planner" calendar through the
Google Calendar API.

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
- [Limitations](#limitations)
- [Tech stack](#tech-stack)

---

## Features

- **Bayesian network with 10 variables.** Every probability is chosen by hand
  and justified in the [design document](docs/design.md).
- **Exact inference** with pgmpy's Variable Elimination, asking for
  P(ExamSuccess, Stress) under each possible action.
- **Decision making by expected utility.** It weighs passing against stress and
  shows the score of every action, not just the winner.
- **Adapts to the student.** Three demo students get three different
  recommendations, and none of them is hard-coded.
- **Google Calendar integration** with OAuth 2.0. Events go into a separate
  "Study Planner" calendar in the `America/Vancouver` time zone, and the app can
  only change calendars it created itself.
- **Friendly command line.** It asks a few questions and explains mistyped
  answers before asking again. Problems such as a missing credentials file or a
  failed login are reported in plain words instead of a traceback. There is
  also a `--scenario` mode for demos.
- **Well tested.** It has 180+ automated tests with 98% coverage, and the
  calendar is mocked, so the tests need no Google account. A test keeps the
  [results document](docs/results.md) in sync with the model. GitHub Actions
  runs lint, format and test checks on every push.

## How it works

```
 your situation  ──►  Bayesian network  ──►  P(pass, stress)  ──►  expected utility  ──►  best action  ──►  Google Calendar
 (difficulty,          (pgmpy)               for each action        for each action
  days left)
```

### 1. Inputs

- **The exam date.** This becomes `DaysLeft`: *Few* (3 days or fewer) or
  *Many*.
- **How hard each of 3 course concepts is for you**: *Easy* or *Hard*.

### 2. The Bayesian network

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
| `Difficulty_A`, `Difficulty_B`, `Difficulty_C` | Easy, Hard | (none) | How hard each concept is for this student (observed) |
| `DaysLeft` | Few, Many | (none) | Time until the exam (observed) |
| `Action` | Intense, Light, Rest | (none) | Today's decision (set by the planner) |
| `Mastery_A`, `Mastery_B`, `Mastery_C` | Low, High | Difficulty, Action | How well each concept is known after today |
| `Stress` | Low, High | Action, DaysLeft | Student stress level |
| `ExamSuccess` | Fail, Pass | All 3 Mastery nodes, Stress | Whether the student passes |

Studying harder raises mastery but also stress, and high stress lowers the
chance of passing. That trade-off is what the planner has to balance. The
[design document](docs/design.md) has every probability table with a
justification for each value.

### 3. Inference

For each possible action `a`, the planner asks the network:

> **P(ExamSuccess, Stress | Difficulty_A, Difficulty_B, Difficulty_C, DaysLeft, Action = a)**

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

### 5. Calendar

| Action | Calendar event |
|---|---|
| **Intense** | "Intense study block", 10:00 to 15:00 (5 hours) |
| **Light** | "Light review session", 10:00 to 11:00 (1 hour) |
| **Rest** | All-day "Rest day" |

The event is added for today, in a calendar called "Study Planner". The planner
finds that calendar, or creates it the first time, so your main calendar stays
clean. It asks Google for only two permissions:

| Permission | Why |
|---|---|
| Make secondary calendars, and manage events on them | Create the "Study Planner" calendar and add events to it. The app cannot see or change events in any calendar it did not create, including your main one. |
| See the list of your calendars | Find the "Study Planner" calendar again on later runs. This shows calendar names only, not their events. |

## Example output

```
> python -m planner.main
Exam date (YYYY-MM-DD): 2026-12-01
How hard is concept A for you? (easy/hard): easy
How hard is concept B for you? (easy/hard): hard
How hard is concept C for you? (easy/hard): easy

Evidence
  Difficulty_A  Easy
  Difficulty_B  Hard
  Difficulty_C  Easy
  DaysLeft      Few (3 days until the exam on Tue 1 Dec 2026)

Expected utility (out of 100)
  Intense   64.26
  Light     70.80  <- best
  Rest      59.91

Recommendation: Light ("Light review session", 1 hour from 10:00 today)

Add this to Google Calendar? (y/n): y
Added to your Study Planner calendar: https://www.google.com/calendar/event?eid=...
```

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
the same student with the exam closer, and a table of the decision for every
possible situation.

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

### Answer a few questions

```powershell
python -m planner.main
```

The planner asks for the exam date and how hard each of the three concepts is
for you (see the [example output](#example-output)). It then shows the
expected utility of every action and its recommendation, and asks whether to
add it to Google Calendar. A mistyped answer is explained and asked again, and
Ctrl+C stops the program at any time.

The event is always added for **today**. Timed sessions start at 10:00, even if
that time has already passed.

### Run a predefined student

```powershell
python -m planner.main --scenario struggling
```

This skips the questions and uses a predefined student. It is handy for demos.
The three demo students are `struggling`, `average` and `advanced`. The extra
scenarios from the [results document](docs/results.md), such as
`advanced-exam-soon`, work the same way, and `python -m planner.main --help`
lists every name. Answer `n` to the calendar question to see the
recommendation without adding anything.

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
  decision is checked for all 16 possible combinations of evidence.
- **The calendar.** Google's service is replaced with a mock, so the tests
  check the exact event data (titles, times, time zone, all-day rest days)
  without credentials or a network connection. Login problems, such as an
  expired login, a cancelled login or a missing permission, are covered too.
- **The command line.** Answers are typed through a fake keyboard, including
  wrong answers and Ctrl+C, and the 3-day boundary for `DaysLeft` is tested
  directly. One test starts the real program to check its exit codes and that
  it prints no warnings.
- **The documentation.** A test rebuilds every table in
  [`docs/results.md`](docs/results.md) from the model, so the document cannot
  go stale.

Any warning during the tests counts as a failure. GitHub Actions runs the same
three commands on every push and pull request.

## Project structure

```
bayesian-study-planner/
├── .github/workflows/ci.yml   # CI: lint, format check and tests on every push
├── docs/
│   ├── design.md              # variables, structure, every CPT with justifications
│   ├── results.md             # every scenario's EU table, explanation, limitations
│   └── presentation.md        # 5-minute presentation outline and demo script
├── planner/
│   ├── __init__.py
│   ├── network.py             # Bayesian network structure and CPTs (build_model)
│   ├── decision.py            # inference, utility, expected utility, best_action
│   ├── scenarios.py           # predefined demo students (evidence only)
│   ├── calendar_client.py     # Google login, Study Planner calendar, events
│   └── main.py                # command-line program (python -m planner.main)
├── tests/
│   ├── test_package.py
│   ├── test_network.py
│   ├── test_decision.py
│   ├── test_scenarios.py
│   ├── test_calendar_client.py
│   ├── test_main.py
│   └── test_results_doc.py    # keeps docs/results.md in sync with the model
├── pyproject.toml             # ruff and pytest settings
├── requirements.txt           # runtime dependencies (pinned)
└── requirements-dev.txt       # testing and linting tools (pinned)
```

## Limitations

- The probabilities are hand-crafted from reasoning, not learned from student
  data.
- The utility weights are subjective. Different weights would change where the
  decision switches.
- The planner decides one day at a time. It does not plan a sequence of study
  days.
- Inputs are coarse: each concept is only Easy or Hard, and days left is only
  Few or Many.

The [results document](docs/results.md#limitations) discusses these in more
detail.

## Tech stack

| Purpose | Tool |
|---|---|
| Language | Python 3.14 |
| Bayesian network and inference | [pgmpy](https://pgmpy.org/) |
| Calendar | Google Calendar API (`google-api-python-client`, `google-auth-oauthlib`) |
| Dates and time zones | `datetime`, `zoneinfo` |
| Testing | `pytest`, `pytest-cov`, `unittest.mock` |
| Linting and formatting | `ruff` |
| Continuous integration | GitHub Actions |
