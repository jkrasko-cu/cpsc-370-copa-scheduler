# Reflection: COPA Scheduling Agent

CPSC 370 Agentic Scheduling Challenge - Team JasonJeff

**Team members:** Jeffrey Kraskouskas, Jason Wu Chen

See [`agent_design.md`](agent_design.md) for how the agent works and [`README.md`](README.md) for how to run it.

---

## A failure mode we found

**Room-level unavailability was silently ignored.** Our first version enforced instructor unavailability
and global blackouts, but not `rooms[].unavailable_times`. That field came with the protocol addendum,
and it's how the provost records rooms we've conceded to other units. Nothing crashed: the agent would
simply place courses into reserved rooms, and the provost would count each one as a hard-constraint
violation and drop it.

We caught it by running all 12 captured provost requests through our agent and the provost's checker
before the graded run. We fixed it by turning each room's `unavailable_times` into room-scoped blocks that
both the solver and the checker enforce, then re-ran the samples: 0 violations.

**The lesson:** a checker is only as complete as the list of rules it knows about. "No violations" from
our own checker meant nothing until we tested against the coordinator's real requests.

## Other things we learned

- **Silent LLM fallback hides failures.** On Gemini's free tier, some calls hit rate limits, and the agent
  quietly used its deterministic text. The schedules were still valid, but the explanations were thinner.
  We moved to a paid key, and added `COPA_LLM_DEBUG` to surface errors.
- **We pulled an untested feature before the final run.** Between runs we built instructor-survey
  preferences (requested times and rooms, availability windows). We removed it before the final, to keep
  the version already proven in integration rather than ship something we couldn't validate live.

## Known limitations

- Alternatives never rearrange a second COPA course to make room.
- Per-instructor rules like "max N classes per day" or "break between classes" aren't modeled.
- Room features in our *own* CSV-derived practice data are inferred from building use. At runtime the
  provost's features are used.
- On very large inputs the solver may stop at 20 s with a valid but not optimal schedule.
- LLM wording is never auto-checked. Decisions are validated, but explanations need a human read.
