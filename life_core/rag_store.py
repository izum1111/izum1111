"""
Narrative memory store.

This is intentionally a simple JSONL + keyword/tag search implementation.  The
interface is shaped so it can later be replaced by a vector database without
changing simulator or prompt code.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
from collections import Counter, defaultdict

from .config import RAG_ENTRY_CHAR_LIMIT, RAG_MAX_RESULTS
from .models import RAGEntry
from .storage import JsonStore, stable_id


class RAGStore:
    WORLD_SCOPE = "world"
    _router_lock = threading.Lock()

    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("rag")
        self._router = None

    def _normalize_scope(self, scope: str | None) -> str:
        """Normalize an RAG isolation scope.

        Args:
            scope: Raw scope value from callers.

        Returns:
            A non-empty scope string. Empty values become ``world``.
        """
        value = str(scope or self.WORLD_SCOPE).strip()
        if value.startswith("npc:") and not value[4:].strip():
            return self.WORLD_SCOPE
        if value.startswith("user:") and not value[5:].strip():
            return self.WORLD_SCOPE
        return value or self.WORLD_SCOPE

    def _scope_file(self, scope: str | None) -> str:
        """Return the JSONL file used by a scope.

        Args:
            scope: Isolation scope such as ``world`` or ``npc:quan``.

        Returns:
            The JSONL file name under the ``rag`` directory.
        """
        scope = self._normalize_scope(scope)
        if scope == self.WORLD_SCOPE:
            return "entries.jsonl"
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", scope.replace(":", "_")).strip("_")
        return f"{safe or self.WORLD_SCOPE}.jsonl"

    def _archive_file(self, scope: str | None) -> str:
        """Return the archive file used by a scope.

        Args:
            scope: Isolation scope being compacted.

        Returns:
            The archive JSONL file name under the ``rag`` directory.
        """
        scope = self._normalize_scope(scope)
        if scope == self.WORLD_SCOPE:
            return "entries_archive.jsonl"
        return self._scope_file(scope).replace(".jsonl", "_archive.jsonl")

    def _scope_from_file(self, filename: str) -> str:
        """Infer a scope from a scoped JSONL file name.

        Args:
            filename: File name under the ``rag`` directory.

        Returns:
            The inferred scope, defaulting to ``world``.
        """
        if filename == "entries.jsonl":
            return self.WORLD_SCOPE
        stem = filename.removesuffix(".jsonl")
        if stem.startswith("npc_"):
            return f"npc:{stem[4:]}"
        if stem.startswith("user_"):
            return f"user:{stem[5:]}"
        return stem or self.WORLD_SCOPE

    def _entry_files(self) -> list[str]:
        """List active JSONL files that contain RAG entries.

        Returns:
            File names under the ``rag`` directory, excluding archives.
        """
        rag_dir = self.store.path("rag")
        if not rag_dir.exists():
            return ["entries.jsonl"]
        files = []
        for path in sorted(rag_dir.glob("*.jsonl")):
            if path.name == "entries_archive.jsonl" or path.name.endswith(
                "_archive.jsonl"
            ):
                continue
            files.append(path.name)
        if "entries.jsonl" not in files:
            files.insert(0, "entries.jsonl")
        return files

    def _read_runtime(self) -> dict:
        settings = self.store.read_json("settings.json", default={})
        return settings.get("runtime_config", {}) if isinstance(settings, dict) else {}

    def _runtime_get(self, path: str, default=None):
        try:
            from ..plugin_settings import get_path
        except ImportError:
            from plugin_settings import get_path

        return get_path(self._read_runtime(), path, default)

    def _backend_router(self):
        if self._router is None:
            with self._router_lock:
                if self._router is None:
                    from .rag_backend import BackendRouter

                    self._router = BackendRouter(
                        self.store,
                        self._runtime_get,
                        self._jsonl_entries,
                    )
        return self._router

    def backend_status(self) -> dict:
        """Return database/vector backend status.

        Returns:
            Diagnostic status for the active RAG backend.
        """
        return self._backend_router().status()

    def _char_limit(self) -> int:
        runtime = self._read_runtime()
        try:
            return int(
                runtime.get("rag", {}).get("rag_entry_char_limit", RAG_ENTRY_CHAR_LIMIT)
            )
        except (TypeError, ValueError):
            return RAG_ENTRY_CHAR_LIMIT

    def _max_results(self) -> int:
        runtime = self._read_runtime()
        try:
            return int(runtime.get("rag", {}).get("rag_max_results", RAG_MAX_RESULTS))
        except (TypeError, ValueError):
            return RAG_MAX_RESULTS

    def ensure_defaults(self) -> None:
        self.store.ensure_json("rag", "index.json", default={})
        self.store.ensure_json("rag", "summaries.json", default={})
        self.store.ensure_json("rag", "compactions.json", default=[])
        entries_path = self.store.path("rag", self._scope_file(self.WORLD_SCOPE))
        if not entries_path.exists():
            entries_path.parent.mkdir(parents=True, exist_ok=True)
            entries_path.write_text("", encoding="utf-8")
        archive_path = self.store.path("rag", self._archive_file(self.WORLD_SCOPE))
        if not archive_path.exists():
            archive_path.parent.mkdir(parents=True, exist_ok=True)
            archive_path.write_text("", encoding="utf-8")
        if entries_path.exists() and entries_path.stat().st_size == 0:
            self._seed_default_entries()

    def add_entry(
        self,
        date: str,
        kind: str,
        title: str,
        text: str,
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        importance: float = 0.5,
        entry_id: str | None = None,
        scope: str = WORLD_SCOPE,
    ) -> RAGEntry:
        self.ensure_defaults()
        scope = self._normalize_scope(scope)
        text = text.strip()
        if len(text) > self._char_limit():
            text = text[: self._char_limit()].rstrip() + "..."
        entry = RAGEntry(
            id=entry_id
            or (
                stable_id(date, kind, title, text)
                if scope == self.WORLD_SCOPE
                else stable_id(scope, date, kind, title, text)
            ),
            date=date,
            kind=kind,
            title=title,
            text=text,
            tags=tags or [],
            refs=refs or {},
            importance=max(0.0, min(1.0, importance)),
            scope=scope,
        )
        router = self._backend_router()
        if router.enabled():
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(router.add_entry_async(entry))
            except RuntimeError:
                router.add_entry(entry)
        if not self._exists(entry.id, scope=scope):
            self.store.append_jsonl("rag", self._scope_file(scope), row=entry.to_dict())
            self._update_index(entry)
        return entry

    def entries(self, scope: str | None = WORLD_SCOPE) -> list[RAGEntry]:
        self.ensure_defaults()
        router = self._backend_router()
        if router.enabled():
            try:
                if router.ensure_ready():
                    return router.entries(scope=scope)
            except Exception:
                pass
        return self._jsonl_entries(scope)

    def _jsonl_entries(self, scope: str | None = WORLD_SCOPE) -> list[RAGEntry]:
        if scope is not None:
            normalized = self._normalize_scope(scope)
            rows = self.store.read_jsonl("rag", self._scope_file(normalized))
            return [
                RAGEntry.from_dict({**row, "scope": row.get("scope") or normalized})
                for row in rows
            ]

        entries = []
        for filename in self._entry_files():
            inferred_scope = self._scope_from_file(filename)
            for row in self.store.read_jsonl("rag", filename):
                entries.append(
                    RAGEntry.from_dict(
                        {**row, "scope": row.get("scope") or inferred_scope}
                    )
                )
        return entries

    def compact(
        self,
        date: str = "",
        max_entries: int = 260,
        keep_recent: int = 140,
        min_importance_to_keep: float = 0.78,
        scope: str = WORLD_SCOPE,
    ) -> dict:
        """Compress old low-density memory into summary rows.

        Original rows are appended to entries_archive.jsonl before the active
        file is rewritten, so compaction is reversible for debugging.
        """
        self.ensure_defaults()
        scope = self._normalize_scope(scope)
        rows = [entry.to_dict() for entry in self.entries(scope=scope)]
        total = len(rows)
        if total <= max_entries:
            self.rebuild_index()
            return {"compacted": False, "count": total, "reason": "under_limit"}

        keep_recent = max(40, min(keep_recent, max_entries - 20))
        old_rows = rows[:-keep_recent]
        recent_rows = rows[-keep_recent:]
        important_rows = [
            row
            for row in old_rows
            if float(row.get("importance", 0) or 0) >= min_importance_to_keep
            or row.get("refs")
        ]

        grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for row in old_rows:
            month = str(row.get("date", ""))[:7] or "unknown"
            kind = row.get("kind", "misc")
            grouped[(month, kind)].append(row)

        summary_rows = []
        for (month, kind), items in sorted(grouped.items()):
            if not items:
                continue
            tags = []
            titles = []
            for item in items:
                titles.append(str(item.get("title", ""))[:36])
                for tag in item.get("tags", []):
                    if tag and tag not in tags:
                        tags.append(tag)
            high = sorted(
                items, key=lambda x: float(x.get("importance", 0) or 0), reverse=True
            )[:5]
            details = "；".join(
                f"{item.get('title', '')}: {str(item.get('text', ''))[:90]}"
                for item in high
            )
            text = (
                f"{month} 的 {kind} 记忆已压缩，共 {len(items)} 条。"
                f"关键标题：{'；'.join(t for t in titles[:8] if t)}。"
                f"高重要度片段：{details}"
            )
            summary_rows.append(
                RAGEntry(
                    id=stable_id(
                        "rag_compaction",
                        month,
                        kind,
                        len(items),
                        items[0].get("id", ""),
                        items[-1].get("id", ""),
                    ),
                    date=max(str(item.get("date", "")) for item in items),
                    kind="compressed_summary",
                    title=f"{month} {kind} 摘要",
                    text=text[: self._char_limit()],
                    tags=list(
                        dict.fromkeys(["summary", "compressed", kind] + tags[:10])
                    ),
                    refs={},
                    importance=max(
                        0.52,
                        min(
                            0.86,
                            max(
                                float(item.get("importance", 0) or 0) for item in items
                            ),
                        ),
                    ),
                    scope=scope,
                ).to_dict()
            )

        important_ids = {row.get("id") for row in important_rows}
        compacted_ids = [row.get("id") for row in old_rows if row.get("id") not in important_ids]
        router = self._backend_router()
        if router.enabled() and router.ensure_ready():
            for row in summary_rows:
                router.add_entry(RAGEntry.from_dict(row))
            if compacted_ids:
                router.mysql.delete_entries(compacted_ids)
                for cid in compacted_ids:
                    router.milvus.delete_by_id(cid, scope)

        compaction_id = stable_id("rag_compaction_run", date, total, len(summary_rows))
        archive_path = self.store.path("rag", self._archive_file(scope))
        with open(archive_path, "a", encoding="utf-8") as f:
            for row in old_rows:
                archived = dict(row)
                archived["_compaction_id"] = compaction_id
                archived["_compacted_at"] = date
                f.write(json.dumps(archived, ensure_ascii=False) + "\n")

        merged = []
        seen = set()
        for row in summary_rows + important_rows + recent_rows:
            item_id = row.get("id")
            if not item_id or item_id in seen:
                continue
            seen.add(item_id)
            row["scope"] = row.get("scope") or scope
            merged.append(row)

        entries_path = self.store.path("rag", self._scope_file(scope))
        with open(entries_path, "w", encoding="utf-8") as f:
            for row in merged:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

        self.rebuild_index()
        record = {
            "id": compaction_id,
            "date": date,
            "before": total,
            "after": len(merged),
            "archived": len(old_rows),
            "summaries": len(summary_rows),
            "important_kept": len(important_rows),
            "recent_kept": len(recent_rows),
        }
        compactions = self.store.read_json("rag", "compactions.json", default=[])
        compactions.append(record)
        self.store.write_json("rag", "compactions.json", data=compactions[-120:])
        return {"compacted": True, **record}

    def rebuild_index(self) -> dict:
        index = {"tags": {}, "refs": {}, "scopes": {}, "count": 0}
        entries = self.entries(scope=None)
        for entry in entries:
            index_id = (
                f"{entry.scope}:{entry.id}"
                if entry.scope != self.WORLD_SCOPE
                else entry.id
            )
            index.setdefault("scopes", {}).setdefault(entry.scope, []).append(index_id)
            for tag in entry.tags:
                index.setdefault("tags", {}).setdefault(tag, []).append(index_id)
            for key, value in entry.refs.items():
                index.setdefault("refs", {}).setdefault(f"{key}:{value}", []).append(
                    index_id
                )
        index["count"] = len(entries)
        self.store.write_json("rag", "index.json", data=index)
        return index

    def search(
        self,
        query: str = "",
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        limit: int | None = None,
        scope: str = WORLD_SCOPE,
    ) -> list[RAGEntry]:
        if limit is None:
            limit = self._max_results()
        scope = self._normalize_scope(scope)
        tags = tags or []
        refs = refs or {}
        terms = self._terms(query)
        router = self._backend_router()
        if router.enabled():
            try:
                if router.ensure_ready():
                    return router.search(
                        query=query,
                        tags=tags,
                        refs=refs,
                        limit=limit,
                        scope=scope,
                    )
            except Exception:
                pass
        if not terms and not tags and not refs:
            entries = self._jsonl_entries(scope=scope)
            entries.sort(key=lambda entry: (entry.date, entry.importance), reverse=True)
            return entries[:limit]
        scored = []
        for entry in self._jsonl_entries(scope=scope):
            score = entry.importance * 0.4
            if tags:
                score += len(set(tags) & set(entry.tags)) * 0.9
            for key, value in refs.items():
                if entry.refs.get(key) == value:
                    score += 1.1
            haystack = f"{entry.title} {entry.text} {' '.join(entry.tags)}"
            hay_terms = Counter(self._terms(haystack))
            score += sum(hay_terms.get(term, 0) for term in terms) * 0.25
            if score > 0.4:
                scored.append((score, entry))
        scored.sort(key=lambda x: (x[0], x[1].date), reverse=True)
        return [entry for _, entry in scored[:limit]]

    def context_block(
        self,
        query: str = "",
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        limit: int | None = None,
        scope: str = WORLD_SCOPE,
    ) -> list[str]:
        return [
            f"[{entry.date}] {entry.title}: {entry.text}"
            for entry in self.search(
                query=query, tags=tags, refs=refs, limit=limit, scope=scope
            )
        ]

    def _exists(self, entry_id: str, scope: str = WORLD_SCOPE) -> bool:
        return any(entry.id == entry_id for entry in self._jsonl_entries(scope=scope))

    def _seed_default_entries(self) -> None:
        defaults = [
            RAGEntry(
                id="seed_item_hongmu_violin_story",
                date="2026-06-01",
                kind="item_lore",
                title="手工红木小提琴",
                text="段宏旧琴坊里有一把十万元左右的手工红木小提琴。它用南方旧琴坊最后一批红木料制作，背板内侧刻着短诗，音色像低温下没有熄灭的火。",
                tags=["item", "goal", "instrument", "violin"],
                refs={"goal_id": "goal_hongmu_violin"},
                importance=0.82,
            ),
            RAGEntry(
                id="seed_npc_student_nanxi",
                date="2026-06-01",
                kind="npc_story",
                title="邻居学生凉",
                text="凉在准备音乐学院初试。她家里希望她改学更稳定的专业，所以她每次请求加课时都会先说如果麻烦就算了。",
                tags=["npc", "student", "work", "neighbor"],
                refs={"npc_id": "npc_student_nanxi"},
                importance=0.66,
            ),
            RAGEntry(
                id="seed_location_luthier_shop",
                date="2026-06-01",
                kind="location_lore",
                title="段宏的旧琴坊",
                text="旧琴坊常有木屑、松香和旧火炉的味道。段宏不太主动招呼客人，只在别人真的听见琴声时才多说几句。",
                tags=["location", "instrument", "shop"],
                refs={"location_id": "loc_luthier_shop"},
                importance=0.58,
            ),
        ]
        for entry in defaults:
            self.store.append_jsonl("rag", "entries.jsonl", row=entry.to_dict())

    def count(self, scope: str | None = None) -> int:
        """Return the number of RAG entries across scopes.

        When the database backend is active this uses ``SELECT COUNT(*)``.
        Otherwise it counts JSONL lines without loading content.

        Args:
            scope: Optional scope to count. ``None`` counts all scopes.

        Returns:
            Total number of RAG entries.
        """
        router = self._backend_router()
        if router.enabled() and router.ensure_ready():
            try:
                return router.mysql.count_entries(scope or "")
            except Exception:
                pass
        if scope is not None:
            return self._jsonl_count_for_scope(self._normalize_scope(scope))
        return self._jsonl_count()

    def _jsonl_count(self) -> int:
        """Count entries across all JSONL files without loading content."""
        total = 0
        for filename in self._entry_files():
            path = self.store.path("rag", filename)
            if path.exists():
                with open(path, "r", encoding="utf-8") as f:
                    total += sum(1 for _ in f)
        return total

    def _jsonl_count_for_scope(self, scope: str) -> int:
        """Count entries in one scope's JSONL file."""
        path = self.store.path("rag", self._scope_file(scope))
        if not path.exists():
            return 0
        with open(path, "r", encoding="utf-8") as f:
            return sum(1 for _ in f)

    def _update_index(self, entry: RAGEntry) -> None:
        index = self.store.read_json("rag", "index.json", default={})
        index_id = (
            f"{entry.scope}:{entry.id}" if entry.scope != self.WORLD_SCOPE else entry.id
        )
        for tag in entry.tags:
            index.setdefault("tags", {}).setdefault(tag, []).append(index_id)
        for key, value in entry.refs.items():
            index.setdefault("refs", {}).setdefault(f"{key}:{value}", []).append(
                index_id
            )
        index.setdefault("scopes", {}).setdefault(entry.scope, []).append(index_id)
        router = self._backend_router()
        if router.enabled() and router.ensure_ready():
            index["count"] = router.mysql.count_entries()
        else:
            index["count"] = self._jsonl_count()
        self.store.write_json("rag", "index.json", data=index)

    def _terms(self, text: str) -> list[str]:
        if not text:
            return []
        parts = re.findall(r"[\w\u4e00-\u9fff]+", text.lower())
        terms = []
        for part in parts:
            if len(part) <= 8:
                terms.append(part)
            else:
                terms.extend(part[i : i + 4] for i in range(0, len(part), 4))
        return terms
