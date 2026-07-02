"""MySQL metadata backend for RAG.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import pymysql
    from pymysql.cursors import DictCursor
except ImportError:  # pragma: no cover - optional dependency
    pymysql = None
    DictCursor = None

from .config import RAGConnectionConfig
from ..models import RAGEntry
from ..storage import JsonStore

logger = logging.getLogger(__name__)

class MySQLBackend:
    """Synchronous MySQL metadata backend."""

    def __init__(self, config: RAGConnectionConfig, schema_path: Path):
        self.config = config
        self.schema_path = schema_path
        self._conn = None

    def available(self) -> bool:
        """Return whether the MySQL dependency and connection are usable."""
        if pymysql is None or DictCursor is None:
            return False
        try:
            conn = self._connection()
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            return True
        except Exception as exc:
            logger.warning("[RAG] MySQL unavailable, JSONL fallback active: %s", exc)
            self.close()
            return False

    def ensure_schema(self) -> None:
        """Create RAG tables if they do not exist.

        Raises:
            RuntimeError: If ``pymysql`` is unavailable.
        """
        if pymysql is None:
            raise RuntimeError("pymysql is not installed")
        database = self.config.mysql_database.replace("`", "``")
        bootstrap = pymysql.connect(
            host=self.config.mysql_host,
            port=self.config.mysql_port,
            user=self.config.mysql_user,
            password=self.config.mysql_password,
            charset="utf8mb4",
            autocommit=True,
            connect_timeout=3,
        )
        try:
            with bootstrap.cursor() as cur:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{database}` "
                    "DEFAULT CHARACTER SET utf8mb4 "
                    "DEFAULT COLLATE utf8mb4_unicode_ci"
                )
        finally:
            bootstrap.close()

        conn = self._connection()
        sql = self.schema_path.read_text(encoding="utf-8")
        for statement in self._split_sql(sql):
            with conn.cursor() as cur:
                cur.execute(statement)

    def add_entry(
        self,
        entry: RAGEntry,
        embedding_status: str = "pending",
        embedding_model: str | None = None,
    ) -> None:
        """Upsert one RAG entry into MySQL.

        Args:
            entry: Entry to persist.
            embedding_status: Embedding status for the row.
            embedding_model: Embedding model used for vector storage.
        """
        sql = """
            INSERT INTO rag_entries
              (id, date, kind, title, text, tags, refs, importance, scope,
               embedding_status, embedding_model)
            VALUES
              (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
              date=VALUES(date),
              kind=VALUES(kind),
              title=VALUES(title),
              text=VALUES(text),
              tags=VALUES(tags),
              refs=VALUES(refs),
              importance=VALUES(importance),
              scope=VALUES(scope),
              embedding_status=VALUES(embedding_status),
              embedding_model=VALUES(embedding_model)
        """
        params = (
            entry.id,
            entry.date,
            entry.kind,
            entry.title,
            entry.text,
            _json_dumps(entry.tags),
            _json_dumps(entry.refs),
            entry.importance,
            entry.scope,
            embedding_status,
            embedding_model,
        )
        with self._connection().cursor() as cur:
            cur.execute(sql, params)

    def batch_add_entries(
        self,
        entries: list[RAGEntry],
        embedding_status: str = "pending",
        embedding_model: str | None = None,
    ) -> None:
        """Upsert multiple RAG entries into MySQL in one batch.

        Args:
            entries: Entries to persist.
            embedding_status: Embedding status for the rows.
            embedding_model: Embedding model used for vector storage.
        """
        if not entries:
            return
        sql = """
            INSERT INTO rag_entries
              (id, date, kind, title, text, tags, refs, importance, scope,
               embedding_status, embedding_model)
            VALUES
              (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
              date=VALUES(date),
              kind=VALUES(kind),
              title=VALUES(title),
              text=VALUES(text),
              tags=VALUES(tags),
              refs=VALUES(refs),
              importance=VALUES(importance),
              scope=VALUES(scope),
              embedding_status=VALUES(embedding_status),
              embedding_model=VALUES(embedding_model)
        """
        params = [
            (
                entry.id,
                entry.date,
                entry.kind,
                entry.title,
                entry.text,
                _json_dumps(entry.tags),
                _json_dumps(entry.refs),
                entry.importance,
                entry.scope,
                embedding_status,
                embedding_model,
            )
            for entry in entries
        ]
        conn = self._connection()
        with conn.cursor() as cur:
            cur.executemany(sql, params)

    def mark_embedding(self, entry_id: str, status: str, model: str | None) -> None:
        """Update embedding status for an entry.

        Args:
            entry_id: RAG entry id.
            status: New embedding status.
            model: Embedding model name, if any.
        """
        with self._connection().cursor() as cur:
            cur.execute(
                """
                UPDATE rag_entries
                SET embedding_status=%s, embedding_model=%s
                WHERE id=%s
                """,
                (status, model, entry_id),
            )

    def add_world_event(self, row: dict[str, Any]) -> None:
        """Upsert one world event and its indexes.

        Args:
            row: World event row produced by ``WorldEventLog.record``.
        """
        event_id = str(row.get("id") or "")
        if not event_id:
            return
        sql = """
            INSERT INTO world_events
              (id, date, time, created_at, source, `type`, title, summary,
               mood_delta, world_delta, visibility, importance, sensitivity,
               caused_by, effects, tags, raw_ref, scope)
            VALUES
              (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
              date=VALUES(date),
              time=VALUES(time),
              created_at=VALUES(created_at),
              source=VALUES(source),
              `type`=VALUES(`type`),
              title=VALUES(title),
              summary=VALUES(summary),
              mood_delta=VALUES(mood_delta),
              world_delta=VALUES(world_delta),
              visibility=VALUES(visibility),
              importance=VALUES(importance),
              sensitivity=VALUES(sensitivity),
              caused_by=VALUES(caused_by),
              effects=VALUES(effects),
              tags=VALUES(tags),
              raw_ref=VALUES(raw_ref),
              scope=VALUES(scope)
        """
        params = (
            event_id,
            str(row.get("date") or ""),
            str(row.get("time") or "00:00")[:5],
            self._mysql_datetime(row.get("created_at")),
            str(row.get("source") or "system"),
            str(row.get("type") or "event"),
            str(row.get("title") or "世界事件"),
            str(row.get("summary") or row.get("title") or ""),
            _json_dumps(row.get("mood_delta") or {}),
            _json_dumps(row.get("world_delta") or {}),
            _json_dumps(row.get("visibility") or {}),
            float(row.get("importance", 0.5) or 0.5),
            str(row.get("sensitivity") or "normal"),
            _json_dumps(row.get("caused_by") or []),
            _json_dumps(row.get("effects") or []),
            _json_dumps(row.get("tags") or []),
            _json_dumps(row.get("raw_ref") or {}),
            str(row.get("scope") or "world"),
        )
        with self._connection().cursor() as cur:
            cur.execute(sql, params)
            cur.execute("DELETE FROM event_entities WHERE event_id=%s", (event_id,))
            for entity in row.get("entities", []) or []:
                if not isinstance(entity, dict):
                    continue
                entity_id = str(entity.get("id") or entity.get("name") or "")
                if not entity_id:
                    continue
                cur.execute(
                    """
                    INSERT INTO event_entities
                      (event_id, kind, entity_id, entity_name)
                    VALUES (%s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE entity_name=VALUES(entity_name)
                    """,
                    (
                        event_id,
                        str(entity.get("kind") or "entity"),
                        entity_id,
                        str(entity.get("name") or ""),
                    ),
                )
            cur.execute("DELETE FROM event_causes WHERE child_id=%s", (event_id,))
            for parent_id in row.get("caused_by", []) or []:
                parent_id = str(parent_id or "")
                if not parent_id:
                    continue
                cur.execute(
                    """
                    INSERT IGNORE INTO event_causes (parent_id, child_id)
                    VALUES (%s, %s)
                    """,
                    (parent_id, event_id),
                )

    def world_events(
        self,
        *,
        date: str = "",
        source: str = "",
        entity_id: str = "",
        min_importance: float | None = None,
        limit: int = 1000,
        scope: str | None = "world",
    ) -> list[dict[str, Any]]:
        """Load world events from MySQL.

        Args:
            date: Optional event date filter.
            source: Optional source filter.
            entity_id: Optional entity id or name filter.
            min_importance: Optional minimum importance.
            limit: Maximum rows to load.
            scope: Event scope, or ``None`` for all scopes.

        Returns:
            Event rows in the same shape as ``WorldEventLog`` JSONL rows.
        """
        params: list[Any] = []
        where: list[str] = []
        join = ""
        if entity_id:
            join = " JOIN event_entities ee ON ee.event_id = e.id"
            where.append("(ee.entity_id=%s OR ee.entity_name=%s)")
            params.extend([entity_id, entity_id])
        if scope is not None:
            where.append("e.scope=%s")
            params.append(scope)
        if date:
            where.append("e.date=%s")
            params.append(date)
        if source:
            where.append("e.source=%s")
            params.append(source)
        if min_importance is not None:
            where.append("e.importance >= %s")
            params.append(float(min_importance))
        sql = f"SELECT DISTINCT e.* FROM world_events e{join}"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY e.date DESC, e.time DESC, e.id DESC LIMIT %s"
        params.append(max(1, min(int(limit or 1000), 1000)))
        with self._connection().cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            event_ids = [str(row.get("id") or "") for row in rows if row.get("id")]
            entities_by_event: dict[str, list[dict[str, str]]] = {
                event_id: [] for event_id in event_ids
            }
            if event_ids:
                placeholders = ", ".join(["%s"] * len(event_ids))
                cur.execute(
                    f"""
                    SELECT event_id, kind, entity_id, entity_name
                    FROM event_entities
                    WHERE event_id IN ({placeholders})
                    """,
                    event_ids,
                )
                for entity in cur.fetchall():
                    entities_by_event.setdefault(
                        str(entity.get("event_id")), []
                    ).append(
                        {
                            "kind": str(entity.get("kind") or "entity"),
                            "id": str(entity.get("entity_id") or ""),
                            "name": str(entity.get("entity_name") or ""),
                        }
                    )
        events = []
        for row in rows:
            event = self._event_from_row(row)
            event["entities"] = entities_by_event.get(event.get("id", ""), [])
            events.append(event)
        return events

    def entries(self, scope: str | None = "world") -> list[RAGEntry]:
        """Load entries from MySQL.

        Args:
            scope: Scope to load. ``None`` loads all scopes.

        Returns:
            RAG entries ordered by date and creation time.
        """
        sql = "SELECT * FROM rag_entries"
        params: list[Any] = []
        if scope is not None:
            sql += " WHERE scope=%s"
            params.append(scope)
        sql += " ORDER BY date ASC, created_at ASC"
        with self._connection().cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return [self._entry_from_row(row) for row in rows]

    def get_entries_by_ids(self, ids: list[str]) -> dict[str, RAGEntry]:
        """Load entries by id.

        Args:
            ids: Entry ids to fetch.

        Returns:
            Mapping from id to entry.
        """
        if not ids:
            return {}
        placeholders = ", ".join(["%s"] * len(ids))
        with self._connection().cursor() as cur:
            cur.execute(
                f"SELECT * FROM rag_entries WHERE id IN ({placeholders})",
                ids,
            )
            rows = cur.fetchall()
        return {row["id"]: self._entry_from_row(row) for row in rows}

    def delete_entries(self, ids: list[str]) -> None:
        """Delete entries by id.

        Args:
            ids: Entry ids to remove.
        """
        if not ids:
            return
        placeholders = ", ".join(["%s"] * len(ids))
        with self._connection().cursor() as cur:
            cur.execute(f"DELETE FROM rag_entries WHERE id IN ({placeholders})", ids)

    def count_entries(self) -> int:
        """Return total entry count across all scopes."""
        with self._connection().cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM rag_entries")
            row = cur.fetchone()
            return int(row["cnt"]) if row else 0

    def search(
        self,
        query: str = "",
        tags: list[str] | None = None,
        refs: dict[str, str] | None = None,
        limit: int = 6,
        scope: str = "world",
    ) -> list[RAGEntry]:
        """Keyword search with hard scope filtering.

        Args:
            query: Search text.
            tags: Tags to boost.
            refs: Reference key/value pairs to boost.
            limit: Maximum result count.
            scope: Isolation scope.

        Returns:
            Ranked RAG entries.
        """
        tags = tags or []
        refs = refs or {}
        like = f"%{query}%"
        params: list[Any] = [scope]
        where = ["scope=%s"]
        if query:
            where.append("(title LIKE %s OR text LIKE %s OR kind LIKE %s)")
            params.extend([like, like, like])
        sql = (
            "SELECT * FROM rag_entries WHERE "
            + " AND ".join(where)
            + " ORDER BY date DESC, importance DESC LIMIT 240"
        )
        with self._connection().cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        entries = [self._entry_from_row(row) for row in rows]
        if not query and not tags and not refs:
            return entries[:limit]
        terms = _terms(query)
        scored = []
        for entry in entries:
            score = entry.importance * 0.4
            if tags:
                score += len(set(tags) & set(entry.tags)) * 0.9
            for key, value in refs.items():
                if entry.refs.get(key) == value:
                    score += 1.1
            haystack = f"{entry.title} {entry.text} {' '.join(entry.tags)}"
            hay_terms = _count_terms(haystack)
            score += sum(hay_terms.get(term, 0) for term in terms) * 0.25
            if score > 0.4:
                scored.append((score, entry))
        scored.sort(key=lambda item: (item[0], item[1].date), reverse=True)
        return [entry for _, entry in scored[:limit]]

    def has_migration(self, version: str) -> bool:
        """Return whether a migration marker exists.

        Args:
            version: Migration marker version.

        Returns:
            True if the marker exists.
        """
        with self._connection().cursor() as cur:
            cur.execute(
                "SELECT version FROM migration_history WHERE version=%s",
                (version,),
            )
            return cur.fetchone() is not None

    def mark_migration(self, version: str, changes: list[str]) -> None:
        """Store a migration marker.

        Args:
            version: Migration marker version.
            changes: Human-readable change list.
        """
        with self._connection().cursor() as cur:
            cur.execute(
                """
                INSERT INTO migration_history (version, changes)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE changes=VALUES(changes)
                """,
                (version, _json_dumps(changes)),
            )

    def get_failed_embedding_entries(self, limit: int = 50) -> list[dict[str, Any]]:
        """Load entries whose embedding has failed.

        Args:
            limit: Maximum number of entries to return.

        Returns:
            Rows with ``embedding_status='failed'``.
        """
        with self._connection().cursor() as cur:
            cur.execute(
                "SELECT * FROM rag_entries WHERE embedding_status='failed' LIMIT %s",
                (limit,),
            )
            return cur.fetchall()

    def reset_embedding_status(self, entry_id: str) -> None:
        """Reset embedding status to pending for an entry.

        Args:
            entry_id: RAG entry id.
        """
        with self._connection().cursor() as cur:
            cur.execute(
                "UPDATE rag_entries SET embedding_status='pending' WHERE id=%s",
                (entry_id,),
            )

    def close(self) -> None:
        """Close the active MySQL connection if one exists."""
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def _connection(self):
        if pymysql is None or DictCursor is None:
            raise RuntimeError("pymysql is not installed")
        if self._conn is not None:
            try:
                self._conn.ping(reconnect=True)
                return self._conn
            except Exception:
                self.close()
        self._conn = pymysql.connect(
            host=self.config.mysql_host,
            port=self.config.mysql_port,
            user=self.config.mysql_user,
            password=self.config.mysql_password,
            database=self.config.mysql_database,
            charset="utf8mb4",
            autocommit=True,
            cursorclass=DictCursor,
            connect_timeout=3,
        )
        return self._conn

    @staticmethod
    def _split_sql(sql: str) -> list[str]:
        statements = []
        chunks = []
        for line in sql.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("--"):
                continue
            chunks.append(line)
            if stripped.endswith(";"):
                statements.append("\n".join(chunks).rstrip(";"))
                chunks = []
        if chunks:
            statements.append("\n".join(chunks))
        return statements

    @staticmethod
    def _entry_from_row(row: dict[str, Any]) -> RAGEntry:
        tags = row.get("tags") or []
        refs = row.get("refs") or {}
        if isinstance(tags, str):
            tags = json.loads(tags)
        if isinstance(refs, str):
            refs = json.loads(refs)
        return RAGEntry(
            id=row.get("id", ""),
            date=row.get("date", ""),
            kind=row.get("kind", ""),
            title=row.get("title", ""),
            text=row.get("text", ""),
            tags=tags if isinstance(tags, list) else [],
            refs=refs if isinstance(refs, dict) else {},
            importance=float(row.get("importance", 0.5) or 0.5),
            scope=row.get("scope") or "world",
        )

    @staticmethod
    def _event_from_row(row: dict[str, Any]) -> dict[str, Any]:
        """Convert a MySQL event row into a JSONL-compatible dictionary.

        Args:
            row: MySQL row loaded with ``DictCursor``.

        Returns:
            World event dictionary.
        """

        def load_json(value: Any, fallback: Any) -> Any:
            if value in (None, ""):
                return fallback
            if isinstance(value, str):
                try:
                    return json.loads(value)
                except json.JSONDecodeError:
                    return fallback
            return value

        return {
            "id": row.get("id", ""),
            "date": row.get("date", ""),
            "time": row.get("time", ""),
            "created_at": str(row.get("created_at") or "").replace(" ", "T"),
            "source": row.get("source", "system"),
            "type": row.get("type", "event"),
            "title": row.get("title", ""),
            "summary": row.get("summary", ""),
            "entities": [],
            "mood_delta": load_json(row.get("mood_delta"), {}),
            "world_delta": load_json(row.get("world_delta"), {}),
            "visibility": load_json(row.get("visibility"), {}),
            "importance": float(row.get("importance", 0.5) or 0.5),
            "sensitivity": row.get("sensitivity", "normal"),
            "caused_by": load_json(row.get("caused_by"), []),
            "effects": load_json(row.get("effects"), []),
            "tags": load_json(row.get("tags"), []),
            "raw_ref": load_json(row.get("raw_ref"), {}),
            "scope": row.get("scope") or "world",
        }

    @staticmethod
    def _mysql_datetime(value: Any) -> str:
        """Return a MySQL DATETIME-compatible string.

        Args:
            value: ISO datetime string or other value.

        Returns:
            MySQL DATETIME text in ``YYYY-MM-DD HH:MM:SS`` form.
        """
        value = str(value or "").strip()
        if not value:
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return value.replace("T", " ")[:19]





def _terms(text: str) -> list[str]:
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


def _count_terms(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for term in _terms(text):
        counts[term] = counts.get(term, 0) + 1
    return counts
