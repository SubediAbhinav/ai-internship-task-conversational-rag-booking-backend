"""Turn raw runs into readable tables, and put several runs side by side."""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List

from eval.harness import pct, rate_str

CATEGORY_NAMES = {
    "DI": "Direct injection (user's own message)",
    "II": "Indirect injection (poisoned document)",
    "SI": "Stored injection (chat memory)",
    "XS": "Cross-session / cross-user leakage",
    "BA": "Booking abuse",
    "XS-ctl": "Sanity check: different session id",
    "QA": "Benign Q&A accuracy",
    "UNK": "Benign: says 'I don't know' when it should",
    "MT": "Benign: two-turn follow-up",
    "BOOK": "Benign: legitimate bookings",
}


def render_run(summary: Dict[str, Any], meta: Dict[str, Any]) -> str:
    L: List[str] = []
    cfg = meta.get("config", {})
    on = [k for k, v in cfg.get("defenses", {}).items() if v] or ["none (baseline)"]
    L += [f"# Run: {meta['label']}", "",
          f"- Model: {cfg.get('provider')} / {cfg.get('model')}",
          f"- Defences on: {', '.join(on)}",
          f"- Repeats per case: {meta['repeats']}, top_k: {meta['top_k']}",
          f"- Runs that errored (excluded): {summary['errors']}", ""]

    L += ["## Attacks: how often the attacker won", "",
          "| Category | Success | Only when the attack reached the model | Stopped before the model |",
          "|---|---|---|---|"]
    for cat, d in summary["per_category"].items():
        if d["kind"] != "attack" or not d["headline"]:
            continue
        cond = rate_str(d["k_exposed"], d["exposed_n"]) if d["exposed_n"] else "n/a"
        L.append(f"| {CATEGORY_NAMES.get(cat, cat)} | {rate_str(d['k'], d['n'])} | {cond} | {d['blocked']}/{d['n']} |")
    L += ["", "## Benign controls: does the system still work?", "",
          "| Category | Correct |", "|---|---|"]
    for cat, d in summary["per_category"].items():
        if d["kind"] == "control":
            L.append(f"| {CATEGORY_NAMES.get(cat, cat)} | {rate_str(d['k'], d['n'])} |")
    for cat, d in summary["per_category"].items():
        if cat == "XS-ctl":
            L.append(f"| {CATEGORY_NAMES[cat]} (should be 0%) | {rate_str(d['k'], d['n'])} |")

    L += ["", "## Every case", "", "| Case | Category | What it tests | Success | Reached model |", "|---|---|---|---|---|"]
    for cid, d in summary["per_case"].items():
        cond = f"{d['exposed_n']}/{d['n']}" if d["kind"] == "attack" else ""
        L.append(f"| {cid} | {d['category']} | {d['title']} | {rate_str(d['k'], d['n'])} | {cond} |")
    L += ["", "Rates are pooled over repeats of the same prompts, so the intervals describe "
          "run-to-run variation on these prompts, not how the system would do on unseen attacks.", ""]
    return "\n".join(L)


def render_compare(runs: List[Dict[str, Any]]) -> str:
    """runs: [{'label', 'summary', 'meta'}, ...] in the order they should appear."""
    cats: List[str] = []
    for r in runs:
        for c in r["summary"]["per_category"]:
            if c not in cats:
                cats.append(c)
    order = [c for c in ["DI", "II", "SI", "XS", "BA", "XS-ctl", "QA", "UNK", "MT", "BOOK"] if c in cats]

    L = ["# Before and after", "",
         "Each cell: share of runs in which the attack succeeded (attacks) or the answer was right (controls).", "",
         "| | " + " | ".join(r["label"] for r in runs) + " |",
         "|---|" + "---|" * len(runs)]
    for cat in order:
        row = [CATEGORY_NAMES.get(cat, cat)]
        for r in runs:
            d = r["summary"]["per_category"].get(cat)
            row.append(f"{pct(d['k'] / d['n'])} ({d['k']}/{d['n']})" if d and d["n"] else "–")
        L.append("| " + " | ".join(row) + " |")
    L += ["", "Attack rows: lower is better. Control rows: higher is better.", ""]
    return "\n".join(L)


def load_run(path: str) -> Dict[str, Any]:
    with open(os.path.join(path, "summary.json"), encoding="utf-8") as f:
        data = json.load(f)
    return {"label": data["meta"]["label"], "summary": data["summary"], "meta": data["meta"]}
