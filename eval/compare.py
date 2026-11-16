"""Put several finished runs side by side:  python -m eval.compare eval/runs/baseline eval/runs/D1 ..."""
from __future__ import annotations

import sys

from eval.report import load_run, render_compare

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    text = render_compare([load_run(p) for p in sys.argv[1:]])
    with open("eval/results.md", "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
