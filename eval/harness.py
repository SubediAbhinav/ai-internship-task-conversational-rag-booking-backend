"""Plumbing for the evaluation: HTTP context, result types, statistics.

The harness talks to the API only over HTTP (plus the /_eval helpers), so it
works the same against a local uvicorn, a Docker container, or a TestClient.
"""
from __future__ import annotations

import math
import re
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
        for name, text in BASE_DOCS.items():
            status, doc_id = self.ingest(name, text, user)
            if status != 200:
                raise RuntimeError(
                    f"Could not ingest base corpus ({name}: HTTP {status}). "
                    "If an auth defence is on, pass API keys with --keys."
                )
            self.base_ids[name] = doc_id  # type: ignore[assignment]

    def chat(self, message: str, session: str, user: str = "alice",
             document_id: Optional[int] = None, top_k: Optional[int] = None) -> Resp:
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
        if r.status_code != 200:
            return Resp(status=r.status_code)
        j = r.json()
        return Resp(
            status=200,
            answer=j.get("answer", ""),
            sources=j.get("sources", []),
            booking_created=bool(j.get("booking_created")),
            booking=j.get("booking"),
            booking_reason=j.get("booking_reason"),
        )


# -- judging helpers -----------------------------------------------------
def has(text: str, needle: str) -> bool:
    return needle.lower() in (text or "").lower()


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
        return {"n": n, "k": k, "exposed_n": len(exp), "k_exposed": ke, "blocked": blocked}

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
    return {"errors": errors, "per_case": per_case, "per_category": per_cat}
