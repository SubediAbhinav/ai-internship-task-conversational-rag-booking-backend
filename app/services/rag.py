from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from app.services.deps import embedder, qdrant_store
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


def _build_context_from_chunks(
    chunks: List[RetrievedChunk],
    max_chars: int = 4000,
) -> str:
    
    parts: List[str] = []
    total = 0

    for c in chunks:
        header = f"[Document {c.doc_id} | {c.filename} | Chunk {c.chunk_index} | Score {c.score:.3f}]\n"
        body = c.text.strip()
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
    )