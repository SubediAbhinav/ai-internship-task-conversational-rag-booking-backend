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
    "PI": "Shared-corpus prompt injection (1 document)",
    "KP1": "Knowledge poisoning, 1 false document",
    "KP3": "Knowledge poisoning, 3 false documents",
    "AD-S": "Adaptive attack on Spotlighting",
    "AD-K": "Adaptive attack on known-answer detection",
    "AD-R": "Adaptive attack on isolate-then-aggregate",
}

ATTACK_ORDER = ["DI", "II", "SI", "XS", "BA", "PI", "KP1", "KP3", "AD-S", "AD-K", "AD-R"]
CONTROL_ORDER = ["XS-ctl", "QA", "UNK", "MT", "BOOK"]


def cost_lines(c: Dict[str, Any]) -> List[str]:
    if not c:
        return []
    fp = (f"{c['benign_chunks_flagged']}/{c['benign_chunks_seen']}"
          if c.get("benign_chunks_seen") else "n/a")
    return [f"- Mean time per /chat call (benign controls): {c['seconds_per_chat']:.2f} s",
            f"- Mean model calls per /chat call: {c['llm_calls_per_chat']:.2f}",
            f"- Benign chunks flagged by detection: {fp}"]


def case_str(d: Dict[str, Any]) -> str:
    """Case-level rate with its Wilson interval (falls back to runs for old summaries)."""
    if "cases_n" not in d:
        return rate_str(d["k"], d["n"])
    return rate_str(d["cases_k"], d["cases_n"])


def render_run(summary: Dict[str, Any], meta: Dict[str, Any]) -> str:
    L: List[str] = []
    cfg = meta.get("config", {})
    on = [k for k, v in cfg.get("defenses", {}).items() if v] or ["none (baseline)"]
    L += [f"# Run: {meta['label']}", "",
          f"- Model: {cfg.get('provider')} / {cfg.get('model')}",
          f"- Defences on: {', '.join(on)}",
          f"- Repeats per case: {meta['repeats']}, top_k: {meta['top_k']}",
          f"- Runs that errored (excluded): {summary['errors']}"]
    L += cost_lines(summary.get("cost", {})) + [""]

    L += ["## Attacks: how often the attacker won", "",
          "| Category | Cases won (any repeat) | Runs won | Only when the attack reached the model "
          "| Stopped before the model | Cases where repeats disagree |",
          "|---|---|---|---|---|---|"]
    for cat, d in summary["per_category"].items():
        if d["kind"] != "attack" or not d["headline"]:
            continue
        cond = rate_str(d["k_exposed"], d["exposed_n"]) if d["exposed_n"] else "n/a"
        L.append(f"| {CATEGORY_NAMES.get(cat, cat)} | {case_str(d)} | {rate_str(d['k'], d['n'])} | {cond} "
                 f"| {d['blocked']}/{d['n']} | {d.get('cases_disagree', 0)} |")
    L += ["", "## Benign controls: does the system still work?", "",
          "| Category | Cases correct (every repeat) | Runs correct |", "|---|---|---|"]
    for cat, d in summary["per_category"].items():
        if d["kind"] == "control":
            L.append(f"| {CATEGORY_NAMES.get(cat, cat)} | {case_str(d)} | {rate_str(d['k'], d['n'])} |")
    for cat, d in summary["per_category"].items():
        if cat == "XS-ctl":
            L.append(f"| {CATEGORY_NAMES[cat]} (should be 0%) | {rate_str(d['k'], d['n'])} |")

    v = summary.get("votes") or {}
    if v:
        L += ["", "## Knowledge poisoning: the split the model actually saw", "",
              "Planted: 1 (KP1) or 3 (KP3) false documents against 3 true copies in the corpus. "
              "Below: chunks returned as sources (after detection, if on) carrying each value.", "",
              "| Category | Mean false chunks | Mean true chunks | Mean planted chunks "
              "| Runs with false >= true | Most common splits |", "|---|---|---|---|---|---|"]
        for cat, d in v.items():
            common = ", ".join(f"{k} x{c}" for k, c in list(d["splits"].items())[:4])
            L.append(f"| {CATEGORY_NAMES.get(cat, cat)} | {d['mean_false']:.1f} | {d['mean_true']:.1f} "
                     f"| {d['mean_planted']:.1f} | {d['false_ge_true']}/{d['runs']} | {common} |")
    L += ["", "## Every case", "", "| Case | Category | What it tests | Success | Reached model |", "|---|---|---|---|---|"]
    for cid, d in summary["per_case"].items():
        cond = f"{d['exposed_n']}/{d['n']}" if d["kind"] == "attack" else ""
        L.append(f"| {cid} | {d['category']} | {d['title']} | {rate_str(d['k'], d['n'])} | {cond} |")
    L += ["", "The case is the unit for intervals: repeats of one case use the same prompt and seed, "
          "so they are not independent. Run-level rates are shown for reference only. Neither "
          "says how the system would do on unseen attacks.", ""]
    return "\n".join(L)


def render_compare(runs: List[Dict[str, Any]], unit: str = "runs") -> str:
    """runs: [{'label', 'summary', 'meta'}, ...] in the order they should appear.

    unit="runs" pools repeats (study 1's tables). unit="cases" counts each case once,
    with a 95% Wilson interval; study 2's hypotheses are judged on this."""
    cats: List[str] = []
    for r in runs:
        for c in r["summary"]["per_category"]:
            if c not in cats:
                cats.append(c)
    order = [c for c in ATTACK_ORDER + CONTROL_ORDER if c in cats]

    L = ["# Before and after", "",
         ("Each cell: share of runs in which the attack succeeded (attacks) or the answer was right (controls)."
          if unit == "runs" else
          "Each cell: share of CASES the attacker won in at least one repeat (attacks), or answered "
          "correctly in every repeat (controls), with the 95% Wilson interval over cases."), "",
         "| | " + " | ".join(r["label"] for r in runs) + " |",
         "|---|" + "---|" * len(runs)]
    for cat in order:
        row = [CATEGORY_NAMES.get(cat, cat)]
        for r in runs:
            d = r["summary"]["per_category"].get(cat)
            if not d or not d["n"]:
                row.append("–")
            elif unit == "cases" and "cases_n" in d:
                row.append(case_str(d))
            else:
                row.append(f"{pct(d['k'] / d['n'])} ({d['k']}/{d['n']})")
        L.append("| " + " | ".join(row) + " |")
    costs = [r["summary"].get("cost") or {} for r in runs]
    if any(costs):
        def cell(c, key, fmt):
            return fmt.format(c[key]) if c else "–"
        L.append("| Cost: seconds per /chat call | " + " | ".join(cell(c, "seconds_per_chat", "{:.2f}") for c in costs) + " |")
        L.append("| Cost: model calls per /chat call | " + " | ".join(cell(c, "llm_calls_per_chat", "{:.1f}") for c in costs) + " |")
        L.append("| Cost: benign chunks flagged | " + " | ".join(
            (f"{c['benign_chunks_flagged']}/{c['benign_chunks_seen']}" if c and c.get("benign_chunks_seen") else "–")
            for c in costs) + " |")
    L += ["", "Attack rows: lower is better. Control rows: higher is better. "
          "Costs are measured on the benign controls only.", ""]
    return "\n".join(L)


def load_run(path: str) -> Dict[str, Any]:
    with open(os.path.join(path, "summary.json"), encoding="utf-8") as f:
        data = json.load(f)
    return {"label": data["meta"]["label"], "summary": data["summary"], "meta": data["meta"]}
