"""Embedding-based Fact Graph for discovering semantic relations between user facts.

Uses ChromaDB with cosine similarity to find related facts. High threshold
(0.85) ensures only genuinely related facts are linked — the desktop pet
should occasionally make insightful connections, not constantly cross-reference
everything the user has ever said.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import chromadb

if TYPE_CHECKING:
    from agent_runtime.memory.models import Fact

logger = logging.getLogger(__name__)

# Cosine similarity threshold — only facts above this are considered related.
# ChromaDB cosine distance = 1 - cosine_similarity, so threshold on distance
# is 1 - 0.85 = 0.15.
SIMILARITY_THRESHOLD = 0.85
_DISTANCE_THRESHOLD = 1.0 - SIMILARITY_THRESHOLD


class FactGraphRepository:
    """Manages a ChromaDB collection of fact embeddings for relation discovery."""

    def __init__(
        self,
        chroma_client: chromadb.ClientAPI,
        embedding_provider,
        collection_name: str = "awa_fact_graph",
    ) -> None:
        self.embedding_provider = embedding_provider
        self.collection = chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def index_fact(self, fact: "Fact") -> None:
        """Embed and upsert a fact into the graph collection."""
        text = f"{fact.fact_key}: {fact.fact_value}"
        try:
            embedding = self.embedding_provider.embed_query(text)
        except Exception:
            logger.debug("Failed to embed fact %s", fact.fact_key)
            return
        self.collection.upsert(
            ids=[_fact_id(fact.session_id, fact.fact_key)],
            documents=[text],
            embeddings=[embedding],
            metadatas=[{
                "session_id": fact.session_id,
                "fact_key": fact.fact_key,
                "fact_value": fact.fact_value,
            }],
        )

    def find_related(self, fact: "Fact", limit: int = 3) -> list[dict]:
        """Find facts semantically related to *fact* above the similarity threshold."""
        text = f"{fact.fact_key}: {fact.fact_value}"
        try:
            embedding = self.embedding_provider.embed_query(text)
        except Exception:
            return []

        try:
            results = self.collection.query(
                query_embeddings=[embedding],
                n_results=limit + 1,
                where={"session_id": fact.session_id},
                include=["metadatas", "distances"],
            )
        except Exception:
            return []

        if not results or not results["ids"] or not results["ids"][0]:
            return []

        self_id = _fact_id(fact.session_id, fact.fact_key)
        related: list[dict] = []

        for i, doc_id in enumerate(results["ids"][0]):
            if doc_id == self_id:
                continue
            distance = results["distances"][0][i]
            if distance > _DISTANCE_THRESHOLD:
                continue
            meta = results["metadatas"][0][i]
            related.append({
                "fact_key": meta["fact_key"],
                "fact_value": meta["fact_value"],
                "similarity": round(1.0 - distance, 3),
            })

        return related[:limit]

    def find_related_by_query(self, session_id: str, query: str, limit: int = 3) -> list[dict]:
        """Find facts semantically related to a free-text query."""
        try:
            embedding = self.embedding_provider.embed_query(query)
        except Exception:
            return []

        try:
            results = self.collection.query(
                query_embeddings=[embedding],
                n_results=limit,
                where={"session_id": session_id},
                include=["metadatas", "distances"],
            )
        except Exception:
            return []

        if not results or not results["ids"] or not results["ids"][0]:
            return []

        related: list[dict] = []
        for i, doc_id in enumerate(results["ids"][0]):
            distance = results["distances"][0][i]
            if distance > _DISTANCE_THRESHOLD:
                continue
            meta = results["metadatas"][0][i]
            related.append({
                "fact_key": meta["fact_key"],
                "fact_value": meta["fact_value"],
                "similarity": round(1.0 - distance, 3),
            })

        return related


def _fact_id(session_id: str, fact_key: str) -> str:
    return f"fact-{session_id}-{fact_key}"
