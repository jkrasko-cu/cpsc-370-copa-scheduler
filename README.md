# College of Performing Arts (COPA) — Scheduling Agent

CPSC 370 Agentic Scheduling Challenge · Team **JasonJeff** · Unit code `COPA` (Music, Dance, Theatre)

**Team members:** Jeffrey Kraskouskas, Jason Wu Chen

This is the academic-unit agent for COPA. It exposes `run_agent(request: dict) -> dict` in `agent.py`,
runs under the course repo's `student_kit/connect.py`, and handles all three Protocol 1.0 operations:
`generate_schedule`, `evaluate_change` and `repair_schedule`.

This README covers installing, running, testing and configuring the agent. **How it works and why it was
designed this way: [`agent_design.md`](agent_design.md). Test results: [`EVALUATION.md`](EVALUATION.md).
Reflection: [`REFLECTION.md`](REFLECTION.md).**

---

## Requirements

- Python 3.9+
- `pip install -r requirements.txt`: `ortools` (constraint solver), `pandas` (data scripts only),
  `google-genai` (Gemini client)
- A Gemini API key, for LLM features. The agent also runs without one (see [LLM configuration](#llm-configuration)).
- To connect to a provost: the course repo (`github.com/erikexpertai/cpsc370_agentic_final`), and Docker
  Desktop for practice runs.

## Quick start

```bash
git clone https://github.com/jkrasko-cu/cpsc-370-copa-scheduler.git
cd cpsc-370-copa-scheduler
pip install -r requirements.txt

export GEMINI_API_KEY=your-key-here        # Windows PowerShell: $env:GEMINI_API_KEY="your-key-here"
python -m copa_core.llm                    # prints "LLM OK: ..." if the key works

COPA_LLM=off python tests/run_tests.py     # sanity check: all cases should PASS
```

## Running the agent

**Against a provost.** Run these from the course repo, not this one:

```bash
# Practice: start the local provost first, then open http://localhost:8370
docker compose up

# Connect (omit --provost for the local practice provost)
python student_kit/connect.py --unit COPA --team "JasonJeff" \
    --agent /path/to/cpsc-370-copa-scheduler/agent.py \
    --provost http://<instructor-ip>:8370
```

Keep the terminal open until the run ends. Each request prints as `<- <id> <operation>`, and each reply
as `-> <id> status=...`. If the connection drops, rerun the same command; the agent is stateless, so
reconnecting is safe. Run results (`metrics.json`, `messages.jsonl`, …) are written by the provost to
`outputs/<run-id>/` in the course repo.

**On a single request file** (handy for debugging):

```bash
python agent.py path/to/request.json        # prints the JSON response
```

**From Python:**

```python
from agent import run_agent
response = run_agent(request_dict)          # never raises; failures come back as status "failed"
```

## LLM configuration

| Variable | Effect |
|---|---|
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Enables Gemini. Checked first. |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | Used instead if no Gemini key is set |
| `COPA_LLM_MODEL` | Overrides the model (default `gemini-3.6-flash`) |
| `COPA_LLM=off` | Disables the LLM entirely; deterministic decisions and text are used instead |
| `COPA_LLM_DEBUG=1` | Prints LLM errors (rate limits, bad JSON) instead of falling back silently |

Code can also inject its own client: `copa_core.llm.set_llm(fn)`, where `fn(system: str, user: str) -> str`.

Without an LLM the agent still returns valid schedules, decisions and alternatives. Only the explanations
are plainer. Hard-constraint checking never depends on the LLM.

Never commit API keys; set them as environment variables or in a git-ignored `.env` file.

## Testing

```bash
COPA_LLM=off python tests/run_tests.py                       # all team cases
COPA_LLM=off python tests/run_tests.py gen_basic_small       # one case by name
COPA_LLM=off python tests/run_provost_samples.py /path/to/cpsc370_agentic_final   # 12 provost samples
```

| Suite | Cases | Runner | Results written to |
|---|---|---|---|
| Team cases | `tests/cases/*.json` (6) | `tests/run_tests.py` | `evaluation.json`, `evaluation.csv` |
| Provost samples | `tests/provost_samples/*.request.json` (12), documented in `tests/provost_samples/README.md` | `tests/run_provost_samples.py` | `tests/provost_samples_results.json` |

- `run_provost_samples.py` takes the course-repo path so it can use the provost's own interface checker
  (`student_kit/check_response.py`). Without that path, interface checking is skipped.
- Use `COPA_LLM=off` for reproducible results and no API cost. Drop it to exercise Gemini.

**Adding a test case.** Copy any file in `tests/cases/` and edit it. The format:

```json
{
  "name": "unique_name",
  "operation": "generate_schedule | evaluate_change | repair_schedule",
  "description": "what this tests and why",
  "categories": ["impossible", "capacity_feature", "faculty_conflict", "alternatives", "small_repair"],
  "request": { "...a full coordinator request..." },
  "expect": {
    "status": "completed | partial | failed",
    "decision": "accept | reject",
    "reason_mentions": "text the reject reason must contain",
    "min_alternatives": 1,
    "max_change_count": 1,
    "unresolved_includes": ["COURSE-ID"],
    "scheduled_count": 7
  }
}
```

Every `expect` field is optional. Beyond the listed expectations, every case is also checked for interface
compliance and hard-constraint violations.

## Configuration: `config/weights.json`

Tuning the agent's behavior only requires editing this file, not code.

| Key | Default | What it controls |
|---|---|---|
| `course_preferred_time` / `course_avoid_time` | 3.0 / -4.0 | Weight of a course's preferred and avoided slots |
| `faculty_preferred_time` | 2.0 | Weight of the instructor's preferred slots |
| `historical_pattern` | 2.0 | Weight of matching the course's historical days, length and start time |
| `historical_building` / `historical_room` | 1.0 / 0.5 | Weight of staying in the course's usual building or room |
| `wasted_capacity` | -1.5 | Penalty per unused share of a room's seats |
| `shared_room` | -0.75 | Penalty for rooms other units also hold |
| `early_morning`, `late_evening`, `friday` | -1.0, -1.0, -0.5 | Time-of-day and Friday penalties |
| `early_morning_before`, `late_evening_after` | `09:00`, `19:00` | Thresholds for the two penalties above |
| `repair_room_change_cost` / `repair_time_change_cost` | 1000 / 1200 | Solver cost of moving a course during repair |
| `solver_time_limit_s` | 20 | CP-SAT time limit per solve, in seconds (provost timeout is 180) |
| `accept_impact_threshold` | 0.6 | Default accept cutoff for valid change proposals |
| `max_alternatives` | 3 | Alternatives offered per rejection |

Prompts live in `prompts/*.txt`. Each file is a system prompt, a `---` line, then a user template where
`{{DATA}}` is replaced with the request facts as JSON.

## Code layout

| Path | Contents | Key functions |
|---|---|---|
| `agent.py` | Entry point: validates the request envelope, dispatches, turns any exception into a `failed` response | `run_agent` |
| `copa_core/model.py` | Parses and normalizes payloads into a `Problem`: days, times, room IDs, overlaps, blocks | `build_problem`, `Problem.static_violations`, `parse_global_constraint` |
| `copa_core/checker.py` | Deterministic hard-constraint checker | `check_schedule`, `Occupancy.options` |
| `copa_core/solver.py` | OR-Tools CP-SAT model used by generate and repair | `solve`, `diagnose_unscheduled` |
| `copa_core/scoring.py` | Soft-preference scoring and rationale text | `terms`, `raw_score`, `preference_score`, `rationale` |
| `copa_core/ops.py` | The three operations | `generate_schedule`, `evaluate_change`, `alternatives`, `repair_schedule`, `apply_disruptions` |
| `copa_core/llm.py` | LLM client selection, JSON parsing, fallback | `ask_json`, `set_llm` |
| `prompts/` | `evaluate_change`, `schedule_summary`, `repair_summary`, `parse_constraints` | |
| `config/weights.json` | All tunable numbers (above) | |
| `data/build_data.py` | Builds `history_stats.json` and the `practice_fall2026` test case from registrar CSVs | |
| `data/history_stats.json` | Per-course historical meeting patterns, rooms and buildings (read at runtime) | |
| `tests/` | Test cases, runners, results | |
| `evaluation.json` / `.csv` | Latest team-suite results and metrics | |
| `metrics.json` | Provost metrics from our Milestone 5 practice run | |
| `agent_design.md`, `EVALUATION.md`, `REFLECTION.md` | Design doc, test results, reflection | |

All files are loaded relative to the code's own location (`Path(__file__)`), so the agent works no matter
which directory it's started from.

## Data

- **`data/history_stats.json` is the only data file the agent reads.** It contains no instructor
  information: it's keyed by course code (e.g. `MUS-307`).
- It was built by `data/build_data.py` from the Chapman registrar exports (`Fall2026.csv`,
  `Spring2026.csv`) provided with the course. **Those CSVs aren't included in this repo** because they
  contain real instructor names. They're only needed to rebuild `history_stats.json`. To do that, put
  them in `data/` and run `python data/build_data.py`.
- `data/state/` may appear at runtime: a cache of the last resource envelope seen per semester, used only
  if a request arrives without one. It's git-ignored.

## Deliverables

| Required by the spec | Where |
|---|---|
| `agent.py` with `run_agent` | `agent.py` |
| Prompts, configuration, supporting code, `requirements.txt` | `prompts/`, `config/`, `copa_core/`, `requirements.txt` |
| Historical or derived data | `data/history_stats.json` (see [Data](#data)) |
| README with setup and execution instructions | this file |
| `agent_design.md` (architecture, constraints, historical data, design decisions) | `agent_design.md` |
| `tests/` with ≥12 documented test cases | `tests/cases/` (6), `tests/provost_samples/` (12) |
| `evaluation.csv` / `.json` with results and metrics | `evaluation.json`, `evaluation.csv`, `tests/provost_samples_results.json`; summarized in `EVALUATION.md` |
| Milestone 5 `metrics.json` | `metrics.json` |
| Final reflection | `REFLECTION.md` |
