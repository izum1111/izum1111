"""Milvus vector backend for RAG.
"""

from __future__ import annotations

import logging
import re
from typing import Any

try:
    from pymilvus import (
        Collection,
        CollectionSchema,
        DataType,
        FieldSchema,
        connections,
        utility,
    )
except ImportError:  # pragma: no cover - optional dependency
    Collection = None
    CollectionSchema = None
    DataType = None
    FieldSchema = None
    connections = None
    utility = None

from .config import RAGConnectionConfig
from ..models import RAGEntry

logger = logging.getLogger(__name__)

class MilvusBackend:
    """Milvus vector backend with one collection per RAG scope."""

    INDEX_PARAMS = {
        "index_type": "IVF_FLAT",
        "metric_type": "COSINE",
        "params": {"nlist": 128},
    }
    SEARCH_PARAMS = {"metric_type": "COSINE", "params": {"nprobe": 10}}

    def __init__(self, config: RAGConnectionConfig):
        self.config = config
        self.alias = "phrolova_rag"
        self._connected = False
        self._loaded_collections: set[str] = set()

    def available(self) -> bool:
        """Return whether Milvus is reachable."""
        if Collection is None or connections is None or utility is None:
            return False
        try:
            self._connect()
            utility.get_server_version(using=self.alias)
            return True
        except Exception as exc:
            logger.warning("[RAG] Milvus unavailable, MySQL search fallback: %s", exc)
            self._connected = False
            return False

    MILVUS_ID_PATTERN = re.compile(r"^[a-f0-9_-]+$")

    @staticmethod
    def _sanitize_id(entry_id: str) -> str:
        safe = re.sub(r"[^a-f0-9_-]", "", str(entry_id or ""))
        if safe != str(entry_id or ""):
            logger.warning("[Milvus] Unsafe entry id was sanitized")
        return safe

    def add_entry(self, entry: RAGEntry, vector: list[float]) -> None:
        """Insert or update one entry vector.

        Args:
            entry: Entry metadata.
            vector: Embedding vector.
        """
        collection = self._collection(entry.scope, dim=len(vector))
        if collection.num_entities:
            try:
                collection.delete(f'id in ["{self._sanitize_id(entry.id)}"]')
            except Exception:
                pass
        collection.insert(
            [
                [entry.id],
                [vector],
                [entry.date],
                [entry.kind],
                [float(entry.importance)],
                [entry.scope],
            ]
        )

    def delete_by_id(self, entry_id: str, scope: str = "world") -> None:
        """Delete one entry's vector from Milvus.

        Args:
            entry_id: Entry id to remove.
            scope: Isolation scope.
        """
        try:
            self._connect()
            if utility is not None and utility.has_collection(
                self._collection_name(scope), using=self.alias
            ):
                collection = self._collection(scope)
                if collection.num_entities:
                    collection.delete(f'id in ["{self._sanitize_id(entry_id)}"]')
        except Exception:
            pass

    def search(
        self, scope: str, vector: list[float], limit: int = 6
    ) -> list[tuple[str, float]]:
        """Search a scope-specific collection.

        Args:
            scope: Isolation scope.
            vector: Query vector.
            limit: Maximum result count.

        Returns:
            ``(entry_id, score)`` pairs.
        """
        if utility is not None and not utility.has_collection(
            self._collection_name(scope), using=self.alias
        ):
            return []
        collection = self._collection(scope)
        if collection.num_entities <= 0:
            return []
        self._ensure_loaded(collection)
        results = collection.search(
            data=[vector],
            anns_field="embedding",
            param=self.SEARCH_PARAMS,
            limit=limit,
            output_fields=["id"],
        )
        pairs = []
        for hit in results[0]:
            entity = getattr(hit, "entity", None)
            entry_id = getattr(hit, "id", "") or (
                entity.get("id") if entity is not None else ""
            )
            score = float(getattr(hit, "score", 0.0) or 0.0)
            if entry_id:
                pairs.append((str(entry_id), score))
        return pairs

    def _ensure_loaded(self, collection) -> None:
        """Load a collection into memory once per lifecycle.

        Args:
            collection: Milvus collection to load.
        """
        if collection.name not in self._loaded_collections:
            collection.load()
            self._loaded_collections.add(collection.name)

    def _connect(self) -> None:
        if self._connected:
            return
        if connections is None:
            raise RuntimeError("pymilvus is not installed")
        kwargs = {
            "alias": self.alias,
            "host": self.config.milvus_host,
            "port": str(self.config.milvus_port),
        }
        if self.config.milvus_user:
            kwargs["user"] = self.config.milvus_user
        if self.config.milvus_password:
            kwargs["password"] = self.config.milvus_password
        connections.connect(**kwargs)
        self._connected = True

    def _collection(self, scope: str, dim: int | None = None):
        self._connect()
        name = self._collection_name(scope)
        if not utility.has_collection(name, using=self.alias):
            vector_dim = dim or self.config.embedding_dim
            fields = [
                FieldSchema(
                    name="id",
                    dtype=DataType.VARCHAR,
                    max_length=32,
                    is_primary=True,
                ),
                FieldSchema(
                    name="embedding",
                    dtype=DataType.FLOAT_VECTOR,
                    dim=vector_dim,
                ),
                FieldSchema(name="date", dtype=DataType.VARCHAR, max_length=10),
                FieldSchema(name="kind", dtype=DataType.VARCHAR, max_length=64),
                FieldSchema(name="importance", dtype=DataType.FLOAT),
                FieldSchema(name="scope", dtype=DataType.VARCHAR, max_length=64),
            ]
            schema = CollectionSchema(fields=fields, description="phrolova RAG memory")
            collection = Collection(name=name, schema=schema, using=self.alias)
            collection.create_index("embedding", self.INDEX_PARAMS)
        else:
            collection = Collection(name=name, using=self.alias)
        return collection

    @staticmethod
    def _collection_name(scope: str) -> str:
        if scope == "world" or not scope:
            return "phrolova_world"
        safe = re.sub(r"[^A-Za-z0-9_]+", "_", scope.replace(":", "_")).strip("_")
        return f"phrolova_{safe or 'world'}"

    def recreate_collection(self, scope: str, dim: int) -> None:
        """Drop and recreate a collection with a new dimension.

        Args:
            scope: Isolation scope.
            dim: New vector dimension.
        """
        self._connect()
        name = self._collection_name(scope)
        if utility.has_collection(name, using=self.alias):
            utility.drop_collection(name, using=self.alias)
        self._loaded_collections.discard(name)
        self._collection(scope, dim=dim)

    def ensure_collection_dim(self, scope: str, expected_dim: int) -> bool:
        """Check collection dimension and rebuild if mismatched.

        Args:
            scope: Isolation scope.
            expected_dim: Expected vector dimension.

        Returns:
            True if the dimension matches or no adjustment was needed.
        """
        self._connect()
        name = self._collection_name(scope)
        if not utility.has_collection(name, using=self.alias):
            return True
        collection = Collection(name=name, using=self.alias)
        for field in collection.schema.fields:
            if field.name == "embedding":
                if field.params.get("dim") != expected_dim:
                    self.recreate_collection(scope, expected_dim)
                    return False
        return True


