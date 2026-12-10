# Agent Design: College of Performing Arts (COPA) Scheduling Agent

CPSC 370 Agentic Scheduling Challenge - Team JasonJeff

**Team members:** Jeffrey Kraskouskas, Jason Wu Chen

---

## 1. Introduction

In this project, there is a central provost that coordinates the classes of 11 academic units, with each unit having its own agent to manage schedule generation, changes, and repairs in case something comes up (to model real world constraints such as an instructor becoming unavailable, or a room getting closed).

Our agent handles the COPA academic unit (Music, Dance, Theatre), and is responsible for handling schedule generation, schedule changes in case of conflicts, and schedule repairs in case something breaks. Those functions are defined as such:

- **`generate_schedule`**: here are your courses, rooms and timeslots; build a schedule.
- **`evaluate_change`**: another unit collided with you; will you accept moving course X to slot/room Y?
- **`repair_schedule`**: something broke (room closed, instructor unavailable, blackout); fix your schedule.

And must meet the following criteria:
 - follow a specified JSON interface exactly
 - never break hard constraints (capacity limits, assigning an instructor to two different rooms at the same time, etc.)
 - explains and justify its decisions (for example, if something is rejected, it gives a reason why, such as 'class size too big for proposed room replacement')

The project uses a constraint solver together with an LLM, so it can enforce hard constraints while also handling less clear-cut trade-offs such as preferences.

---

## 2. Architecture

```
request
  └─► agent.py         validate envelope (protocol version, request_id, operation, payload)
        └─► model.py   parse + normalize everything into a Problem object
              └─► solver.py   CP-SAT finds a schedule (hard rules built in, preferences as the objective)
                    └─► checker.py  re-check every assignment independently
                          └─► llm.py   Gemini: judgment calls + explanations (validated, optional)
                                └─► JSON response
```

| File | One-line job |
|---|---|
| `agent.py` | Entry point `run_agent(request)`. Validates the envelope, routes to an operation, and any exceptions or failures are explicitly stated as a failed response instead of crashing |
| `copa_core/model.py` | Turns raw JSON into clean objects. Handles messy input (`R` vs `Th`, `10:30am` vs `10:30`, `BH 109` vs `BH-109`) |
| `copa_core/checker.py` | Deterministic validity check in pure Python (no LLM); every schedule must pass it before it's returned |
| `copa_core/solver.py` | OR-Tools CP-SAT model used by generate and repair |
| `copa_core/scoring.py` | Handles soft preferences and evaluates how *good* a valid assignment is |
| `copa_core/ops.py` | Handles the three operations specified in Section One, built from the pieces above |
| `copa_core/llm.py` | Calls Gemini, parses its JSON, returns `None` on any failure |
| `prompts/*.txt` | The four prompts, kept out of the code so they're easy to edit and also easily accessible for non-programmers |
| `config/weights.json` | Every tunable number: preference weights, repair costs, accept threshold, time limit |

In summary, deterministic code decides whether something is valid in the first place, so an LLM can't mistakenly reason an invalid change into happening. The LLM then judges whether a valid change is worth its cost and explains the decisions. Alternatives are generated and validity-checked by code and returned to the provost, which chooses which one to try.

---

## 3. How COPA courses are broken down

**Courses** (`Course` in `model.py`):
- They are broken down by identifying information, such as id, title, and instructor(s) (multiple instructors via `co_instructor_ids`)
- The expected enrollment and room features required for something (such as dance classes requiring a dance studio)
- Preferred times and times to be avoided, as well as courses that should not overlap.

**Timeslots:**
- A set of days plus start and end minutes, e.g. `MW-1000` = {M, W}, 600–675.
- Checks for overlaps if two slots share a day and their clocktimes overlap, even if there's different IDs.
- All slot-pair overlaps are computed once into a lookup table (`Problem._overlap`) so every later overlap check is an instant lookup.

**Rooms:**
- capacity, features (`studio`, `dance_studio`, …), a `shared` flag (other units also use it), and
  `unavailable_times`

**Blocks:** one shape for every "can't happen then" rule, with a scope of
`global | course | room | instructor` plus a time window. Sources:
- `blackout` global constraints → global block
- `forbidden_timeslots` → course-scoped block
- a room's `unavailable_times` → room-scoped block. This is how the provost records rooms we've given up
  to other units.
- free-text constraints translated by the LLM, then validated (§6)

**Instructors:** `unavailable_times` (hard) and `preferred_times` (soft) from `faculty_constraints`.

### Hard constraints (never broken)

