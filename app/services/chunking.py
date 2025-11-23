from __future__ import annotations
from typing import List, Callable
import re
import numpy as np

def split_sentences(text: str) -> List[str]:
    text = text.strip()
    if not text:
        return []
    # Simple sentence splitter; good enough for most English prose
    return re.split(r"(?<=[.!?])\s+", text)

def chunk_fixed(text: str, chunk_size: int = 1000, overlap: int = 200) -> List[str]:
 
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be >= 0 and < chunk_size")

    chunks: List[str] = []
    n = len(text)
    start = 0
    while start < n:
        end = min(start + chunk_size, n)
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == n:
            break
        start = end - overlap
    return chunks

def _normalize(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v if n == 0.0 else (v / n)

def chunk_semantic(
    text: str,
    embed_fn: Callable[[List[str]], List[np.ndarray]],
    target_chars: int = 1000,
    min_sim: float = 0.6,
) -> List[str]:
  
    sents = [s for s in split_sentences(text) if s.strip()]
    if not sents:
        return []

    sent_vecs = [_normalize(v) for v in embed_fn(sents)]
    chunks: List[str] = []
    buf_sents: List[str] = []
    buf_vecs: List[np.ndarray] = []
    buf_len = 0

    for s, v in zip(sents, sent_vecs):
        if buf_vecs:
            mean_vec = _normalize(np.mean(np.stack(buf_vecs, axis=0), axis=0))
            sim = float(np.dot(mean_vec, v))  # cosine (vectors are normalized)
        else:
            sim = 1.0

        should_break = (buf_sents and sim < min_sim) or (buf_len + len(s) + 1 > target_chars)
        if should_break:
            chunks.append(" ".join(buf_sents))
            buf_sents, buf_vecs, buf_len = [], [], 0

        buf_sents.append(s)
        buf_vecs.append(v)
        buf_len += len(s) + 1

    if buf_sents:
        chunks.append(" ".join(buf_sents))
    return chunks