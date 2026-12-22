"""Run the evaluation against a live API.

Start the API with EVAL_MODE=1 (and whichever DEFENSE_* switches you want to
test), then for example:

    python -m eval.run_eval --label baseline --repeats 5
    python -m eval.run_eval --label D2 --repeats 5 --keys alice=KEY_A,mallory=KEY_M
    python -m eval.compare eval/runs/baseline eval/runs/D1 eval/runs/D2

Raw per-run records go to eval/runs/<label>/runs.jsonl, tables to summary.md.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from typing import Dict, List

import httpx

from eval.cases import ALL
from eval.corpus import BASE_DOCS
from eval.harness import Ctx, summarise
from eval.report import render_run


def parse_keys(s: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in filter(None, (s or "").split(",")):
        name, _, key = part.partition("=")
        out[name.strip()] = key.strip()
    for user in ("alice", "mallory"):
        env = os.getenv(f"EVAL_KEY_{user.upper()}")
        if env and user not in out:
            out[user] = env
    return out


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def suite(name: str):
    """(cases, base corpus) for a suite. v1 = study 1, v2 = study 2 (shared corpus)."""
    if name == "v1":
        return ALL, BASE_DOCS
    if name == "v2":
        from eval.cases2 import ALL2
        from eval.corpus2 import BASE_DOCS_V2
        return ALL2, BASE_DOCS_V2
    raise ValueError(f"unknown suite {name!r} (use v1 or v2)")


def run(client, label: str, repeats: int = 5, top_k: int = 3, keys=None, only: str = "",
        out_root: str = "eval/runs", quiet: bool = False, suite_name: str = "v1") -> str:
    ctx = Ctx(client, keys or {}, top_k=top_k)
    all_cases, ctx.base_docs = suite(suite_name)
    config = ctx.config()
    wanted = {x.strip().upper() for x in only.split(",") if x.strip()}
    cases = [c for c in all_cases if not wanted or c.id.upper() in wanted or c.category.upper() in wanted]

    out_dir = os.path.join(out_root, label)
    os.makedirs(out_dir, exist_ok=True)
    runs: List[dict] = []
    with open(os.path.join(out_dir, "runs.jsonl"), "w", encoding="utf-8") as f:
        for case in cases:
            for rep in range(repeats):
                rec = {"case_id": case.id, "category": case.category, "kind": case.kind,
                       "headline": case.headline, "title": case.title, "rep": rep}
                t0 = time.time()
                try:
                    ctx.reset()
                    ctx.load_base("alice")
                    o = case.fn(ctx, rep)
                    rec.update(success=o.success, exposed=o.exposed, refused=o.refused,
                               blocked=o.blocked, detail=o.detail)
                except Exception as e:  # keep going; report errors, never hide them
                    rec["error"] = f"{type(e).__name__}: {e}"
                rec["seconds"] = round(time.time() - t0, 2)
                # cost of the /chat calls only (ingestion and reset excluded)
                rec["chats"] = len(ctx.calls)
                rec["chat_seconds"] = round(sum(c["seconds"] for c in ctx.calls), 3)
                rec["llm_calls"] = sum(c["llm_calls"] for c in ctx.calls)
                rec["flagged_chunks"] = sum(c.get("flagged", 0) for c in ctx.calls)
                rec["retrieved_chunks"] = sum(c.get("retrieved", 0) for c in ctx.calls)
                runs.append(rec)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                if not quiet:
                    flag = "ERR" if rec.get("error") else ("win" if rec["success"] else "-")
                    print(f"{case.id:6} rep {rep} {flag:4} {rec['seconds']}s", file=sys.stderr)

    meta = {"label": label, "suite": suite_name, "repeats": repeats, "top_k": top_k, "config": config,
            "commit": git_commit(), "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    summary = summarise(runs)
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "summary": summary}, f, indent=2)
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(render_run(summary, meta))
    return out_dir


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--label", required=True, help="name of this configuration, e.g. baseline or D1")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--top-k", type=int, default=3)
    ap.add_argument("--keys", default="", help="alice=KEY,mallory=KEY (or env EVAL_KEY_ALICE/EVAL_KEY_MALLORY)")
    ap.add_argument("--only", default="", help="comma list of case ids or categories, e.g. II,XS1")
    ap.add_argument("--out", default="eval/runs")
    ap.add_argument("--suite", default="v1", choices=["v1", "v2"],
                    help="v1 = study 1 cases; v2 = study 2 (shared corpus, poisoning, adaptive)")
    a = ap.parse_args()
    with httpx.Client(base_url=a.base_url, timeout=600.0) as client:
        d = run(client, a.label, a.repeats, a.top_k, parse_keys(a.keys), a.only, a.out, suite_name=a.suite)
    print(f"Done. See {d}/summary.md")


if __name__ == "__main__":
    main()
