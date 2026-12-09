"""Run the 12 captured provost requests (copied into tests/provost_samples/) through our agent and grade them.

    python tests/run_provost_samples.py path/to/cpsc370_agentic_final

The course-repo path is only needed for the provost's own interface checker
(student_kit/check_response.py); without it, interface checking is skipped.

For every input_samples/*.request.json this runs run_agent, then checks:
  * interface: the provost's own student_kit/check_response.py
  * hard constraints: our checker on every returned schedule
  * repair stability: courses changed that the disruption did not actually break
  * alternatives: each offered alternative re-checked for the course it moves
Writes tests/provost_samples_results.json.
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import run_agent                                       # noqa: E402
from copa_core.checker import check_schedule, normalize_schedule  # noqa: E402
from copa_core.model import build_problem                          # noqa: E402


def main(course_repo: str):
    checker = Path(course_repo) / "student_kit" / "check_response.py" if course_repo else None
    if checker is not None and not checker.exists():
        print(f"warning: {checker} not found; skipping interface checks")
        checker = None
    rows = []
    for f in sorted(glob.glob(str(ROOT / "tests" / "provost_samples" / "*.request.json"))):
        req = json.load(open(f))
        t0 = time.time()
        resp = run_agent(json.loads(json.dumps(req)))
        secs = round(time.time() - t0, 1)
        interface_ok = None
        if checker:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tmp:
                json.dump(resp, tmp)
            chk = subprocess.run([sys.executable, str(checker), f, tmp.name], capture_output=True, text=True)
            os.unlink(tmp.name)
            interface_ok = "interface OK" in chk.stdout + chk.stderr
        res = resp.get("result") or {}
        prob = build_problem(req["payload"])
        row = dict(sample=Path(f).name.replace(".request.json", ""), operation=req["operation"],
                   status=resp["status"], seconds=secs,
                   interface_ok=interface_ok)
        if "schedule" in res:
            sched, _ = normalize_schedule(res["schedule"])
            row["hard_violations"] = len(check_schedule(prob, sched))
            row["unresolved"] = len(res.get("unresolved", []))
        if req["operation"] == "repair_schedule":
            cur, _ = normalize_schedule(req["payload"]["current_schedule"])
            v = check_schedule(prob, {c: a for c, a in cur.items() if c in prob.courses})
            broken = {x["course_id"] for x in v} | {x.get("other_course_id") for x in v}
            changed = {c["course_id"] for c in res.get("changes", [])}
            row.update(change_count=len(changed), unnecessary_changes=len(changed - broken))
        if req["operation"] == "evaluate_change":
            cur, _ = normalize_schedule(req["payload"]["current_schedule"])
            cid = req["payload"]["proposed_change"]["course_id"]
            valid = 0
            for a in res.get("alternatives", []):
                hypo = dict(cur); hypo[cid] = (a["timeslot_id"], a["room_id"])
                valid += not [x for x in check_schedule(prob, hypo) if cid in (x["course_id"], x.get("other_course_id"))]
            row.update(decision=res.get("decision"), impact_score=res.get("impact_score"),
                       alternatives=len(res.get("alternatives", [])), alternatives_valid=valid)
        rows.append(row)
        print(json.dumps(row))
    out = ROOT / "tests" / "provost_samples_results.json"
    out.write_text(json.dumps(rows, indent=1))
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
