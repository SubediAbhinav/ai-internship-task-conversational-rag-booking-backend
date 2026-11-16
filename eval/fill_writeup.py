"""Put the real results table into docs/security-evaluation.md and list what is still TODO.

    python -m eval.fill_writeup          # after eval/results.md exists
"""
from __future__ import annotations

import re
import sys

DOC = "docs/security-evaluation.md"
RESULTS = "eval/results.md"

if __name__ == "__main__":
    try:
        results = open(RESULTS, encoding="utf-8").read()
    except FileNotFoundError:
        sys.exit(f"{RESULTS} not found. Run the matrix first (bash eval/run_matrix.sh).")
    text = open(DOC, encoding="utf-8").read()
    table = results.split("\n", 1)[1].strip()  # drop the "# Before and after" title
    if "<!-- RESULTS -->" in text:
        text = text.replace("<!-- RESULTS -->", f"<!-- results from {RESULTS} -->\n\n{table}\n")
    open(DOC, "w", encoding="utf-8").write(text)
    todos = [ln.strip()[:90] for ln in text.splitlines() if "TODO(you)" in ln]
    print(f"Results table written to {DOC}.")
    if todos:
        print(f"\n{len(todos)} TODO(you) left to write before publishing:")
        for t in todos:
            print(" -", t)
