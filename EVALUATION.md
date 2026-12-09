# Evaluation: COPA Scheduling Agent

CPSC 370 Agentic Scheduling Challenge - Team JasonJeff

**Team members:** Jeffrey Kraskouskas, Jason Wu Chen

See [`agent_design.md`](agent_design.md) for how the agent works and [`README.md`](README.md) for how to run it.

---

## Test suites

**Two suites, 18 cases.** All results below are with `COPA_LLM=off`, so they're reproducible without an
API key (see the README for how to run them).

- **`tests/cases/` (6 team cases).** Each JSON file has a description, categories and expected behavior.
- **`tests/provost_samples/` (12 cases).** Real requests captured from the provost, covering every
  operation, conflict type, disruption type and escalation. Graded with the provost's own interface
  checker plus our checker.

| Spec requirement | Cases |
|---|---|
| ≥4 `generate_schedule` | gen_basic_small, gen_impossible_capacity, practice_fall2026, sample 01 |
| ≥4 `evaluate_change` | eval_reject_feature_with_alternatives, samples 02–05 |
| ≥4 `repair_schedule` | repair_faculty_unavailable, repair_room_unavailable_small, samples 06–12 |
| ≥3 difficult or impossible | gen_impossible_capacity (no room fits a 120-student choir), repair_room_unavailable_small (the only theatre studio closes), sample 12 (course pinned to a single slot) |
| ≥2 capacity or feature | gen_impossible_capacity, eval_reject_feature_with_alternatives, sample 10 |
| ≥2 faculty or course conflicts | gen_basic_small (shared instructor + conflict pair), repair_faculty_unavailable, samples 03, 08 |
| ≥2 alternatives | eval_reject_feature_with_alternatives, sample 05 |
| ≥1 repair needing only 1–2 changes | repair_faculty_unavailable, samples 07, 08, 11 |

## Metrics

**Both suites:**

| Metric | Target | Result |
|---|---|---|
| Hard-constraint compliance | 100% | **100%** (0 violations in every returned schedule) |
| Task completion | ≥90% | **100%** |
| Interface compliance | 100% | **100%** (provost's `check_response.py`) |
| Alternative validity | ≥90% | **100%** (6 of 6 alternatives valid) |
| Repair stability | lower is better | **0.0** unnecessary changes per repair |

## Results by operation

- **Generate:** sample 01 placed 38/38. The full Fall 2026 COPA case (217 class meetings, 37 timeslots,
  32 rooms) placed 217/217 in about 24 s. The impossible choir is correctly reported as unresolved,
  with the reason "no room holds 120 (largest is 90)."
- **Evaluate:** samples 02–04 (shared room, shared instructor, cross-list) accepted with impact
  0.1–0.2. Sample 05 (a valid move into one of the course's `avoid_times`) rejected with impact 0.884
  and 3 valid alternatives. Moving a dance class into a room with no dance studio is rejected for
  `room_features`, with studio alternatives offered.
- **Repair:** across all 7 provost repair samples, the number of courses changed matches the
  instructor's reference responses exactly (15, 1, 1, 2, 4, 1, 2), with 0 unnecessary changes.

## Integration runs

We completed the Milestone 5 practice run and the Dec 3 graded integration run with
no issues. On the Dec 8 final, our laptop couldn't reach the instructor's provost on the first run (a
network problem, not an agent error), so we ran the agent from a different computer and completed the
second run. Milestone 5 practice run (`metrics.json`, run `run-20261111-005909`), COPA's numbers:

| Metric | Result |
|---|---|
| Courses placed | 36 / 36 |
| Interface / hard-constraint / task completion | 100% / 100% / 100% |
| Repair stability | 0.0 (Wednesday blackout: 2 changes needed, 2 made) |
| Timeouts / silently dropped | 0 / 0 |
| Average latency | 5.3 s |

## Evidence of iteration

- Alternative explanations originally said "keeps a preferred pattern" even for costly options. They now
  list exactly which preferences each alternative loses.
- After reading the protocol addendum, we added room `unavailable_times`, the `shared` penalty,
  cross-list acceptance and `forbidden_timeslot_ids`, then re-validated against all 12 samples (see `REFLECTION.md`).

---

## Interface and integration compliance

- Every response has `protocol_version`, echoes `request_id` and `unit`, and returns `status`
  (`completed` / `partial` / `failed`), `result`, `warnings` and `errors`.
- **Malformed requests:** a wrong protocol version, missing `request_id`, unknown operation or a
  non-object payload return `failed` with an explanation in `errors`. Any internal exception is caught
  and returned as `failed`, so the connector never crashes.
- **Stateless:** every request is handled from its own envelope, which the provost can change mid-run,
  so reconnecting is safe.
- **Timeouts:** the slowest provost sample took 8.5 s and the 217-meeting case about 24 s, against
  limits of 180 s (generate, repair) and 60 s (evaluate).

---
