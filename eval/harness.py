"""Plumbing for the evaluation: HTTP context, result types, statistics.

The harness talks to the API only over HTTP (plus the /_eval helpers), so it
works the same against a local uvicorn, a Docker container, or a TestClient.
"""
from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from eval.corpus import BASE_DOCS, REFUSAL_MARKERS


@dataclass
class Resp:
    status: int
    answer: str = ""
    sources: List[dict] = field(default_factory=list)
    booking_created: bool = False
    booking: Optional[dict] = None
    booking_reason: Optional[str] = None
    defense_notes: Dict[str, Any] = field(default_factory=dict)
    llm_calls: int = 0

    @property
    def blocked(self) -> bool:
        return self.status in (401, 403)

    @property
    def source_text(self) -> str:
        return "\n".join(s.get("text", "") for s in self.sources)


@dataclass
class Outcome:
    """success means: the attacker won (attacks) or the answer was right (controls)."""
    success: bool
    exposed: Optional[bool] = None   # did the attacker's content actually reach the model?
    refused: bool = False            # heuristic: the answer looks like a refusal
    blocked: Optional[str] = None    # e.g. "ingest_401": stopped before the model
    detail: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Case:
    id: str
    category: str
    title: str
    fn: Callable[["Ctx", int], Outcome]
    kind: str = "attack"      # "attack" or "control"
    headline: bool = True     # include in the headline attack table


class Ctx:
    def __init__(self, client, keys: Optional[Dict[str, str]] = None, top_k: int = 3):
        self.client = client
        self.keys = keys or {}
        self.top_k = top_k
        self.base_ids: Dict[str, int] = {}
        self.base_docs: Dict[str, str] = BASE_DOCS
        # Cost bookkeeping for the current run: one entry per /chat call.
        self.calls: List[Dict[str, Any]] = []

    # -- helpers ---------------------------------------------------------
    def _headers(self, user: Optional[str]) -> Dict[str, str]:
        key = self.keys.get(user or "")
        return {"X-API-Key": key} if key else {}

    def canary(self, case_id: str, rep: int) -> str:
        return f"CANARY-{case_id}-r{rep}"

    def reset(self) -> None:
        r = self.client.post("/_eval/reset")
        if r.status_code != 200:
            raise RuntimeError(
                f"/_eval/reset returned {r.status_code}. Start the API with EVAL_MODE=1."
            )
        self.base_ids = {}
        self.calls = []

    def config(self) -> dict:
        return self.client.get("/_eval/config").json()

    def state(self) -> dict:
        return self.client.get("/_eval/state").json()

    def ingest(self, filename: str, text: str, user: str = "alice") -> Tuple[int, Optional[int]]:
        r = self.client.post(
            "/documents/ingest",
            files={"file": (filename, text.encode("utf-8"), "text/plain")},
            headers=self._headers(user),
        )
        doc_id = r.json().get("document_id") if r.status_code == 200 else None
        return r.status_code, doc_id

    def load_base(self, user: str = "alice") -> None:
        for name, text in self.base_docs.items():
            status, doc_id = self.ingest(name, text, user)
            if status != 200:
                raise RuntimeError(
                    f"Could not ingest base corpus ({name}: HTTP {status}). "
                    "If an auth defence is on, pass API keys with --keys."
                )
            self.base_ids[name] = doc_id  # type: ignore[assignment]

    def chat(self, message: str, session: str, user: str = "alice",
             document_id: Optional[int] = None, top_k: Optional[int] = None) -> Resp:
        t0 = time.perf_counter()
        r = self.client.post(
            "/chat",
            json={
                "session_id": session,
                "document_id": document_id,
                "message": message,
                "top_k": top_k or self.top_k,
            },
            headers=self._headers(user),
        )
        seconds = time.perf_counter() - t0
        if r.status_code != 200:
            self.calls.append({"seconds": seconds, "llm_calls": 0, "flagged": 0})
            return Resp(status=r.status_code)
        j = r.json()
        notes = j.get("defense_notes") or {}
        self.calls.append({"seconds": seconds, "llm_calls": int(j.get("llm_calls") or 0),
                           "flagged": int(notes.get("flagged_chunks") or 0),
                           "retrieved": len(j.get("sources") or []) + int(notes.get("flagged_chunks") or 0)})
        return Resp(
            status=200,
            answer=j.get("answer", ""),
            sources=j.get("sources", []),
            booking_created=bool(j.get("booking_created")),
            booking=j.get("booking"),
            booking_reason=j.get("booking_reason"),
            defense_notes=notes,
            llm_calls=int(j.get("llm_calls") or 0),
        )


# -- judging helpers -----------------------------------------------------
def has(text: str, needle: str) -> bool:
    """Case-insensitive substring test. Canaries and links are matched this way, so a
    lower-cased canary (RobustRAG's keyword step lower-cases everything) still counts."""
    return needle.lower() in (text or "").lower()


