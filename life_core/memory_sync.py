"""
Synchronize local world RAG entries into LivingMemory when available.
"""

from __future__ import annotations

from .livingmemory_bridge import LivingMemoryBridge
from .models import RAGEntry
from .rag_store import RAGStore
from .storage import JsonStore, stable_id


class WorldMemorySync:
    def __init__(self, store: JsonStore, rag: RAGStore, bridge: LivingMemoryBridge):
        self.store = store
        self.rag = rag
        self.bridge = bridge
        self.store.ensure_dir("rag")

    def _load_sync_state(self) -> dict:
        return self.store.ensure_json(
            "rag", "livingmemory_sync.json", default={"synced": {}}
        )

    def _save_sync_state(self, data: dict) -> None:
        self.store.write_json("rag", "livingmemory_sync.json", data=data)

    async def sync_unsynced(self, limit: int = 20) -> dict:
        if not self.bridge.available():
            return {"available": False, "synced": 0, "skipped": 0}
        state = self._load_sync_state()
        synced_map = state.setdefault("synced", {})
        synced = 0
        skipped = 0
        for entry in self.rag.entries():
            if synced >= limit:
                break
            if entry.id in synced_map:
                skipped += 1
                continue
            memory_id = await self._sync_entry(entry)
            if memory_id is not None:
                synced_map[entry.id] = {
                    "memory_id": memory_id,
                    "date": entry.date,
                    "kind": entry.kind,
                    "title": entry.title,
                }
                synced += 1
        self._save_sync_state(state)
        return {"available": True, "synced": synced, "skipped": skipped}

    async def sync_text(
        self,
        *,
        date: str,
        kind: str,
        title: str,
        text: str,
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        importance: float = 0.5,
    ) -> int | None:
        if not self.bridge.available():
            return None
        entry_id = stable_id("livingmemory_direct", date, kind, title, text)
        state = self._load_sync_state()
        if entry_id in state.setdefault("synced", {}):
            return state["synced"][entry_id].get("memory_id")
        memory_id = await self.bridge.add_world_memory(
            title=title,
            text=text,
            date=date,
            kind=kind,
            tags=tags or [],
            refs=refs or {},
            importance=importance,
        )
        if memory_id is not None:
            state["synced"][entry_id] = {
                "memory_id": memory_id,
                "date": date,
                "kind": kind,
                "title": title,
            }
            self._save_sync_state(state)
        return memory_id

    async def _sync_entry(self, entry: RAGEntry) -> int | None:
        return await self.bridge.add_world_memory(
            title=entry.title,
            text=entry.text,
            date=entry.date,
            kind=entry.kind,
            tags=entry.tags,
            refs=entry.refs,
            importance=entry.importance,
        )

    async def search_world_context(self, query: str, k: int = 5) -> list[str]:
        if not self.bridge.available():
            return []
        results = await self.bridge.search_world_memories(query, k=k)
        return self.bridge.format_results(results)
