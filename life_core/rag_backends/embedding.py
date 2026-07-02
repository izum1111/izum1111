"""Embedding service for RAG.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from http import HTTPStatus
from importlib.util import find_spec
from typing import Any

from .config import RAGConnectionConfig

logger = logging.getLogger(__name__)

class EmbeddingService:
    """Embedding provider wrapper."""

    def __init__(self, config: RAGConnectionConfig):
        self.config = config
        self._cache: dict[str, list[float]] = {}

    def available(self) -> bool:
        """Return whether embeddings can be generated."""
        provider = self._provider()
        if provider == "dashscope":
            return bool(os.getenv(self.config.embedding_api_key_env))
        if provider in {"openai", "openai_compatible", "siliconflow"}:
            return bool(os.getenv(self.config.embedding_api_key_env)) and bool(
                find_spec("openai")
            )
        return False

    def _provider(self) -> str:
        """Return the normalized embedding provider name.

        Returns:
            Lowercase provider name.
        """
        provider = str(self.config.embedding_provider or "").strip().lower()
        if provider in {"openai-compatible", "compatible"}:
            return "openai_compatible"
        return provider

    def _embed_openai_compatible(self, text: str) -> list[float]:
        """Generate embeddings through an OpenAI-compatible API.

        Args:
            text: Text to embed.

        Returns:
            Embedding vector.

        Raises:
            RuntimeError: If the OpenAI client or API key is unavailable.
        """
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("openai is not installed") from exc
        api_key = os.getenv(self.config.embedding_api_key_env)
        if not api_key:
            raise RuntimeError(
                f"{self.config.embedding_api_key_env} is not set for embeddings"
            )
        client_kwargs: dict[str, str] = {"api_key": api_key}
        if self.config.embedding_base_url:
            client_kwargs["base_url"] = self.config.embedding_base_url
        client = OpenAI(**client_kwargs)
        response = client.embeddings.create(
            model=self.config.embedding_model,
            input=text,
        )
        if not response.data:
            raise RuntimeError("Embedding response has no vectors")
        vector = response.data[0].embedding
        if not vector:
            raise RuntimeError("Embedding vector is empty")
        return [float(item) for item in vector]

    def _embed_dashscope(self, text: str) -> list[float]:
        """Generate embeddings through DashScope.

        Args:
            text: Text to embed.

        Returns:
            Embedding vector.

        Raises:
            RuntimeError: If DashScope is unavailable or returns an error.
        """
        try:
            import dashscope
            from dashscope import TextEmbedding
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("dashscope is not installed") from exc
        api_key = os.getenv(self.config.embedding_api_key_env)
        if not api_key:
            raise RuntimeError(
                f"{self.config.embedding_api_key_env} is not set for embeddings"
            )
        dashscope.api_key = api_key
        response = TextEmbedding.call(
            model=self.config.embedding_model,
            input=[text],
            dimension=self.config.embedding_dim,
            output_type="dense",
        )
        status_code = getattr(response, "status_code", None)
        if status_code not in (None, HTTPStatus.OK, 200):
            message = getattr(response, "message", "") or str(response)
            raise RuntimeError(f"DashScope embedding failed: {message}")
        output = getattr(response, "output", None)
        if output is None and isinstance(response, dict):
            output = response.get("output")
        embeddings = output.get("embeddings", []) if isinstance(output, dict) else []
        if not embeddings:
            raise RuntimeError("DashScope embedding response has no vectors")
        vector = (
            embeddings[0].get("embedding") if isinstance(embeddings[0], dict) else None
        )
        if not vector:
            raise RuntimeError("DashScope embedding vector is empty")
        return [float(item) for item in vector]

    def embed(self, text: str) -> list[float]:
        """Generate one embedding vector.

        Args:
            text: Text to embed.

        Returns:
            Embedding vector.

        Raises:
            RuntimeError: If DashScope is unavailable or returns an error.
        """
        provider = self._provider()
        if provider == "dashscope":
            return self._embed_dashscope(text)
        if provider in {"openai", "openai_compatible", "siliconflow"}:
            return self._embed_openai_compatible(text)
        raise RuntimeError(f"unsupported embedding provider: {provider}")

    def _embed_dashscope_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts through DashScope.

        Args:
            texts: Texts to embed.

        Returns:
            List of embedding vectors.

        Raises:
            RuntimeError: If DashScope is unavailable or returns an error.
        """
        try:
            import dashscope
            from dashscope import TextEmbedding
        except ImportError as exc:
            raise RuntimeError("dashscope is not installed") from exc
        api_key = os.getenv(self.config.embedding_api_key_env)
        if not api_key:
            raise RuntimeError(
                f"{self.config.embedding_api_key_env} is not set for embeddings"
            )
        dashscope.api_key = api_key
        response = TextEmbedding.call(
            model=self.config.embedding_model,
            input=texts,
            dimension=self.config.embedding_dim,
            output_type="dense",
        )
        status_code = getattr(response, "status_code", None)
        if status_code not in (None, HTTPStatus.OK, 200):
            message = getattr(response, "message", "") or str(response)
            raise RuntimeError(f"DashScope embedding failed: {message}")
        output = getattr(response, "output", None)
        if output is None and isinstance(response, dict):
            output = response.get("output")
        embeddings = output.get("embeddings", []) if isinstance(output, dict) else []
        if not embeddings:
            raise RuntimeError("DashScope embedding response has no vectors")
        vectors = []
        for emb in embeddings:
            vector = emb.get("embedding") if isinstance(emb, dict) else None
            if not vector:
                raise RuntimeError("DashScope embedding vector is empty")
            vectors.append([float(item) for item in vector])
        return vectors

    def _embed_openai_compatible_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts through an OpenAI-compatible API.

        Args:
            texts: Texts to embed.

        Returns:
            List of embedding vectors.

        Raises:
            RuntimeError: If the OpenAI client or API key is unavailable.
        """
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("openai is not installed") from exc
        api_key = os.getenv(self.config.embedding_api_key_env)
        if not api_key:
            raise RuntimeError(
                f"{self.config.embedding_api_key_env} is not set for embeddings"
            )
        client_kwargs: dict[str, str] = {"api_key": api_key}
        if self.config.embedding_base_url:
            client_kwargs["base_url"] = self.config.embedding_base_url
        client = OpenAI(**client_kwargs)
        response = client.embeddings.create(
            model=self.config.embedding_model,
            input=texts,
        )
        if not response.data:
            raise RuntimeError("Embedding response has no vectors")
        vectors = []
        for item in response.data:
            if not item.embedding:
                raise RuntimeError("Embedding vector is empty")
            vectors.append([float(x) for x in item.embedding])
        return vectors

    def _call_provider_batch(self, texts: list[str]) -> list[list[float]]:
        """Call the configured provider API with multiple texts.

        Args:
            texts: Texts to embed.

        Returns:
            List of embedding vectors.
        """
        provider = self._provider()
        if provider == "dashscope":
            return self._embed_dashscope_batch(texts)
        if provider in {"openai", "openai_compatible", "siliconflow"}:
            return self._embed_openai_compatible_batch(texts)
        raise RuntimeError(f"unsupported embedding provider: {provider}")

    def embed_batch(
        self, texts: list[str], batch_size: int = 20
    ) -> list[list[float]]:
        """Generate embedding vectors for multiple texts with caching.

        Args:
            texts: Texts to embed.
            batch_size: Maximum number of texts per provider API call.

        Returns:
            Embedding vectors in the same order as the input texts.
        """
        todo_texts: list[str] = []
        todo_indices: list[int] = []
        cached_vectors: list[list[float] | None] = [None] * len(texts)
        for i, text in enumerate(texts):
            if text in self._cache:
                cached_vectors[i] = self._cache[text]
            else:
                todo_texts.append(text)
                todo_indices.append(i)
        for batch_start in range(0, len(todo_texts), batch_size):
            batch = todo_texts[batch_start : batch_start + batch_size]
            batch_vectors = self._call_provider_batch(batch)
            for j, vector in enumerate(batch_vectors):
                idx = todo_indices[batch_start + j]
                cached_vectors[idx] = vector
                self._cache[todo_texts[batch_start + j]] = vector
        return cached_vectors  # type: ignore[return-value]


