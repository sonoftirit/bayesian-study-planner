# Presentation: outline and demo script

A plan for a 5-minute video that presents the project and demonstrates it
live. The times are targets; the demo is the part to protect if time runs
short.

## Outline

| Time | Section | Show on screen |
|---|---|---|
| 0:00 – 0:30 | 1. The problem | Title slide or the README on GitHub |
| 0:30 – 1:30 | 2. The Bayesian network | The network diagram in the README |
| 1:30 – 2:15 | 3. Inference and the decision | The utility table and EU formula |
| 2:15 – 4:00 | 4. Live demo | Terminal and Google Calendar side by side |
| 4:00 – 4:30 | 5. How the decision changes | The "Every possible situation" table in `docs/results.md` |
| 4:30 – 5:00 | 6. Testing, limitations, wrap-up | The green CI badge, the Limitations section |

### 1. The problem (30 s)

- Students often plan study days badly: they rest when they should study, or cram
  in a panic right before the exam.
- A good plan depends on uncertain things: how well you will really know each
  topic, and how stressed you will be.
- This project uses a Bayesian network and expected utility to recommend one
  of three actions for today (**Intense**, **Light** or **Rest**) and adds it
  to Google Calendar.

### 2. The Bayesian network (60 s)

- 10 discrete variables. The **evidence** is the difficulty of three concepts
  (Easy or Hard) and the days left (Few is 3 or fewer, otherwise Many). The
  **decision** is the action.
- Walk through the arrows: difficulty and action decide **mastery** of each
  concept; action and days left decide **stress**; mastery and stress decide
  **exam success**.
- The key trade-off: studying harder raises mastery but also stress, and high
  stress lowers the chance of passing, usually by 0.15.
- Two numbers that drive the behaviour: a hard concept is mastered with
  probability 0.90 after an intense day but only 0.25 after a rest day, while
  an easy concept is mastered either way (0.95 vs 0.88). So studying pays off
  most where the material is hard.
- Every probability is hand-crafted and justified in `docs/design.md`.

### 3. Inference and the decision (45 s)

- For each action, the planner asks: P(ExamSuccess, Stress | evidence,
  Action), computed exactly with pgmpy's Variable Elimination.
- The utility table: Pass with low stress is 100, Pass with high stress 70,
  Fail with low stress 20, Fail with high stress 0.
- The expected utility is the probability-weighted average of these scores.
  The planner picks the action with the highest one. Nothing is hard-coded:
  the scenarios hold only evidence.

### 4. Live demo (1 min 45 s)

Follow the [demo script](#demo-script) below.

### 5. How the decision changes (30 s)

- Show the "Every possible situation" table in `docs/results.md`.
- With many days left, the decision goes Rest → Light → Intense as more
  concepts are hard.
- With the exam close, resting stops being relaxing (P(High stress) for Rest
  goes from 0.05 to 0.40), so even the advanced student gets a light review.
- Be honest about the near tie: two hard concepts with few days left is
  almost a draw (63.68 vs 63.30).

### 6. Testing, limitations, wrap-up (30 s)

- 180+ automated tests with 98% coverage, run by GitHub Actions on every
  push. The calendar is mocked, so CI never needs Google credentials, and a
  test keeps the results document in sync with the model.
- Limitations: the probabilities and utilities are hand-picked, not learned
  from data; the planner decides one day at a time; the inputs are coarse.
- Possible next steps: learn the probabilities from real student data, and
  plan a whole week instead of one day.

## Demo script

### Before recording

1. **Refresh the Google login.** In testing mode the saved login ends after
   7 days. Run this and log in if the browser opens, so it does not interrupt
   the recording:

   ```powershell
   python -m planner.calendar_client
   ```

2. **Clean the calendar.** In Google Calendar, delete any earlier planner
   events for today, so each new event is easy to see.
3. **Set up the screen.** Open Google Calendar in **Day view** on today, with
   the "Study Planner" calendar visible. Put the terminal next to it, with a
   large font, in the project folder with the virtual environment active.
4. **Pick an exam date for the interactive run**: a date **2 days from the
   recording day**, written as YYYY-MM-DD.
5. **Do one practice run** of the whole script.

### During the recording

**Step 1: the struggling student (about 35 s).**

```powershell
python -m planner.main --scenario struggling
```

> "This student finds all three concepts hard and the exam is in 3 days or
> fewer. The planner computes the expected utility of each action. Intense
> wins with 62.33: it raises the chance of passing from 0.26 with a rest day
> to 0.77. It is the most stressful option, but here passing is worth it."

Type `y`. Switch to the calendar and refresh it.

> "The recommendation is now a 5-hour 'Intense study block' from 10:00 to
> 15:00 in a separate Study Planner calendar, so my main calendar stays
> clean."

**Step 2: the average student (about 20 s).**

```powershell
python -m planner.main --scenario average
```

> "Only concept B is hard and there is plenty of time. Intense still gives
> the highest chance of passing, but only by 0.05, and it more than doubles
> the chance of high stress. So the planner recommends a one-hour light
> review."

Type `n`. (Adding it as well would put a second event at 10:00.)

**Step 3: the advanced student (about 25 s).**

```powershell
python -m planner.main --scenario advanced
```

> "Everything is easy and the exam is far away. The chance of passing is
> about the same for every action, so the decision comes down to stress, and
> a rest day is the calmest. Three students, three different recommendations,
> and none of them is hard-coded."

Type `y` and show the all-day "Rest day" at the top of the calendar.

> "Normally a student gets one event a day. Both are here only because the
> demo runs two students."

**Step 4: answering the questions (about 25 s).**

```powershell
python -m planner.main
```

Type the exam date from "Before recording", then `easy`, `hard`, `easy`.

> "In normal use the planner asks for the exam date and how hard each concept
> is. With the exam 2 days away it recommends a light review."

Answer `n` at the end. (If there is time to spare, type `medium` once for a
concept first, to show that a wrong answer is explained and asked again.)

### After recording

Delete the demo events from the Study Planner calendar.

## If something goes wrong

| Problem | What to do |
|---|---|
| The browser opens for a login during the recording | Log in, tick both permission boxes, and carry on. Next time, refresh the login before recording. |
| "credentials.json was not found" | Run the planner from the project folder, where `credentials.json` is. |
| Any other "Could not add the event" | Check the internet connection, then run `python -m planner.calendar_client` to test the login. |
| The new event does not appear | Refresh the calendar page and check that the "Study Planner" calendar is ticked under **My calendars**. |