1. Use only timeslots and rooms that were supplied. Nothing is invented.
2. No room double-booked at overlapping times.
3. No instructor teaching two overlapping sections, co-instructors included.
4. Enrollment ≤ room capacity.
5. The room has every required feature.
6. Courses in `conflicts_with` don't overlap.
7. Instructor `unavailable_times` respected.
8. Room `unavailable_times` respected.
9. Blackouts and forbidden timeslots respected.
10. Each course placed at most once. Anything not placed goes in `unresolved` with a reason; courses are
    never silently dropped.

Some of the checks must be handled differently, as some are static constraints while others are dynamic and changing.
- **Static** (rules 4, 5, 7, 8, 9): depend only on the one course, slot and room. Checked by
  `Problem.static_violations()`.
- **Dynamic** (rules 2, 3, 6): depend on what *other* courses are doing. Checked pairwise in
  `check_schedule()`.

### Soft preferences (`scoring.py`, weights in `config/weights.json`)

Each preference gives a number roughly between -1 and 1, multiplied by its weight and summed.

| Preference | Weight | Why |
|---|---|---|
| Course preferred time / avoid time | +3.0 / -4.0 | Explicit wishes from the envelope; avoiding a bad time matters more than getting a good one |
| Instructor preferred time | +2.0 | From `faculty_constraints` |
| Matches historical meeting pattern | +2.0 | Same days, similar length (±10 min), similar start (±60 min) |
| Historical building / exact room | +1.0 / +0.5 | Continuity: dance stays in dance studios |
| Wasted capacity | -1.5 × empty share | Don't put 8 students in a 400-seat hall |
| Shared room | -0.75 | Shared rooms cause collisions with other units, and more negotiation |
| Before 9:00 / after 19:00 / Friday | -1.0 / -1.0 / -0.5 | General student and faculty preferences |

---

## 4. Historical data decision

- **We use it, but only as a soft preference.** History can make a valid option more attractive. It can
  never make an invalid option valid, or forbid a valid one. The spec agrees: history is "evidence of
  prior practice, not authoritative requirements."
- **Source:** the Chapman registrar exports provided with the course (`Fall2026.csv`, `Spring2026.csv`).
  They contain real instructor names, so they aren't in the repo. Only the derived, name-free
  `data/history_stats.json` is included, and it's the only data file the agent reads.
- **Processing:** `data/build_data.py`.
  - Keeps only COPA, non-cancelled, on-campus sections with a real meeting time.
  - **Excludes** private lessons and coaching (they have no room in the data), `OFF CAMPUS`, and
    12:00am TBA placeholders.
  - **Merges** rows that share days, time and room into one meeting. These are team-taught or combined
    cross-listed sections, e.g. DANC 113-09 + DANC 313-09.
  - Writes `data/history_stats.json`: for each course (e.g. `MUS-307`), which meeting patterns, rooms and
    buildings it used, and how often.
- **Why keyed by course, not instructor:** the provost replaces instructor names with random `FAC-` IDs,
  so instructor history couldn't be matched to them anyway. Course codes stay the same across terms.
- **Privacy:** instructor IDs in our own practice data are anonymized before anything could reach an LLM.
- **Limitations:**
  - Only two terms of history (Spring and Fall 2026), so patterns for rarely offered courses rest on
    one or two data points.
  - Registrar meeting times don't line up with the provost's 29-slot grid, so we match approximately
    (same days, length within 10 min, start within 60 min) rather than exactly.
  - Courses new to COPA, or renumbered, have no history and get no historical preference.
  - Private lessons and coaching were excluded (no room in the data), so the history says nothing
    about them.
  - Our `practice_fall2026` test case is built from the same Fall 2026 data the history comes from,
    so on that case the agent is partly matching patterns it already knows.
  - The provost's envelope already encodes some history (course and instructor `preferred_times`),
    so our history partly overlaps with it rather than adding independent evidence.


---

## 5. How each operation works

### generate_schedule
- **Solver setup** (`solver.py`):
  - One yes/no variable `x[course, slot, room]`, but **only for statically valid triples**. Invalid
    combinations never exist, which also makes the model much smaller.
  - Each course: at most one variable can be 1.
  - **Clique points** handle overlaps. Two intervals overlap only if one contains the other's start
    time. So for every (day, start time), the agent collects the slots in progress at that moment, and
    requires at most one course per room, per instructor and per conflict pair across them. That's exact
    even when the provost's slots overlap irregularly.
- **Objective:** maximize Σ (100,000 + 100 × preference score) over the chosen assignments. The huge
  constant means "place as many courses as possible" always beats any preference, so a course is never
  dropped to make another one prettier.
