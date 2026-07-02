"""
Helpers for rebuilding and inspecting the lightweight RAG index.
"""

from __future__ import annotations

from .rag_store import RAGStore
from .storage import JsonStore


class RAGIndex:
    def __init__(self, store: JsonStore, rag: RAGStore | None = None):
        self.store = store
        self.rag = rag or RAGStore(store)

    def rebuild(self) -> dict:
        index = {"tags": {}, "refs": {}, "scopes": {}, "count": 0}
        for entry in self.rag.entries(scope=None):
            index["count"] += 1
            index_id = (
                f"{entry.scope}:{entry.id}" if entry.scope != "world" else entry.id
            )
            index["scopes"].setdefault(entry.scope, []).append(index_id)
            for tag in entry.tags:
                index["tags"].setdefault(tag, []).append(index_id)
            for key, value in entry.refs.items():
                index["refs"].setdefault(f"{key}:{value}", []).append(index_id)
        self.store.write_json("rag", "index.json", data=index)
        return index

    def stats(self) -> dict:
        index = self.store.read_json("rag", "index.json", default={})
        return {
            "entries": index.get("count", len(self.rag.entries(scope=None))),
            "tags": len(index.get("tags", {})),
            "refs": len(index.get("refs", {})),
            "scopes": len(index.get("scopes", {})),
        }
