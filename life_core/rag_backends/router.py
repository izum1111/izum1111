"""RAG backend router.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable

from .config import RAGConnectionConfig, _load_config, _json_dumps
from .mysql import MySQLBackend
from .embedding import EmbeddingService
from .milvus import MilvusBackend
from ..models import RAGEntry
from ..storage import JsonStore

logger = logging.getLogger(__name__)

class BackendRouter:
    """Route RAG operations to MySQL, Milvus, or caller fallback."""

    MIGRATION_VERSION = "rag-jsonl-import-v1"

    def __init__(
        self,
        store: JsonStore,
        runtime_get: Callable[[str, Any], Any],
        jsonl_entries: Callable[[str | None], list[RAGEntry]],
    ):
        self.store = store
        self.runtime_get = runtime_get
        self.jsonl_entries = jsonl_entries
        self.config = _load_config(runtime_get)
        self.mysql = MySQLBackend(
            self.config, Path(__file__).with_name("rag_schema.sql")
        )
        self.embedding = EmbeddingService(self.config)
        self.milvus = MilvusBackend(self.config)
        self._ready = False
        self._mysql_ready = False
        self._milvus_ready = False

    async def add_entry_async(self, entry: RAGEntry) -> bool:
        """Async wrapper around add_entry."""
        return await asyncio.to_thread(self.add_entry, entry)

    async def search_async(
        self,
        query: str = "",
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        limit: int = 6,
        scope: str = "world",
    ) -> list[RAGEntry]:
        """Async wrapper around search."""
        return await asyncio.to_thread(
            self.search, query=query, tags=tags, refs=refs, limit=limit, scope=scope
        )

    async def ensure_ready_async(self) -> bool:
        """Async wrapper around ensure_ready."""
        return await asyncio.to_thread(self.ensure_ready)

    def enabled(self) -> bool:
        """Return whether database RAG is enabled in runtime config."""
        self.config = _load_config(self.runtime_get)
        return bool(self.config.enabled)

    def ensure_ready(self) -> bool:
        """Initialize available backends.

        Returns:
            True when MySQL is ready. Milvus may still be unavailable.
        """
        if not self.enabled():
            return False
        self.mysql.config = self.config
        self.milvus.config = self.config
        try:
            self.mysql.ensure_schema()
            self._mysql_ready = self.mysql.available()
        except Exception as exc:
            logger.warning("[RAG] MySQL setup failed, JSONL fallback active: %s", exc)
            self._mysql_ready = False
        self._milvus_ready = (
            self._mysql_ready and self.embedding.available() and self.milvus.available()
        )
        if self._mysql_ready:
            self._migrate_jsonl_once()
        self._ready = True
        return self._mysql_ready

    def add_entry(self, entry: RAGEntry) -> bool:
        """Persist one entry to configured database/vector backends.

        Args:
            entry: Entry to persist.

        Returns:
            True when MySQL accepted the row.
        """
        if not self.ensure_ready():
            return False
        status = "pending"
        model = self.config.embedding_model
        try:
            self.mysql.add_entry(entry, embedding_status=status, embedding_model=model)
            if self._milvus_ready:
                try:
                    vector = self.embedding.embed(f"{entry.title}\n{entry.text}")
                    self.milvus.add_entry(entry, vector)
                    self.mysql.mark_embedding(entry.id, "embedded", model)
                except Exception as exc:
                    self.mysql.mark_embedding(entry.id, "failed", model)
                    logger.warning(
                        "[RAG] Vector write failed for %s: %s", entry.id, exc
                    )
            elif not self.embedding.available():
                self.mysql.mark_embedding(entry.id, "skipped", model)
            return True
        except Exception as exc:
            logger.warning("[RAG] MySQL write failed, JSONL fallback active: %s", exc)
            return False

    def entries(self, scope: str | None = "world") -> list[RAGEntry]:
        """Load entries from the active database backend."""
        if not self.ensure_ready():
            return []
        return self.mysql.entries(scope=scope)

    def search(
        self,
        query: str = "",
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        limit: int = 6,
        scope: str = "world",
    ) -> list[RAGEntry]:
        """Search using Milvus first, then MySQL keyword search."""
        if not self.ensure_ready():
            return []
        tags = tags or []
        refs = refs or {}
        if query and self._milvus_ready:
            try:
                vector = self.embedding.embed(query)
                pairs = self.milvus.search(scope, vector, limit=max(limit * 3, limit))
                by_id = self.mysql.get_entries_by_ids(
                    [entry_id for entry_id, _ in pairs]
                )
                scored = []
                for entry_id, score in pairs:
                    entry = by_id.get(entry_id)
                    if not entry:
                        continue
                    boost = entry.importance * 0.2
                    if tags:
                        boost += len(set(tags) & set(entry.tags)) * 0.08
                    for key, value in refs.items():
                        if entry.refs.get(key) == value:
                            boost += 0.12
                    scored.append((score + boost, entry))
                if scored:
                    scored.sort(key=lambda item: item[0], reverse=True)
                    return [entry for _, entry in scored[:limit]]
            except Exception as exc:
                logger.warning("[RAG] Milvus search failed, using MySQL: %s", exc)
        return self.mysql.search(
            query=query, tags=tags, refs=refs, limit=limit, scope=scope
        )

    def status(self) -> dict[str, Any]:
        """Return backend status for diagnostics."""
        enabled = self.enabled()
        if enabled:
            self.ensure_ready()
        return {
            "enabled": enabled,
            "backend": "mysql+milvus"
            if self._mysql_ready and self._milvus_ready
            else "mysql"
            if self._mysql_ready
            else "jsonl",
            "mysql_available": self._mysql_ready,
            "milvus_available": self._milvus_ready,
            "embedding_provider": self.config.embedding_provider,
            "embedding_model": self.config.embedding_model,
            "mysql_dependency": pymysql is not None,
            "milvus_dependency": Collection is not None,
        }

    def backfill_failed_embeddings(self, batch_size: int = 25) -> dict[str, Any]:
        """Retry embedding for entries that previously failed.

        Args:
            batch_size: Maximum number of entries to retry in one call.

        Returns:
            Status dictionary.
        """
        if not self.ensure_ready():
            return {"ok": False, "error": "backends not ready"}
        if not self._milvus_ready:
            return {"ok": False, "error": "milvus not ready"}
        failed_rows = self.mysql.get_failed_embedding_entries(limit=batch_size)
        if not failed_rows:
            return {"ok": True, "retried": 0, "succeeded": 0}
        entries = [self.mysql._entry_from_row(row) for row in failed_rows]
        texts = [f"{entry.title}\n{entry.text}" for entry in entries]
        vectors = self.embedding.embed_batch(texts, batch_size=len(entries))
        succeeded = 0
        for entry, vector in zip(entries, vectors):
            try:
                self.milvus.add_entry(entry, vector)
                self.mysql.mark_embedding(
                    entry.id, "embedded", self.config.embedding_model
                )
                succeeded += 1
            except Exception as exc:
                logger.warning(
                    "[RAG] Backfill vector write failed for %s: %s", entry.id, exc
                )
        return {"ok": True, "retried": len(entries), "succeeded": succeeded}

    def _migrate_jsonl_once(self) -> None:
        if self.mysql.has_migration(self.MIGRATION_VERSION):
            return
        entries = list(self.jsonl_entries(None))
        if not entries:
            self.mysql.mark_migration(self.MIGRATION_VERSION, ["no entries to import"])
            return
        self.mysql.batch_add_entries(
            entries,
            embedding_status="pending",
            embedding_model=self.config.embedding_model,
        )
        imported = len(entries)
        if self._milvus_ready:
            texts = [f"{entry.title}\n{entry.text}" for entry in entries]
            try:
                vectors = self.embedding.embed_batch(texts)
                for entry, vector in zip(entries, vectors):
                    try:
                        self.milvus.add_entry(entry, vector)
                        self.mysql.mark_embedding(
                            entry.id, "embedded", self.config.embedding_model
                        )
                    except Exception as exc:
                        self.mysql.mark_embedding(
                            entry.id, "failed", self.config.embedding_model
                        )
                        logger.warning(
                            "[RAG] Migration vector write failed for %s: %s",
                            entry.id,
                            exc,
                        )
            except Exception as exc:
                logger.warning(
                    "[RAG] Batch embedding failed during migration: %s", exc
                )
                for entry in entries:
                    self.mysql.mark_embedding(
                        entry.id, "failed", self.config.embedding_model
                    )
        self.mysql.mark_migration(
            self.MIGRATION_VERSION,
            [f"imported {imported} jsonl rag entries"],
        )