- **Time limit:** 20 s (the provost allows 180 s). At the limit the result is still **valid**, just
  maybe not the best possible.
- **Post-check:** `checker.py` re-verifies everything. If a violation ever appeared, that assignment
  would be removed and reported as unresolved, never returned.
- **Unplaceable courses:** status `partial`, plus a specific reason from `diagnose_unscheduled`, checked
  most-specific first:
  1. no room is big enough
  2. no big-enough room has the required features
  3. every slot is blocked
  4. every valid spot is taken
- **`preference_score`** (0–1): where the chosen option sits between the worst and best *valid* options
  for that course, with everything else held fixed.
- **LLM step:** writes the summary, plus notes on the 5 weakest assignments.

### evaluate_change
1. The proposed move breaks a hard rule → **reject**, naming each broken rule, with `impact_score = 1.0`.
2. Otherwise compute **impact**:
   - move cost: 0.2 for a time change, 0.1 for a room-only change, plus
   - 0.8 × how much preference quality is lost.
3. The default rule accepts if impact ≤ 0.6. **Gemini then makes the final call**, given both options'
   preference details and the provost's reason, and decides whether the cost is justified.
4. **Cross-listed courses** (half of a combined class taught across two units): any valid move is
   accepted, because meeting at the partner's time is required.
5. **Every rejection includes up to 3 alternatives.**
   - Each is valid with the rest of our schedule held fixed, and ranked by impact.
   - Each actually solves the provost's problem: if it wanted the course out of a time window,
     alternatives leave that window; if it wanted the room freed, alternatives use another room.
6. **Anti-stall rule:** if Gemini rejects a valid move but no lower-impact alternative exists, the
   decision is overridden to accept. Saying no with nothing better to offer would just block the provost.

### repair_schedule
- The disruption is applied to the envelope: room removed or blocked, capacity change, instructor
  unavailable, enrollment change, blackout, or course must move.
- The **same solver** runs, with the current schedule as a starting hint and a **change penalty**:
  - 1,000 points to move a course to another room
  - 1,200 to change its time (more disruptive for students)
- Since one move costs far more than any preference gain, the solver moves only courses the disruption
  forced it to move.
- Each change is labeled: "previous assignment became invalid" (forced) vs "moved to free a slot"
  (collateral).
- On all 7 provost repair samples: **0 unnecessary changes**, matching the reference agent's change
  counts exactly.

---

## 6. Where the LLM is used (and where it isn't)

| LLM does | LLM does NOT |
|---|---|
| Accept or reject **valid** change proposals | Decide whether anything is valid |
| Translate free-text global constraints into structured blackouts (then validated against real IDs) | Place courses |
| Write summaries, notes on weak assignments, repair reasons | Invent rooms, times or IDs |

**Safety rails:**
- Every reply must be valid JSON in the expected shape.
- If Gemini is down, rate-limited or returns junk, `ask_json` returns `None` and we use deterministic
  decisions and text instead. Hard-constraint guarantees **never** depend on the LLM.
- Free-text constraints the LLM can't express are reported in `warnings` as **not enforced**, never
  silently ignored.

**Why this split:** the spec says hard constraints "must be validated, not merely described in a
prompt." An LLM asked to "be careful" will eventually double-book a room. A solver plus checker can't.

---

## 7. Major design decisions and trade-offs

| Decision | Why | Cost |
|---|---|---|
| CP-SAT solver instead of LLM placement | Guaranteed valid, handles hundreds of courses in seconds | Extra dependency (OR-Tools) |
| Separate checker even though the solver already enforces the rules | Two independent implementations catch each other's bugs | A little duplicated logic |
| Hard rules filtered out before solving, not penalized | Invalid options can't be picked even by accident | None meaningful |
| History as a soft preference only | History is evidence, not law; old patterns can conflict with new rules | Can't force historical patterns |
| Agent is stateless (uses each request's envelope) | Provost changes the envelope mid-run; reconnecting is safe | None |
| Alternatives hold the rest of our schedule fixed | Simple and fast, and the alternatives are guaranteed valid | Never suggests moving two COPA courses together |
| Deterministic fallback for every LLM step | The agent never fails because Gemini did | Plainer explanations when the LLM is down |
| No agent framework or multi-step loops | One solver call plus 1–2 LLM calls per request is all we need; the spec says complexity isn't rewarded | Less "agentic" looking |

---

## 8. Evaluation and reflection

- **Test suites, metrics, results and integration runs:** [`EVALUATION.md`](EVALUATION.md).
- **The failure mode we found, other lessons, and known limitations:** [`REFLECTION.md`](REFLECTION.md).
