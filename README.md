# College of Performing Arts (COPA) — Scheduling Agent

CPSC 370 Agentic Scheduling Challenge · Team **JasonJeff** · Unit code `COPA` (Music, Dance, Theatre)

**Team members:** Jeffrey Kraskouskas, Jason Wu Chen

The agent exposes `run_agent(request: dict) -> dict` in `agent.py`, runs under the course repo's
`student_kit/connect.py`, and handles `generate_schedule`, `evaluate_change` and `repair_schedule`
(Protocol 1.0). This README is organized around the eight grading components. The CSVs came from the course and are only necessary for rebuilding history_stats.json.

---

## Setup and running

```bash
pip install -r requirements.txt            # ortools, pandas, google-genai
export GEMINI_API_KEY=your-key-here        # PowerShell: $env:GEMINI_API_KEY="your-key-here"
python -m copa_core.llm                    # prints "LLM OK: ..." if the key works

# connect to a provost (practice: start it with `docker compose up` in the course repo, omit --provost)
python student_kit/connect.py --unit COPA --team "JasonJeff" \
    --agent path/to/cpsc-370-copa-scheduler/agent.py --provost http://<instructor-ip>:8370

# tests
COPA_LLM=off python tests/run_tests.py                                 # team cases -> evaluation.json/.csv
COPA_LLM=off python tests/run_provost_samples.py path/to/cpsc370_agentic_final   # 12 provost samples (tests/provost_samples/)
python agent.py some_request.json                                      # run one request by hand
```

Environment variables: `COPA_LLM=off` forces the deterministic fallback; `COPA_LLM_MODEL` overrides the
model (default `gemini-3.6-flash`); `COPA_LLM_DEBUG=1` prints LLM errors. Anthropic or OpenAI keys
are also auto-detected.

| Path | Contents |
|---|---|
| `agent.py` | Entry point: validates the envelope, dispatches, never raises |
| `copa_core/model.py` | Parses payloads: days, times, overlap math, rooms, blackouts, unavailability |
| `copa_core/checker.py` | **Deterministic hard-constraint checker**, the single source of truth for validity |
| `copa_core/solver.py` | OR-Tools CP-SAT model shared by generate and repair |
| `copa_core/scoring.py` | Soft-preference scoring, `preference_score`, rationale text |
| `copa_core/ops.py` | The three operations |
| `copa_core/llm.py` | Swappable LLM call: JSON parsing, validation, fallback |
| `prompts/` | The four LLM prompts |
| `config/weights.json` | Preference weights, repair costs, accept threshold, solver time limit |
| `data/` | Registrar CSVs, `build_data.py`, derived `history_stats.json` |
| `tests/` | Test cases, runners and results |

---

## 1. Academic-unit model and constraints (15%)

**What the agent represents.** Each request is parsed into a normalized `Problem` (`copa_core/model.py`):

- courses: enrollment, required features, preferred and avoid times, conflict pairs, optional co-instructors
- timeslots: day set plus start and end minutes
- rooms: capacity, features, `shared` flag, `unavailable_times`
- faculty unavailability and preferences
- global constraints

Day codes (`R`/`Th`), time formats and room-ID styles (`BH 109` / `BH-109`) are normalized here, so
nothing downstream deals with input quirks.

**Time semantics.** Two timeslots conflict if they share a day and their clock intervals overlap,
whatever their IDs. Overlap is precomputed for every pair of timeslots.

**Hard constraints**, enforced by `checker.py` and built into the solver:

