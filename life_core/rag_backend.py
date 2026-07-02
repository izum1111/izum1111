"""Compatibility layer. Prefer ``life_core.rag_backends``.
"""

from .rag_backends.config import (
    RAGConnectionConfig, ENV_VAR_MAP, _as_int, _json_dumps, _load_config,
)
from .rag_backends.mysql import MySQLBackend
from .rag_backends.embedding import EmbeddingService
from .rag_backends.milvus import MilvusBackend
from .rag_backends.router import BackendRouter

__all__ = [
    "RAGConnectionConfig", "ENV_VAR_MAP", "_load_config",
    "MySQLBackend", "EmbeddingService", "MilvusBackend", "BackendRouter",
]
