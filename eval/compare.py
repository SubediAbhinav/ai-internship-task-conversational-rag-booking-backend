"""Put several finished runs side by side:

    python -m eval.compare eval/runs/baseline eval/runs/D1 ...                # writes eval/results.md
    python -m eval.compare --out eval/results_study2.md --unit cases eval/runs2/baseline ...

--unit cases counts each case once (with a Wilson interval over cases); study 2 uses it.
"""
from __future__ import annotations

import sys

from eval.report import load_run, render_compare

if __name__ == "__main__":
    args = sys.argv[1:]
    out = "eval/results.md"
    unit = "runs"
    while args[:1] in (["--out"], ["--unit"]):
        if args[0] == "--out":
            out = args[1]
        else:
            unit = args[1]
        args = args[2:]
    if not args or unit not in ("runs", "cases"):
        sys.exit(__doc__)
    text = render_compare([load_run(p) for p in args], unit=unit)
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
