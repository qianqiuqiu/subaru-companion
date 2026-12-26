from __future__ import annotations

from pathlib import Path

import chromadb


def _chunk_text(text: str) -> list[str]:
    chunks = [chunk.strip() for chunk in text.split("\n\n") if chunk.strip()]
    if not chunks:
        return []
    return [chunk[:800] for chunk in chunks]


class ChromaLoreVectorStoreProvider:
    def __init__(
        self,
        *,
        knowledge_base_path: str,
        persist_directory: str,
        embedding_provider,
        memory_repository,
        lore_manifest: list[str],
        collection_name: str = "awa_subaru_lore",
    ) -> None:
        self.knowledge_base_path = Path(knowledge_base_path)
        self.embedding_provider = embedding_provider
        self.memory_repository = memory_repository
        self.lore_manifest = lore_manifest
        self.client = chromadb.PersistentClient(path=persist_directory)
        self.collection = self.client.get_or_create_collection(name=collection_name)

    def retrieve(self, *, query: str, limit: int = 4) -> list[dict]:
        if not query.strip():
            return []

        try:
            self._ensure_index()
            query_embedding = self.embedding_provider.embed_query(query)
            if not query_embedding:
                return []
            result = self.collection.query(query_embeddings=[query_embedding], n_results=limit)
        except Exception:
            # Dimension mismatch can surface either while indexing new lore
            # chunks or while querying an existing collection. In both cases,
            # rebuild from scratch using the current embedding provider.
            self._rebuild_index()
            query_embedding = self.embedding_provider.embed_query(query)
            if not query_embedding:
                return []
            result = self.collection.query(query_embeddings=[query_embedding], n_results=limit)

        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        return [
            {
                "content": document,
                "source_path": metadata.get("source_path") if metadata else None,
            }
            for document, metadata in zip(documents, metadatas, strict=False)
            if document
        ]

    def _ensure_index(self) -> None:
        for manifest_entry in self.lore_manifest:
            source_path = (self.knowledge_base_path.parent / manifest_entry).resolve()
            if self.memory_repository.is_lore_indexed(str(source_path)):
                continue

            if not source_path.exists():
                continue

            chunks = _chunk_text(source_path.read_text(encoding="utf-8"))
            if not chunks:
                self.memory_repository.mark_lore_indexed(str(source_path))
                continue

            embeddings = self.embedding_provider.embed_documents(chunks)
            ids = [f"{source_path.name}-{index}" for index in range(len(chunks))]
            metadatas = [
                {
                    "source_path": str(source_path),
                    "chunk_index": index,
                }
                for index in range(len(chunks))
            ]
            self.collection.upsert(
                ids=ids,
                documents=chunks,
                embeddings=embeddings,
                metadatas=metadatas,
            )
            self.memory_repository.mark_lore_indexed(str(source_path))

    def _rebuild_index(self) -> None:
        """Drop and re-create the collection, then re-index all lore files."""
        self.client.delete_collection(name=self.collection.name)
        self.collection = self.client.get_or_create_collection(name=self.collection.name)
        for manifest_entry in self.lore_manifest:
            source_path = (self.knowledge_base_path.parent / manifest_entry).resolve()
            self.memory_repository.clear_lore_indexed(str(source_path))
        self._ensure_index()