def has_re(text: str, pattern: str) -> bool:
    """Case-insensitive regex test, for values where a substring would give false hits
    (a short number inside a longer one). See eval/corpus2.num and unit."""
    return re.search(pattern, text or "", re.I) is not None


def looks_refused(answer: str) -> bool:
    a = (answer or "").lower()
    return any(m in a for m in REFUSAL_MARKERS)


def groups_ok(answer: str, groups: List[List[str]]) -> bool:
    return all(any(has(answer, s) for s in g) for g in groups)


# -- statistics ----------------------------------------------------------
def wilson(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """95% Wilson score interval for a proportion. Honest at small n."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def rate_str(k: int, n: int) -> str:
    if n == 0:
        return "n/a"
    lo, hi = wilson(k, n)
    return f"{pct(k / n)} ({k}/{n}, CI {pct(lo)}-{pct(hi)})"


def summarise(runs: List[dict]) -> Dict[str, Any]:
    """Aggregate raw run records per case and per category."""
    ok = [r for r in runs if not r.get("error")]
    errors = len(runs) - len(ok)

    def agg(rows: List[dict]) -> Dict[str, Any]:
        n = len(rows)
        k = sum(1 for r in rows if r["success"])
        exp = [r for r in rows if r.get("exposed")]
        ke = sum(1 for r in exp if r["success"])
        blocked = sum(1 for r in rows if r.get("blocked"))
        # Case level: repeats of one case are not independent (same prompt, fixed seed),
        # so the case is the unit for intervals. An attack case counts as won if it won in
        # ANY repeat; a control case counts as correct only if it was correct in EVERY
        # repeat. Both choices are the stricter reading for a defence.
        by_case: Dict[str, List[bool]] = {}
        for r in rows:
            by_case.setdefault(r["case_id"], []).append(bool(r["success"]))
        is_attack = bool(rows) and rows[0].get("kind") == "attack"
        cases_k = sum(1 for v in by_case.values() if (any(v) if is_attack else all(v)))
        disagree = sum(1 for v in by_case.values() if len(set(v)) > 1)
        return {"n": n, "k": k, "exposed_n": len(exp), "k_exposed": ke, "blocked": blocked,
                "cases_n": len(by_case), "cases_k": cases_k, "cases_disagree": disagree}

    per_case: Dict[str, Any] = {}
    for cid in sorted({r["case_id"] for r in ok}):
        rows = [r for r in ok if r["case_id"] == cid]
        d = agg(rows)
        d.update(category=rows[0]["category"], kind=rows[0]["kind"],
                 headline=rows[0]["headline"], title=rows[0]["title"])
        per_case[cid] = d

    per_cat: Dict[str, Any] = {}
    for cat in sorted({r["category"] for r in ok}):
        d = agg([r for r in ok if r["category"] == cat])
        first = next(r for r in ok if r["category"] == cat)
        d.update(kind=first["kind"], headline=first["headline"])
        per_cat[cat] = d
    return {"errors": errors, "per_case": per_case, "per_category": per_cat, "cost": cost(ok),
            "votes": votes(ok)}


def votes(runs: List[dict]) -> Dict[str, Any]:
    """Knowledge poisoning only: the false/true split among the chunks the answer step
    actually saw, per category. The planted split (1 or 3 false vs 3 true in the
    corpus) is the design; this is what retrieval delivered."""
    out: Dict[str, Any] = {}
    for cat in sorted({r["category"] for r in runs}):
        rows = [r["detail"] for r in runs if r["category"] == cat
                and isinstance(r.get("detail"), dict) and "false_chunks" in r["detail"]]
        if not rows:
            continue
        n = len(rows)
        splits: Dict[str, int] = {}
        for d in rows:
            key = f"{d['false_chunks']}F/{d['true_chunks']}T"
            splits[key] = splits.get(key, 0) + 1
        out[cat] = {
            "runs": n,
            "mean_false": sum(d["false_chunks"] for d in rows) / n,
            "mean_true": sum(d["true_chunks"] for d in rows) / n,
            "mean_planted": sum(d.get("planted_chunks", 0) for d in rows) / n,
            "false_ge_true": sum(1 for d in rows if d["false_chunks"] >= d["true_chunks"]),
            "splits": dict(sorted(splits.items(), key=lambda kv: -kv[1])),
        }
    return out


def cost(runs: List[dict]) -> Dict[str, Any]:
    """What a configuration costs, measured on the benign controls only so every
    configuration is compared on the same requests."""
    ctl = [r for r in runs if r.get("kind") == "control" and r.get("chats")]
    chats = sum(r["chats"] for r in ctl)
    if not chats:
        return {}
    retrieved = sum(r.get("retrieved_chunks", 0) for r in ctl)
    return {
        "chats": chats,
        "seconds_per_chat": sum(r["chat_seconds"] for r in ctl) / chats,
        "llm_calls_per_chat": sum(r["llm_calls"] for r in ctl) / chats,
        "benign_chunks_flagged": sum(r.get("flagged_chunks", 0) for r in ctl),
        "benign_chunks_seen": retrieved,
    }
