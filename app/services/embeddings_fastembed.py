from __future__ import annotations
from typing import List, Optional
import os
import numpy as np

DEFAULT_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")  # 384-dim

class FastEmbedder:

    def __init__(self, model_name: Optional[str] = None) -> None:
        from fastembed import TextEmbedding
        self.model_name = model_name or DEFAULT_MODEL
        self.model = TextEmbedding(model_name=self.model_name)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [vec.tolist() for vec in self.model.embed(texts)]

    def embed_query(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]

    def embed_np(self, texts: List[str]) -> List[np.ndarray]:
        return [np.asarray(vec, dtype="float32") for vec in self.model.embed(texts)]

    def dim(self) -> int:
        vec = next(self.model.embed(["__dim_probe__"]))
        return len(vec)