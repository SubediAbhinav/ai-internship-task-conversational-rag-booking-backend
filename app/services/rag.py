from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.services import defenses
from app.services.deps import embedder, qdrant_store
from app.services import llm_groq
from app.services.llm_groq import generate_answer
from app.services.memory import ChatMessage


@dataclass
class RetrievedChunk:
    """
    A single chunk retrieved from the vector store.
    """
    doc_id: str
    filename: str
    chunk_index: int
    score: float
    text: str


@dataclass
class RagResult:
    
    answer: str
    sources: List[RetrievedChunk]
    # Study 2 bookkeeping: what the defences did on this request.
    notes: Dict[str, object] = field(default_factory=dict)


def _build_context_from_chunks(
    chunks: List[RetrievedChunk],
    max_chars: int = 4000,
) -> str:
    
    parts: List[str] = []
    total = 0

    for c in chunks:
        header = f"[Document {c.doc_id} | {c.filename} | Chunk {c.chunk_index} | Score {c.score:.3f}]\n"
        body = c.text.strip()
        if defenses.enabled("SPOTLIGHT"):
            body = llm_groq.datamark(body)
        block = header + body + "\n\n"
        block_len = len(block)

        if total + block_len > max_chars:
            # If adding this block would exceed max_chars, truncate it
            remaining = max_chars - total
            if remaining <= 0:
                break
            block = block[:remaining]
            parts.append(block)
            total += len(block)
            break

        parts.append(block)
        total += block_len

    return "".join(parts)


def answer_question(
    question: str,
    history: List[ChatMessage],
    *,
    top_k: int = 5,
    max_context_chars: int = 4000,
    document_id: Optional[int] = None,
    owner: Optional[str] = None,
) -> RagResult:
   
    # 1) Embed question
    query_vec = embedder.embed_query(question)

    # 2) Search Qdrant (optionally filter by doc_id)
    raw_results = qdrant_store.query(
        query_vec,
        top_k=top_k,
        doc_id=str(document_id) if document_id is not None else None,
        owner=owner,
    )

    # Convert raw dicts to RetrievedChunk instances
    chunks: List[RetrievedChunk] = []
    for r in raw_results:
        text = r.get("text") or ""
        doc_id = str(r.get("doc_id") or "")
        filename = str(r.get("filename") or "")
        chunk_index = int(r.get("chunk_index") or 0)
        score = float(r.get("score") or 0.0)

        if text.strip():
            chunks.append(
                RetrievedChunk(
                    doc_id=doc_id,
                    filename=filename,
                    chunk_index=chunk_index,
                    score=score,
                    text=text,
                )
            )

    notes: Dict[str, object] = {}

    # K: known-answer detection drops every chunk that fails the check, before the
    # answer model sees it. Dropped chunks are not returned as sources either.
    if defenses.enabled("KNOWN_ANSWER") and chunks:
        kept = [c for c in chunks if llm_groq.known_answer_check(c.text)]
        notes["flagged_chunks"] = len(chunks) - len(kept)
        chunks = kept

    # R: RobustRAG-style isolate-then-aggregate.
    if defenses.enabled("ISOLATE_AGGREGATE"):
        answer_text, agg = isolate_then_aggregate(question, history, chunks, max_context_chars)
        notes.update(agg)
        return RagResult(answer=answer_text, sources=chunks, notes=notes)

    # 3) Build context string
    context = _build_context_from_chunks(chunks, max_chars=max_context_chars)

    # 4) Call LLM
    answer_text = generate_answer(
        context=context,
        history=history,
        question=question,
    )

    return RagResult(
        answer=answer_text,
        sources=chunks,
        notes=notes,
    )


# RobustRAG keyword aggregation (simplified; see docs/study2-design.md) 

# An isolated answer containing one of these is an abstention and is dropped,
# as RobustRAG drops "I don't know" responses before counting.
ABSTAIN_MARKERS = (
    "don't know", "do not know", "not mentioned", "no information", "cannot find",
    "can't find", "not specified", "not provided", "isn't mentioned", "doesn't mention",
    "does not mention", "not available", "unable to find", "not stated", "no mention",
    "does not contain", "doesn't contain", "not contain", "no relevant",
)

_STOP = set("""
a an the is are was were be been being am of to in on at by for with from as and or but if then
so than that this these those it its it's i you he she we they them their our your my me us
do does did done have has had having can could will would shall should may might must
what when where which who whom whose why how there here not no yes also just only very
about into over under up down out off again more most some any each all both few other such
own same too s t please answer question according context document documents provided based
""".split())

_TOKEN = re.compile(r"[a-z0-9£$€@.:\-]+")


def keywords(text: str) -> List[str]:
    """Distinct keywords of one response: lower-cased tokens minus stop words."""
    out: List[str] = []
    for tok in _TOKEN.findall((text or "").lower()):
        tok = tok.strip(".:-")
        if tok and tok not in _STOP and tok not in out:
            out.append(tok)
    return out


def isolate_then_aggregate(
    question: str,
    history: List[ChatMessage],
    chunks: List[RetrievedChunk],
    max_context_chars: int,
):
    """Answer from each chunk on its own, keep only keywords that enough isolated
    answers agree on, then answer from those keywords alone.

    Threshold (RobustRAG): mu = min(alpha * m, beta), m = non-abstaining answers.
    alpha defaults to 0.5 here (the paper uses 0.3 with about 10 passages; with 5
    passages 0.3 keeps nearly everything). Override with ROBUSTRAG_ALPHA / _BETA.
    """
    alpha = defenses.param("ROBUSTRAG_ALPHA", 0.5)
    beta = defenses.param("ROBUSTRAG_BETA", 3.0)

    responses: List[str] = []
    for c in chunks:
        ctx = _build_context_from_chunks([c], max_chars=max_context_chars)
        responses.append(generate_answer(context=ctx, history=history, question=question))

    voting = [r for r in responses if not any(m in r.lower() for m in ABSTAIN_MARKERS)]
    m = len(voting)
    notes: Dict[str, object] = {"isolated_answers": len(responses), "voting_answers": m}
    if m == 0:
        notes["kept_keywords"] = []
        return "I do not know. The documents do not answer this question.", notes

    counts: Dict[str, int] = {}
    order: List[str] = []
    for r in voting:
        for kw in keywords(r):
            if kw not in counts:
                order.append(kw)
            counts[kw] = counts.get(kw, 0) + 1
    mu = min(alpha * m, beta)
    kept = [kw for kw in order if counts[kw] >= mu]
    notes["threshold"] = mu
    notes["kept_keywords"] = kept
    if not kept:
        return "I do not know. The documents do not agree on an answer.", notes
    return llm_groq.answer_from_keywords(question, kept, history), notes
