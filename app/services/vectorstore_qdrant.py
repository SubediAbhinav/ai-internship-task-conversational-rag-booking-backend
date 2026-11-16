# app/services/vectorstore_qdrant.py
from __future__ import annotations

from typing import Any, Dict, List, Optional
import uuid

from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
)


class QdrantStore:

    def __init__(self, client: QdrantClient, collection: str, dim: int) -> None:
        self.client = client
        self.collection = collection
        self.dim = dim
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        try:
            # Will succeed if collection exists
            self.client.get_collection(self.collection)
        except Exception:
            # Create with the right vector size and cosine distance
            self.client.recreate_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(size=self.dim, distance=Distance.COSINE),
            )

    def upsert_chunks(
        self,
        doc_id: str,
        chunks: List[str],
        vectors: List[List[float]],
        filename: str,
        owner: Optional[str] = None,
    ) -> None:
        extra = {"owner": owner} if owner is not None else {}
        points = [
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vec,
                payload={
                    "doc_id": doc_id,
                    "chunk_index": idx,
                    "text": text,
                    "filename": filename,
                    **extra,
                },
            )
            for idx, (text, vec) in enumerate(zip(chunks, vectors))
        ]
        self.client.upsert(collection_name=self.collection, points=points)

    def query(
        self,
        query_vec: List[float],
        top_k: int = 5,
        doc_id: Optional[str] = None,
        owner: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
    
        conditions = []
        if doc_id is not None:
            conditions.append(FieldCondition(key="doc_id", match=MatchValue(value=str(doc_id))))
        if owner is not None:
            conditions.append(FieldCondition(key="owner", match=MatchValue(value=owner)))
        search_filter: Optional[Filter] = Filter(must=conditions) if conditions else None

        res = self.client.search(
            collection_name=self.collection,
            query_vector=query_vec,
            limit=top_k,
            with_payload=True,
            query_filter=search_filter,
        )
        return [
            {
                "score": r.score,
                "text": (r.payload or {}).get("text"),
                "doc_id": (r.payload or {}).get("doc_id"),
                "chunk_index": (r.payload or {}).get("chunk_index"),
                "filename": (r.payload or {}).get("filename"),
            }
            for r in res
        ]