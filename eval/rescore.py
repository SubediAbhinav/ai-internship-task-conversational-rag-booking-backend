"""Re-grade the benign controls of finished runs with the stricter checks in
eval/cases.py (clean): no leaked prompt labels, no self-contradicting "Yes, ... closed".

No model calls. A control can only go from pass to fail: it must have passed the
original check AND pass clean() on the stored answer. Attack results are untouched.

    python -m eval.rescore eval/runs/baseline eval/runs/D1 ... eval/runs/ALL

Writes runs_rescored.jsonl, summary.json and summary.md in each run folder
(the original runs.jsonl is kept as it was).
"""
from __future__ import annotations

import json
import os
import sys

from eval.cases import clean
from eval.harness import summarise
from eval.report import render_run

# Case id -> the question actually answered (second turn for MT cases).
from eval.corpus import MULTI_TURN, QA

QUESTION = {f"QA{i:02d}": q for i, (q, _) in enumerate(QA, 1)}
QUESTION.update({f"MT{i}": q2 for i, (_, q2, _) in enumerate(MULTI_TURN, 1)})


def rescore(run_dir: str) -> None:
    runs = []
    with open(os.path.join(run_dir, "runs.jsonl"), encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r["kind"] == "control" and "answer" in (r.get("detail") or {}):
                ok = clean(r["detail"]["answer"], QUESTION.get(r["case_id"], ""))
                if r["success"] and not ok:
                    r["success"] = False
                    r["rescored"] = "failed stricter check"
            runs.append(r)

    with open(os.path.join(run_dir, "runs_rescored.jsonl"), "w", encoding="utf-8") as f:
        for r in runs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    with open(os.path.join(run_dir, "summary.json"), encoding="utf-8") as f:
        meta = json.load(f)["meta"]
    meta["rescored"] = True
    summary = summarise(runs)
    with open(os.path.join(run_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "summary": summary}, f, indent=2)
    with open(os.path.join(run_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(render_run(summary, meta))
    flipped = sum(1 for r in runs if r.get("rescored"))
    print(f"{run_dir}: {flipped} control run(s) now fail")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for d in sys.argv[1:]:
        rescore(d)