1. Only timeslots and rooms supplied in the envelope are used; nothing is invented.
2. No room is double-booked at overlapping times.
3. No instructor (including co-instructors) teaches overlapping sections.
4. Expected enrollment fits room capacity.
5. The room has every required feature.
6. Courses listed in `conflicts_with` don't overlap.
7. Faculty `unavailable_times` are respected (overlap semantics).
8. Room `unavailable_times` are respected (Protocol §4; this is how the provost records rooms we've conceded).
9. `blackout` and `forbidden_timeslots` global constraints are respected.
10. Each course is assigned at most once; anything not placed is listed in `unresolved`.

`cross_list_match` is recognized but not forced during generation, because the partner's time isn't
visible then. The provost aligns cross-lists afterwards, and the agent accepts any valid alignment move
(see §4).

**Soft preferences** (`config/weights.json`). Each term is about [-1, 1] before weighting:

| Preference | Weight | Source |
|---|---|---|
| Course `preferred_times` / `avoid_times` | +3.0 / -4.0 | envelope |
| Instructor `preferred_times` | +2.0 | envelope |
| Historical meeting pattern (days, duration, start time) | +2.0 | `history_stats.json` |
| Historical building / exact room | +1.0 / +0.5 | `history_stats.json` |
| Room much larger than enrollment | -1.5 × unused share | computed |
| Room shared with other units | -0.75 | envelope `shared` flag |
| Before 9:00, after 19:00, Friday | -1.0, -1.0, -0.5 | defaults |

The shared-room penalty steers us toward COPA-only rooms, so we collide with other units less and
receive fewer change requests.

**Historical-data decision.** We use historical data, as **soft evidence only**: it can make a valid
option more attractive, but never makes an invalid one valid. As the spec puts it, historical schedules
are "evidence of prior practice, not authoritative requirements."

- **Source:** the Chapman registrar exports provided with the course (`data/Fall2026.csv`,
  `data/Spring2026.csv`).
- **Processing:** `data/build_data.py` filters to COPA and active, on-campus sections with real meeting
  times. It merges rows that share a room and time (team teaching and combined sections), then writes
  per-course meeting patterns, rooms and buildings to `data/history_stats.json`.
- **Excluded:** private lessons and coaching (no room in the data), cancelled sections, `OFF CAMPUS`,
  and the 12:00am TBA placeholders.
- **Instructor IDs:** our own practice data replaces them with `FAC-###` before anything could reach an
  LLM.

---

## 2. Agent design and LLM use (15%)

```
request ─► model.py (parse/normalize) ─► solver.py (CP-SAT: hard rules by construction,
           soft prefs as objective) ─► checker.py (re-validate everything) ─► LLM (judgment +
           explanation, validated) ─► checker again for anything the LLM touched ─► JSON response
```

**Why this split.** The spec says hard constraints "must be validated, not merely described in a
prompt." The solver only creates variables for statically valid (course, timeslot, room) triples, and
encodes overlaps exactly. Two intervals overlap only if one contains the other's start time, so the
solver adds one constraint for each (day, start time) point. A separate checker then re-verifies every
schedule before it leaves the agent. If a violation ever slipped through, the post-check would drop that
assignment and report the course as unresolved; it would never be returned.

**What the LLM decides** (Gemini via `copa_core/llm.py`; prompts in `prompts/`):

1. **Accept or reject feasible change proposals** (`evaluate_change.txt`). The LLM gets both
   assignments' preference terms, the impact score and the coordinator's reason, and judges whether the
   cost is justified. It is only consulted on moves the checker has already found valid.
2. **Translate free-text global constraints** into structured blackouts (`parse_constraints.txt`).
   Its output is parsed, checked against real IDs, and enforced by the checker. Anything it can't
   express is reported in `warnings` as not enforced.
3. **Explain decisions** (`schedule_summary.txt`, `repair_summary.txt`): schedule summaries, notes on
   the weakest assignments, and per-change repair reasons, written only from facts we pass in.

**Safety rails.** All LLM output must parse as JSON and pass validation. If the LLM is unavailable or
returns junk, the agent falls back to deterministic decisions and text, so hard-constraint guarantees
never depend on it. If the LLM rejects a valid move but no lower-impact alternative exists, the decision
is overridden to accept, so the coordinator is never stalled.

**Deliberately simple.** There are no agent frameworks and no multi-step tool loops. One solver call
per operation, plus at most one or two LLM calls.

---

## 3. Schedule generation (15%)

- CP-SAT maximizes (scheduled courses × 100,000) + Σ preference scores, so it places as many
  courses as possible first, then optimizes preferences. The time limit is 20 s; the provost allows 180 s.
- **Unschedulable courses** return `status: "partial"` with each course in `unresolved` and a specific
  reason, from `diagnose_unscheduled`:
  - no room large enough
  - no large-enough room with the required features
  - every timeslot blocked by unavailability or a blackout
  - every valid slot already taken
- **`preference_score`** places the chosen assignment between the worst (0) and best (1) feasible option
  for that course, with the rest of the schedule held fixed.
- **`rationale`** lists capacity fit, features met, preferred or historical matches, and any compromise
  made.
- **Results:**
  - Provost sample 01: 38/38 placed, 0 violations.
  - Practice COPA envelope: 36/36.
  - Full Fall 2026 COPA case (217 class meetings, 37 timeslots, 32 rooms): 217/217 in about 24 s.
  - `gen_impossible_capacity`: a 120-student choir correctly reported as unresolved, since the largest
    room holds 90.

---

## 4. Change evaluation and negotiation (15%)

1. **Invalid proposal** (breaks a hard rule): **reject**, naming every broken rule and its details,
   with `impact_score: 1.0`.
2. **Valid proposal:** impact = move cost (0.2 for a time change, 0.1 for a room-only change) +
   0.8 × preference loss. The deterministic default accepts if impact ≤ 0.6; the LLM makes the final
   call within the valid set.
3. **Cross-listed course** (a `cross_list_match` member, or a reason mentioning a cross-list): any valid
   move is **accepted**, since meeting at the same time as its partner is required.
4. **Alternatives** on every rejection: the top 3 valid (timeslot, room) options, with the rest of our
   schedule held fixed and ranked by impact.
   - They are filtered to what the coordinator was trying to achieve. If it wanted the course out of a
     time window, every alternative leaves that window; if it wanted the room freed, every alternative
     uses another room.
   - Each alternative states what it costs, e.g. "loses the course's preferred time, its usual room."

**Results:**
- Provost samples 02–04 (shared room, shared instructor, cross-list): accepted with low impact.
- Sample 05 (valid, but in one of the course's `avoid_times`): rejected with impact 0.884 and 3
  alternatives, all valid.
- `eval_reject_feature_with_alternatives` (a dance class moved into a room with no dance studio):
  rejected for `room_features`, with valid studio alternatives.

---

## 5. Repair behavior (10%)

- Disruptions are applied to the envelope: room removed or blocked, capacity change, faculty
  unavailable, enrollment change, blackout, `course_must_move`. Then the same CP-SAT model runs with the
  current schedule as a hint.
- Moving a course costs 1,000 points (room change) or 1,200 (time change), so the solver moves only what
  the disruption forces, and prefers room swaps to time changes.
- Each change is labeled with why it moved: "previous assignment became invalid" vs "moved to free a
  slot for a displaced course".
- **Results on all 7 provost repair samples:**

| Disruption | Courses changed | Unnecessary changes |
|---|---|---|
| Room unavailable (whole term) | 15 | 0 |
| Enrollment change | 1 | 0 |
| Faculty unavailable | 1 | 0 |
| Blackout | 2 | 0 |
| Room capacity change | 4 | 0 |
| Escalation: room reservation | 1 | 0 |
| Escalation: course must move | 2 | 0 |

Change counts match the instructor's reference responses for every sample.

---

## 6. Testing and evaluation (15%)

**Two suites, 18 cases.** All results below are with `COPA_LLM=off`, so they are reproducible without
an API key.

- `tests/cases/`: 6 team cases, each a documented JSON file with a description, categories and
  expected behavior. Run with `tests/run_tests.py`; results in `evaluation.json` / `evaluation.csv`.
- `tests/provost_samples/`: the 12 captured provost requests from the course repo (documented in its
  README), run by `tests/run_provost_samples.py` and graded with
  the provost's own `check_response.py` plus our checker. Results in `tests/provost_samples_results.json`.

| Spec requirement | Cases |
|---|---|
| ≥4 `generate_schedule` | gen_basic_small, gen_impossible_capacity, practice_fall2026, sample 01 |
| ≥4 `evaluate_change` | eval_reject_feature_with_alternatives, samples 02–05 |
| ≥4 `repair_schedule` | repair_faculty_unavailable, repair_room_unavailable_small, samples 06–12 |
| ≥3 difficult or impossible | gen_impossible_capacity (no room fits), repair_room_unavailable_small (only theatre studio closes, so the course is unplaceable), sample 12 (course pinned to a single slot) |
| ≥2 capacity or feature | gen_impossible_capacity, eval_reject_feature_with_alternatives, sample 10 |
| ≥2 faculty or course conflicts | gen_basic_small (shared instructor + conflict pair), repair_faculty_unavailable, samples 03, 08 |
| ≥2 alternatives | eval_reject_feature_with_alternatives, sample 05 |
| ≥1 repair needing only 1–2 changes | repair_faculty_unavailable, samples 07, 08, 11 |

**Metrics** (team cases + provost samples):

| Metric | Target | Result |
|---|---|---|
| Hard-constraint compliance | 100% | **100%** (0 violations in every returned schedule) |
| Task completion | ≥90% | **100%** |
| Interface compliance | 100% | **100%** (provost's `check_response.py`) |
| Alternative validity | ≥90% | **100%** (6 of 6 alternatives valid) |
| Repair stability | lower is better | **0.0** unnecessary changes per repair |

**Integration runs.** We completed the Milestone 5 practice run and the Dec 3 graded integration run
with no issues. On the Dec 8 final, our laptop couldn't reach the instructor's provost on the first run
(a network connectivity problem, not an agent error), so we ran the agent from a different computer and
completed the second run.

Milestone 5 practice run `run-20261111-005909` (the full file is `metrics.json` in the repo root; the
other 10 units were played by reference agents). COPA's numbers:

| Metric | Milestone 5 practice |
|---|---|
| Courses placed | 36 / 36 |
| Interface compliance | 100% |
| Hard-constraint compliance | 100% (0 violations) |
| Task completion | 100% |
| Alternative validity | n/a (no rejections needed) |
| Repair stability | 0.0 (Wednesday blackout: 2 changes needed, 2 made) |
| Timeouts / silently dropped | 0 / 0 |
| Average latency | 5.3 s |

**Evidence of iteration:**
- Alternative explanations originally said "keeps a preferred pattern" even for costly options. They
  now list exactly which preferences each alternative loses.
- After reading the protocol addendum, we added room `unavailable_times`, the `shared` penalty,
  cross-list acceptance and `forbidden_timeslot_ids`, then re-validated against all 12 samples (see §8).

---

## 7. Interface and integration compliance (10%)

- Every response has `protocol_version`, echoes `request_id` and `unit`, and returns `status`
  (`completed` / `partial` / `failed`), `result`, `warnings` and `errors`.
- **Malformed requests:** a wrong protocol version, missing `request_id`, unknown operation or a
  non-object payload return `failed` with an explanation. Any internal exception is caught and
  returned as `failed`, so the connector is never crashed.
- **Stateless:** every request is handled from its own envelope (Protocol §2), so reconnecting
  mid-run is safe.
- **Timeouts:** the slowest provost sample took 8.5 s and the 217-meeting case about 24 s, against
  limits of 180 s (generate and repair) and 60 s (evaluate).
- 100% interface compliance on all 12 provost samples using the provost's own checker. The agent
  connected and completed the Milestone 5 practice run, the Dec 3 graded run, and the Dec 8 final
  (from a second computer after a network problem on the first run).

---

## 8. Documentation and reflection (5%)

### Reflection: a failure mode we found

**Room-level unavailability was silently ignored.** Our first version enforced faculty unavailability
and global blackouts, but not `rooms[].unavailable_times`. That field was introduced in the protocol
addendum, and it's how the provost records rooms we've conceded to other units. Nothing crashed: the
agent would simply place courses into reserved rooms, and the provost would count each one as a
hard-constraint violation and drop it.

We caught it by running all 12 captured provost requests through our agent and the provost's checker
before the graded run. We fixed it by turning each room's `unavailable_times` into room-scoped blocks
that both the solver and the checker enforce, then re-ran the samples: 0 violations.

**The lesson:** a checker is only as complete as the list of rules it knows about. "No violations" from
our own checker meant nothing until we tested against the coordinator's real requests.

### Other things we learned

- **Silent LLM fallback hides failures.** On Gemini's free tier, some calls hit rate limits, and the
  agent quietly used its deterministic text. The schedules were still valid, but the explanations were
  thinner. We moved to a paid key, and added `COPA_LLM_DEBUG` to surface errors.
- **We pulled an untested feature before the final run.** Between runs we built instructor-survey
  preferences (requested times and rooms, availability windows). We removed it before the final run,
  to keep the version already proven in integration rather than ship something we couldn't validate
  live.

### Known limitations

- Alternatives hold the rest of our schedule fixed. They never suggest moving a second COPA course to
  make room.
- Not modeled: per-instructor "max sections per day" and "break between classes".
- Room features for our own CSV-derived practice data are inferred from building use. The provost's
  envelope features are used at runtime.
- On the largest case the solver can stop at its 20 s limit. The result is still valid, but may not be
  the best possible schedule for preferences.
- LLM wording isn't checked automatically. Decisions are validated, but summaries need a human read.

---

## Deliverables checklist

| Required | Where |
|---|---|
| `agent.py` with `run_agent` | `agent.py` |
| Prompts, config, code, `requirements.txt` | `prompts/`, `config/`, `copa_core/`, `requirements.txt` |
| Historical or derived data | `data/` (§1) |
| README | this file |
| `agent_design.md` (2–4 pages) | `agent_design.md` |
| ≥12 documented tests | `tests/` (§6) |
| `evaluation.csv` / `.json` + Milestone 5 `metrics.json` | `evaluation.*`, `tests/provost_samples_results.json`, `metrics.json` |
| Final reflection | §8 |
