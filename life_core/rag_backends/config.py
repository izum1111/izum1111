"""RAG backend configuration.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Callable

ENV_VAR_MAP = {
    "mysql_host": "PHROLOVA_MYSQL_HOST",
    "mysql_port": "PHROLOVA_MYSQL_PORT",
    "mysql_user": "PHROLOVA_MYSQL_USER",
    "mysql_password": "PHROLOVA_MYSQL_PASSWORD",
    "mysql_database": "PHROLOVA_MYSQL_DATABASE",
    "milvus_host": "PHROLOVA_MILVUS_HOST",
    "milvus_port": "PHROLOVA_MILVUS_PORT",
    "milvus_user": "PHROLOVA_MILVUS_USER",
    "milvus_password": "PHROLOVA_MILVUS_PASSWORD",
    "embedding_provider": "PHROLOVA_EMBEDDING_PROVIDER",
    "embedding_model": "PHROLOVA_EMBEDDING_MODEL",
    "embedding_base_url": "PHROLOVA_EMBEDDING_BASE_URL",
    "embedding_api_key_env": "PHROLOVA_EMBEDDING_API_KEY_ENV",
    "embedding_dim": "PHROLOVA_EMBEDDING_DIM",
}


@dataclass
class RAGConnectionConfig:
    """Resolved RAG backend configuration.

    Args:
        enabled: Whether database RAG is enabled.
        mysql_host: MySQL host.
        mysql_port: MySQL port.
        mysql_user: MySQL user name.
        mysql_password: MySQL password.
        mysql_database: MySQL database name.
        milvus_host: Milvus host.
        milvus_port: Milvus port.
        milvus_user: Milvus user name, optional.
        milvus_password: Milvus password, optional.
        embedding_provider: Embedding provider name.
        embedding_model: Embedding model name.
        embedding_base_url: OpenAI-compatible embedding API base URL.
        embedding_api_key_env: Environment variable containing the API key.
        embedding_dim: Vector dimension for Milvus collections.
    """

    enabled: bool = False
    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_database: str = "phrolova_rag"
    milvus_host: str = "localhost"
    milvus_port: int = 19530
    milvus_user: str = ""
    milvus_password: str = ""
    embedding_provider: str = "dashscope"
    embedding_model: str = "text-embedding-v3"
    embedding_base_url: str = ""
    embedding_api_key_env: str = "DASHSCOPE_API_KEY"
    embedding_dim: int = 1024


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _load_config(runtime_get: Callable[[str, Any], Any]) -> RAGConnectionConfig:
    values: dict[str, Any] = {
        "enabled": bool(runtime_get("rag_connection.enabled", False)),
        "mysql_host": runtime_get("rag_connection.mysql_host", "localhost"),
        "mysql_port": runtime_get("rag_connection.mysql_port", 3306),
        "mysql_user": runtime_get("rag_connection.mysql_user", "root"),
        "mysql_password": runtime_get("rag_connection.mysql_password", ""),
        "mysql_database": runtime_get("rag_connection.mysql_database", "phrolova_rag"),
        "milvus_host": runtime_get("rag_connection.milvus_host", "localhost"),
        "milvus_port": runtime_get("rag_connection.milvus_port", 19530),
        "milvus_user": runtime_get("rag_connection.milvus_user", ""),
        "milvus_password": runtime_get("rag_connection.milvus_password", ""),
        "embedding_provider": runtime_get(
            "rag_connection.embedding_provider", "dashscope"
        ),
        "embedding_model": runtime_get(
            "rag_connection.embedding_model", "text-embedding-v3"
        ),
        "embedding_base_url": runtime_get("rag_connection.embedding_base_url", ""),
        "embedding_api_key_env": runtime_get(
            "rag_connection.embedding_api_key_env", "DASHSCOPE_API_KEY"
        ),
        "embedding_dim": runtime_get("rag_connection.embedding_dim", 1024),
    }
    for key, env_name in ENV_VAR_MAP.items():
        env_value = os.getenv(env_name)
        if env_value not in (None, ""):
            values[key] = env_value
    values["mysql_port"] = _as_int(values["mysql_port"], 3306)
    values["milvus_port"] = _as_int(values["milvus_port"], 19530)
    values["embedding_dim"] = _as_int(values["embedding_dim"], 1024)
    return RAGConnectionConfig(**values)


