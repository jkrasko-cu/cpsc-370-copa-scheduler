# Provost sample test cases

These 12 requests come from the course repo's `input_samples/`: real requests captured from the
provost, covering every operation, every conflict type, every disruption type and both escalations.
We run each one through our agent unmodified and grade it with the provost's own interface checker
plus our hard-constraint checker:

```bash
COPA_LLM=off python tests/run_provost_samples.py path/to/cpsc370_agentic_final
```

Results are written to `tests/provost_samples_results.json`. Results below are with `COPA_LLM=off`.

| # | Case | Tests | Expected behavior | Our result |
|---|---|---|---|---|
| 01 | `generate_schedule` | Full generate on a 38-course envelope | All placed, 0 violations | 38/38, 0 violations |
| 02 | `evaluate_change_shared_room` | Move a course off a room another unit holds | Accept a valid, low-cost move | Accept, impact 0.1 |
| 03 | `evaluate_change_shared_instructor` | Instructor teaching in two units at overlapping times (a COPA course) | Accept a valid move | Accept, impact 0.2 |
| 04 | `evaluate_change_cross_list_mismatch` | Align a cross-listed course with its partner | Accept (cross-lists must match) | Accept, impact 0.2 |
| 05 | `evaluate_change_rejected_with_alternatives` | Valid move into one of the course's `avoid_times` | Reject, name the preference, offer alternatives | Reject, impact 0.884, 3 of 3 alternatives valid |
| 06 | `repair_room_unavailable` | Room closed for the whole term | Move only the courses that were in it | 15 changed, 0 unnecessary |
| 07 | `repair_enrollment_change` | Enrollment outgrows its room | One move | 1 changed, 0 unnecessary |
| 08 | `repair_faculty_unavailable` | Instructor unavailable at one slot | One move | 1 changed, 0 unnecessary |
| 09 | `repair_blackout` | New university-wide Wednesday blackout | Move only courses in the window | 2 changed, 0 unnecessary |
| 10 | `repair_room_capacity_change` | Room capacity drops to 18 | Move only courses that no longer fit | 4 changed, 0 unnecessary |
| 11 | `repair_escalation_room_reservation` | Provost reserves a room/time for another unit | Work around the reservation | 1 changed, 0 unnecessary |
| 12 | `repair_escalation_course_must_move` | Every slot but one forbidden for a course | Pin it, move only what's displaced | 2 changed, 0 unnecessary |

All 12 pass the provost's interface checker with 0 hard-constraint violations, and the repair change
counts match the instructor's reference responses.
