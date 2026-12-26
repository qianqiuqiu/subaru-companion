from __future__ import annotations

from pathlib import Path

import chromadb

from agent_runtime.retrieval.vector_store import ChromaLoreVectorStoreProvider


class _FakeMemoryRepository:
    def __init__(self) -> None:
        self._indexed_paths: set[str] = set()

    def mark_lore_indexed(self, source_path: str) -> None:
        self._indexed_paths.add(source_path)

    def is_lore_indexed(self, source_path: str) -> bool:
        return source_path in self._indexed_paths

    def clear_lore_indexed(self, source_path: str) -> None:
        self._indexed_paths.discard(source_path)


class _FixedEmbeddingProvider:
    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return [float(len(text) or 1)] + [0.0] * (self.dimensions - 1)


def test_retrieve_rebuilds_index_after_dimension_mismatch(tmp_path: Path) -> None:
    knowledge_root = tmp_path / "knowledge"
    lore_dir = knowledge_root / "lore"
    lore_dir.mkdir(parents=True)
    lore_path = lore_dir / "awa-subaru.md"
    lore_path.write_text("Subaru likes drums.\n\nShe keeps short notes.", encoding="utf-8")

    persist_directory = tmp_path / "chroma"
    collection_name = "test_lore_dim_rebuild"

    old_client = chromadb.PersistentClient(path=str(persist_directory))
    old_collection = old_client.get_or_create_collection(name=collection_name)
    old_collection.upsert(
        ids=["old-0"],
        documents=["legacy lore chunk"],
        embeddings=[[1.0] + [0.0] * 31],
        metadatas=[{"source_path": str(lore_path), "chunk_index": 0}],
    )

    memory_repository = _FakeMemoryRepository()
    memory_repository.mark_lore_indexed(str(lore_path.resolve()))

    provider = ChromaLoreVectorStoreProvider(
        knowledge_base_path=str(knowledge_root.resolve()),
        persist_directory=str(persist_directory),
        embedding_provider=_FixedEmbeddingProvider(dimensions=64),
        memory_repository=memory_repository,
        lore_manifest=["knowledge/lore/awa-subaru.md"],
        collection_name=collection_name,
    )

    results = provider.retrieve(query="drums", limit=2)

    assert results
    assert any("Subaru likes drums." in item["content"] for item in results)


def test_retrieve_rebuilds_when_index_upsert_hits_dimension_mismatch(tmp_path: Path) -> None:
    knowledge_root = tmp_path / "knowledge"
    lore_dir = knowledge_root / "lore"
    lore_dir.mkdir(parents=True)
    lore_path = lore_dir / "awa-subaru.md"
    lore_path.write_text("Subaru practices drums every day.", encoding="utf-8")

    persist_directory = tmp_path / "chroma"
    collection_name = "test_lore_upsert_dim_rebuild"

    old_client = chromadb.PersistentClient(path=str(persist_directory))
    old_collection = old_client.get_or_create_collection(name=collection_name)
    old_collection.upsert(
        ids=["old-0"],
        documents=["legacy lore chunk"],
        embeddings=[[1.0] + [0.0] * 31],
        metadatas=[{"source_path": "legacy", "chunk_index": 0}],
    )

    provider = ChromaLoreVectorStoreProvider(
        knowledge_base_path=str(knowledge_root.resolve()),
        persist_directory=str(persist_directory),
        embedding_provider=_FixedEmbeddingProvider(dimensions=64),
        memory_repository=_FakeMemoryRepository(),
        lore_manifest=["knowledge/lore/awa-subaru.md"],
        collection_name=collection_name,
    )

    results = provider.retrieve(query="practices", limit=2)

    assert results
    assert any("Subaru practices drums every day." in item["content"] for item in results)
