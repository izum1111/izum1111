"""
Optional bridge to astrbot_plugin_livingmemory.

The bridge deliberately avoids importing LivingMemory modules.  It discovers
the plugin through AstrBot's registered star metadata, then calls the public
memory_engine.add_memory/search_memories methods.  This mirrors the loose
coupling pattern used by astrbot_plugin_group_chat_plus.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


WORLD_MEMORY_SESSION_ID = "phrolova_life_sim:world"
WORLD_MEMORY_PERSONA_ID = "phrolova"


@dataclass
class LivingMemoryResult:
    content: str
    metadata: dict[str, Any]
    score: float = 0.0
    memory_id: int | None = None


class LivingMemoryBridge:
    def __init__(
        self,
        context,
        version: str = "auto",
        world_session_id: str = WORLD_MEMORY_SESSION_ID,
        world_persona_id: str | None = WORLD_MEMORY_PERSONA_ID,
    ):
        self.context = context
        self.version = version
        self.world_session_id = world_session_id
        self.world_persona_id = world_persona_id

    def resolve_version(self) -> str:
        if self.version != "auto":
            return self.version
        try:
            star_metadata = self.context.get_registered_star(
                "astrbot_plugin_livingmemory"
            )
            if (
                not star_metadata
                or not star_metadata.activated
                or not star_metadata.star_cls
            ):
                return "v2"
            plugin_instance = star_metadata.star_cls
            if getattr(plugin_instance, "initializer", None) is not None:
                return "v2"
            return "v1"
        except Exception:
            return "v2"

    def get_plugin_state(self) -> tuple[Any | None, bool, Any | None, Any | None]:
        try:
            star_metadata = self.context.get_registered_star(
                "astrbot_plugin_livingmemory"
            )
            if (
                not star_metadata
                or not getattr(star_metadata, "activated", False)
                or not getattr(star_metadata, "star_cls", None)
            ):
                return None, False, None, None

            plugin = star_metadata.star_cls
            version = self.resolve_version()
            if version == "v2":
                initializer = getattr(plugin, "initializer", None)
                if not initializer:
                    return plugin, False, None, None
                is_initialized = bool(
                    getattr(initializer, "is_initialized", False)
                    or getattr(initializer, "_initialization_complete", False)
                )
                return (
                    plugin,
                    is_initialized,
                    getattr(initializer, "memory_engine", None),
                    getattr(initializer, "memory_processor", None),
                )

            is_initialized = bool(getattr(plugin, "_initialization_complete", False))
            memory_engine = getattr(plugin, "memory_engine", None)
            memory_processor = getattr(plugin, "memory_processor", None)
            if not memory_engine:
                initializer = getattr(plugin, "initializer", None)
                if initializer:
                    is_initialized = bool(
                        getattr(initializer, "is_initialized", False)
                        or getattr(initializer, "_initialization_complete", False)
                    )
                    memory_engine = getattr(initializer, "memory_engine", None)
                    memory_processor = getattr(initializer, "memory_processor", None)
            return plugin, is_initialized, memory_engine, memory_processor
        except Exception:
            return None, False, None, None

    def available(self) -> bool:
        _, is_initialized, memory_engine, _ = self.get_plugin_state()
        return bool(is_initialized and memory_engine)

    async def add_memory(
        self,
        content: str,
        *,
        session_id: str | None = None,
        persona_id: str | None = None,
        importance: float = 0.5,
        metadata: dict[str, Any] | None = None,
        atoms: list | None = None,
    ) -> int | None:
        _, is_initialized, memory_engine, _ = self.get_plugin_state()
        if not is_initialized or not memory_engine:
            return None
        metadata = dict(metadata or {})
        metadata.setdefault("source_plugin", "phrolova_life_sim")
        metadata.setdefault("memory_channel", "world_simulation")
        return await memory_engine.add_memory(
            content=content,
            session_id=session_id,
            persona_id=persona_id,
            importance=max(0.0, min(1.0, importance)),
            metadata=metadata,
            atoms=atoms,
        )

    async def add_world_memory(
        self,
        *,
        title: str,
        text: str,
        date: str,
        kind: str,
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        importance: float = 0.5,
    ) -> int | None:
        content = (
            f"[弗洛洛世界记忆]\n日期: {date}\n类型: {kind}\n标题: {title}\n内容: {text}"
        )
        metadata = {
            "date": date,
            "kind": kind,
            "tags": tags or [],
            "refs": refs or {},
            "world_memory": True,
        }
        return await self.add_memory(
            content,
            session_id=self.world_session_id,
            persona_id=self.world_persona_id,
            importance=importance,
            metadata=metadata,
        )

    async def search_world_memories(
        self, query: str, k: int = 5
    ) -> list[LivingMemoryResult]:
        return await self.search_memories(
            query=f"弗洛洛世界记忆 {query}",
            k=k,
            session_id=self.world_session_id,
            persona_id=self.world_persona_id,
        )

    async def search_memories(
        self,
        query: str,
        *,
        k: int = 5,
        session_id: str | None = None,
        persona_id: str | None = None,
    ) -> list[LivingMemoryResult]:
        _, is_initialized, memory_engine, _ = self.get_plugin_state()
        if not is_initialized or not memory_engine:
            return []
        memories = await memory_engine.search_memories(
            query=query,
            k=k,
            session_id=session_id,
            persona_id=persona_id,
        )
        return [self._normalize_result(item) for item in memories]

    def format_results(self, results: list[LivingMemoryResult]) -> list[str]:
        lines = []
        for item in results:
            prefix = ""
            date = (
                item.metadata.get("date") if isinstance(item.metadata, dict) else None
            )
            kind = (
                item.metadata.get("kind") if isinstance(item.metadata, dict) else None
            )
            if date or kind:
                prefix = f"[{date or '未知日期'} {kind or 'memory'}] "
            lines.append(prefix + item.content)
        return lines

    def _normalize_result(self, item) -> LivingMemoryResult:
        metadata = getattr(item, "metadata", None)
        if metadata is None and isinstance(item, dict):
            metadata = item.get("metadata", {})
        content = (
            getattr(item, "content", None)
            or getattr(item, "text", None)
            or (item.get("content") if isinstance(item, dict) else None)
            or (item.get("text") if isinstance(item, dict) else None)
            or str(item)
        )
        score = (
            getattr(item, "score", None)
            or getattr(item, "combined_score", None)
            or (item.get("score") if isinstance(item, dict) else None)
            or 0.0
        )
        memory_id = (
            getattr(item, "doc_id", None)
            or getattr(item, "id", None)
            or (item.get("doc_id") if isinstance(item, dict) else None)
            or (item.get("id") if isinstance(item, dict) else None)
        )
        return LivingMemoryResult(
            content=str(content),
            metadata=metadata if isinstance(metadata, dict) else {},
            score=float(score or 0.0),
            memory_id=int(memory_id) if isinstance(memory_id, int) else None,
        )
