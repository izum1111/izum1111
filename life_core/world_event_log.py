"""Unified event log for world facts and visible state changes."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from .storage import JsonStore, stable_id

logger = logging.getLogger(__name__)

SENSITIVITY_ORDER = {
    "public": 0,
    "normal": 1,
    "private": 2,
    "secret": 3,
    "unsafe": 4,
}


ROLE_LIMITS = {
    "admin": 4,
    "owner": 3,
    "friend": 1,
    "group_member": 0,
    "unknown": 0,
}


class WorldEventLog:
    """Append-only world fact ledger with simple date/entity indexes."""

    MYSQL_MIGRATION_VERSION = "world-events-jsonl-import-v1"

    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("events_log")
        self._mysql = None
        self._mysql_migrated = False

    def ensure_defaults(self) -> None:
        self.store.ensure_dir("events_log")
        self.store.ensure_json("events_log", "daily_index.json", default={})
        self.store.ensure_json("events_log", "entity_index.json", default={})
        self.store.ensure_json("events_log", "causal_links.json", default={})
        path = self.store.path("events_log", "world_events.jsonl")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def record(
        self,
        *,
        source: str,
        event_type: str,
        title: str,
        summary: str = "",
        date: str = "",
        time: str = "",
        entities: list[dict[str, Any]] | None = None,
        mood_delta: dict[str, Any] | None = None,
        world_delta: dict[str, Any] | None = None,
        visibility: dict[str, bool] | None = None,
        importance: float = 0.5,
        sensitivity: str = "normal",
        caused_by: list[str] | None = None,
        effects: list[str] | None = None,
        tags: list[str] | None = None,
        raw_ref: dict[str, Any] | None = None,
        event_id: str = "",
    ) -> dict[str, Any]:
        self.ensure_defaults()
        now = datetime.now()
        date = self._date_or_today(date, now)
        time = self._time_or_now(time, now)
        sensitivity = self._normalize_sensitivity(sensitivity)
        visibility = self._normalize_visibility(visibility, sensitivity)
        entities = [self._normalize_entity(item) for item in (entities or [])]
        entities = [item for item in entities if item.get("id") or item.get("name")]
        tags = [str(tag) for tag in (tags or []) if str(tag or "").strip()]
        event_id = event_id or stable_id(
            "world_event",
            date,
            time,
            source,
            event_type,
            title,
            summary,
            raw_ref or {},
            length=20,
        )
        row = {
            "id": event_id,
            "date": date,
            "time": time,
            "created_at": now.isoformat(timespec="seconds"),
            "source": str(source or "system"),
            "type": str(event_type or "event"),
            "title": str(title or "世界事件"),
            "summary": str(summary or title or ""),
            "entities": entities,
            "mood_delta": mood_delta or {},
            "world_delta": world_delta or {},
            "visibility": visibility,
            "importance": round(max(0.0, min(1.0, self._as_float(importance, 0.5))), 3),
            "sensitivity": sensitivity,
            "caused_by": [str(item) for item in (caused_by or []) if item],
            "effects": [str(item) for item in (effects or []) if item],
            "tags": list(dict.fromkeys(tags)),
            "raw_ref": raw_ref or {},
        }
        mysql = self._mysql_backend()
        if mysql:
            if not self._mysql_migrated:
                self._migrate_jsonl_to_mysql(mysql)
                self._mysql_migrated = True
            try:
                mysql.add_world_event(row)
                try:
                    if not self._event_exists(event_id):
                        self.store.append_jsonl(
                            "events_log", "world_events.jsonl", row=row
                        )
                        self._index(row)
                except Exception:
                    pass
                return row
            except Exception as exc:
                logger.warning(
                    "[WorldEventLog] MySQL write failed, using JSONL fallback: %s",
                    exc,
                )
        if not self._event_exists(event_id):
            self.store.append_jsonl("events_log", "world_events.jsonl", row=row)
            self._index(row)
        return row

    def list_events(
        self,
        *,
        date: str = "",
        limit: int = 100,
        source: str = "",
        entity_id: str = "",
        min_importance: float | None = None,
        role: str = "owner",
        include_hidden: bool = False,
    ) -> list[dict[str, Any]]:
        self.ensure_defaults()
        mysql = self._mysql_backend()
        rows = None
        if mysql:
            self._migrate_jsonl_to_mysql(mysql)
            try:
                rows = mysql.world_events(
                    date=date,
                    source=source,
                    entity_id=entity_id,
                    min_importance=min_importance,
                    limit=1000,
                    scope="world",
                )
            except Exception as exc:
                logger.warning(
                    "[WorldEventLog] MySQL read failed, JSONL fallback active: %s", exc
                )
                rows = None
            if rows is not None and not rows:
                jsonl_check = list(
                    self.store.read_jsonl("events_log", "world_events.jsonl")
                )
                if jsonl_check:
                    logger.warning(
                        "[WorldEventLog] MySQL returned empty but JSONL has %d events, "
                        "possible consistency issue",
                        len(jsonl_check),
                    )
        if rows is None:
            rows = self.store.read_jsonl("events_log", "world_events.jsonl")
        out = []
        for row in rows:
            if date and row.get("date") != date:
                continue
            if source and row.get("source") != source:
                continue
            if entity_id and not self._row_has_entity(row, entity_id):
                continue
            if (
                min_importance is not None
                and self._as_float(row.get("importance"), 0) < min_importance
            ):
                continue
            if not include_hidden and not self.is_visible(row, role):
                continue
            out.append(row)
        out.sort(
            key=lambda item: (
                item.get("date", ""),
                item.get("time", ""),
                item.get("id", ""),
            ),
            reverse=True,
        )
        return out[: max(1, min(int(limit or 100), 1000))]

    def top_events(
        self, date: str, limit: int = 8, role: str = "owner"
    ) -> list[dict[str, Any]]:
        rows = self.list_events(date=date, limit=300, role=role)
        rows.sort(
            key=lambda item: (
                self._as_float(item.get("importance"), 0),
                item.get("time", ""),
            ),
            reverse=True,
        )
        return rows[: max(1, min(limit, 50))]

    def related_events(
        self,
        query: str = "",
        *,
        date: str = "",
        limit: int = 12,
        role: str = "owner",
    ) -> list[dict[str, Any]]:
        query = str(query or "").strip().lower()
        if not query:
            return self.top_events(date or self._today(), limit=limit, role=role)
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in self.list_events(date=date, limit=1000, role=role):
            haystack = " ".join(
                [
                    str(row.get("title", "")),
                    str(row.get("summary", "")),
                    " ".join(str(tag) for tag in row.get("tags", []) or []),
                    " ".join(
                        str(ent.get("name", ""))
                        for ent in row.get("entities", [])
                        if isinstance(ent, dict)
                    ),
                    " ".join(
                        str(ent.get("id", ""))
                        for ent in row.get("entities", [])
                        if isinstance(ent, dict)
                    ),
                ]
            ).lower()
            score = self._as_float(row.get("importance"), 0.5)
            for token in self._terms(query):
                if token and token in haystack:
                    score += 0.35
            if score > self._as_float(row.get("importance"), 0.5):
                scored.append((score, row))
        scored.sort(
            key=lambda item: (
                item[0],
                item[1].get("date", ""),
                item[1].get("time", ""),
            ),
            reverse=True,
        )
        return [row for _, row in scored[: max(1, min(limit, 100))]]

    def is_visible(self, row: dict[str, Any], role: str = "owner") -> bool:
        sensitivity = self._normalize_sensitivity(row.get("sensitivity", "normal"))
        role = self._normalize_role(role)
        if sensitivity == "unsafe" and role != "admin":
            return False
        if SENSITIVITY_ORDER[sensitivity] > ROLE_LIMITS.get(role, 0):
            return False
        visibility = (
            row.get("visibility") if isinstance(row.get("visibility"), dict) else {}
        )
        if role == "admin":
            return True
        if role == "owner":
            return bool(visibility.get("owner", True))
        if role == "friend":
            return bool(visibility.get("friend", sensitivity in {"public", "normal"}))
        if role == "group_member":
            return bool(visibility.get("group", sensitivity == "public"))
        return bool(visibility.get("public", sensitivity == "public"))

    def record_snapshot(self, snapshot: Any) -> list[dict[str, Any]]:
        data = (
            snapshot.to_dict() if hasattr(snapshot, "to_dict") else dict(snapshot or {})
        )
        date = str(data.get("date") or self._today())
        rows = [
            self.record(
                source="simulator",
                event_type="daily_snapshot_created",
                title="生成每日生活快照",
                summary=f"生成 {date} 的生活快照，包含 {len(data.get('timeline', []) or [])} 个时间块。",
                date=date,
                time="00:00",
                importance=0.42,
                sensitivity="normal",
                tags=["snapshot", "daily"],
                raw_ref={"module": "simulator", "file": f"daily_snapshots/{date}.json"},
                event_id=stable_id("evt_snapshot", date, length=20),
            )
        ]
        for item in data.get("events", []) or []:
            if not isinstance(item, dict):
                continue
            rows.append(
                self.record(
                    source="simulator",
                    event_type=str(item.get("kind") or "daily_event"),
                    title=str(item.get("title") or item.get("kind") or "日常事件"),
                    summary=str(item.get("description") or item.get("summary") or ""),
                    date=date,
                    entities=self._entities_from_refs(item),
                    importance=0.52,
                    sensitivity=self._sensitivity_from_tags(item.get("tags", [])),
                    tags=["daily_event", str(item.get("kind") or "")],
                    raw_ref={"module": "simulator", "record_id": item.get("id", "")},
                    event_id=stable_id(
                        "evt_snapshot_event",
                        date,
                        item.get("id", ""),
                        item.get("description", ""),
                        length=20,
                    ),
                )
            )
        for item in data.get("money_changes", []) or []:
            if not isinstance(item, dict):
                continue
            amount = self._as_float(item.get("amount"), 0)
            if abs(amount) < 100 and item.get("source") == "daily_baseline":
                continue
            rows.append(
                self.record(
                    source="economy",
                    event_type="ledger_entry_created",
                    title=str(
                        item.get("description") or item.get("category") or "流水变化"
                    ),
                    summary=f"金额 {amount:+.0f}，分类 {item.get('category', '')}。",
                    date=str(item.get("date") or date),
                    world_delta={"balance": amount},
                    importance=max(0.35, min(0.85, abs(amount) / 8000 + 0.35)),
                    sensitivity="private" if abs(amount) >= 2000 else "normal",
                    tags=["money", str(item.get("category") or "")],
                    raw_ref={
                        "module": "economy",
                        "file": "economy/ledger.json",
                        "record_id": item.get("id", ""),
                    },
                    event_id=stable_id(
                        "evt_ledger", item.get("id", ""), date, length=20
                    ),
                )
            )
        return rows

    def ingest_history_row(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        if not isinstance(row, dict):
            return []
        date = str(row.get("date") or self._today())
        history_id = str(row.get("id") or stable_id("history", date, row))
        applied = row.get("applied") if isinstance(row.get("applied"), dict) else {}
        changes = row.get("changes") if isinstance(row.get("changes"), dict) else {}
        out: list[dict[str, Any]] = []

        def add(
            kind: str,
            title: str,
            summary: str,
            item: dict[str, Any] | None = None,
            **extra,
        ) -> None:
            item = item or {}
            out.append(
                self.record(
                    source=extra.pop("source", kind.split("_", 1)[0]),
                    event_type=kind,
                    title=title,
                    summary=summary,
                    date=str(item.get("date") or date),
                    entities=extra.pop("entities", self._entities_from_refs(item)),
                    tags=extra.pop("tags", [kind]),
                    raw_ref={
                        "module": "world_history",
                        "record_id": history_id,
                        "item_id": item.get("id", ""),
                    },
                    event_id=stable_id(
                        "evt_history",
                        history_id,
                        kind,
                        item.get("id", ""),
                        title,
                        length=20,
                    ),
                    **extra,
                )
            )

        for item in applied.get("npc_updates", []) or []:
            if isinstance(item, dict):
                add(
                    "npc_updated",
                    f"{item.get('name') or item.get('id') or 'NPC'} 的状态变化",
                    " ".join(
                        str(item.get(k, "")) for k in ("current_state", "recent_story")
                    ).strip(),
                    item,
                    source="npc",
                    entities=[
                        {
                            "kind": "npc",
                            "id": item.get("id", ""),
                            "name": item.get("name", ""),
                        }
                    ],
                    importance=0.58,
                    sensitivity="normal",
                    tags=["npc", "relationship"],
                )
        for item in applied.get("npc_storylines", []) or []:
            if isinstance(item, dict):
                add(
                    "npc_daily_story",
                    f"{item.get('name') or item.get('npc_id') or 'NPC'} 的日常片段",
                    " ".join(
                        str(item.get(k, "")) for k in ("state", "story", "dialogue")
                    ).strip(),
                    item,
                    source="npc",
                    entities=[
                        {
                            "kind": "npc",
                            "id": item.get("npc_id", ""),
                            "name": item.get("name", ""),
                        }
                    ],
                    importance=self._as_float(item.get("importance"), 0.5),
                    sensitivity="normal",
                    tags=list(set(["npc", "daily"] + (item.get("tags", []) or []))),
                )
        for item in applied.get("goal_updates", []) or []:
            if isinstance(item, dict):
                add(
                    "goal_updated",
                    f"目标变化：{item.get('name') or item.get('id') or '未命名目标'}",
                    str(item.get("progress_note") or item.get("note") or ""),
                    item,
                    source="goal",
                    entities=[
                        {
                            "kind": "goal",
                            "id": item.get("id", ""),
                            "name": item.get("name", ""),
                        }
                    ],
                    importance=0.62,
                    sensitivity="normal",
                    tags=["goal", str(item.get("kind") or "")],
                )
        for item in applied.get("goal_lifecycle", []) or []:
            if isinstance(item, dict):
                add(
                    "goal_lifecycle_changed",
                    f"目标状态：{item.get('name') or item.get('goal_id')}",
                    f"{item.get('from', '')} -> {item.get('to', '')}。{item.get('note', '')}",
                    item,
                    source="goal",
                    entities=[
                        {
                            "kind": "goal",
                            "id": item.get("goal_id", ""),
                            "name": item.get("name", ""),
                        }
                    ],
                    importance=self._as_float(item.get("importance"), 0.65),
                    sensitivity="normal",
                    tags=["goal", "lifecycle", str(item.get("to") or "")],
                )
        for item in applied.get("asset_updates", []) or []:
            if isinstance(item, dict):
                add(
                    "asset_updated",
                    f"物品变化：{item.get('name') or item.get('asset_id') or item.get('id')}",
                    str(item.get("reason") or item.get("status") or ""),
                    item,
                    source="asset",
                    entities=[
                        {
                            "kind": "asset",
                            "id": item.get("asset_id") or item.get("id", ""),
                            "name": item.get("name", ""),
                        }
                    ],
                    importance=0.55,
                    sensitivity="normal",
                    tags=["asset", str(item.get("kind") or "")],
                )
        for item in applied.get("opportunities", []) or []:
            if isinstance(item, dict):
                add(
                    "opportunity_created",
                    f"出现机会：{item.get('title') or item.get('id')}",
                    str(item.get("description") or ""),
                    item,
                    source="opportunity",
                    entities=[
                        {
                            "kind": "opportunity",
                            "id": item.get("id", ""),
                            "name": item.get("title", ""),
                        }
                    ],
                    world_delta={
                        "income": item.get("income", 0),
                        "cost": item.get("cost", 0),
                        "fatigue": item.get("fatigue", 0),
                    },
                    importance=max(
                        0.45,
                        min(
                            0.85,
                            self._as_float(item.get("desire"), 0.4) * 0.4
                            + self._as_float(item.get("pressure"), 0.2) * 0.35
                            + 0.25,
                        ),
                    ),
                    sensitivity="normal",
                    tags=["opportunity", str(item.get("kind") or "")],
                )
        for item in applied.get("opportunity_decisions", []) or []:
            if isinstance(item, dict):
                opp = (
                    item.get("opportunity")
                    if isinstance(item.get("opportunity"), dict)
                    else {}
                )
                action = str(item.get("action") or "")
                add(
                    f"opportunity_{action or 'decided'}",
                    f"{self._action_cn(action)}机会：{opp.get('title') or item.get('title') or item.get('id')}",
                    str(item.get("reason") or item.get("description") or ""),
                    item,
                    source="opportunity",
                    entities=[
                        {
                            "kind": "opportunity",
                            "id": opp.get("id", ""),
                            "name": opp.get("title", ""),
                        }
                    ],
                    importance=0.68 if action in {"accepted", "declined"} else 0.5,
                    sensitivity="normal",
                    tags=["opportunity", "choice", action, str(opp.get("kind") or "")],
                )
        for item in applied.get("ledger_entries", []) or []:
            if isinstance(item, dict):
                amount = self._as_float(item.get("amount"), 0)
                add(
                    "balance_changed",
                    str(item.get("description") or item.get("category") or "余额变化"),
                    f"金额 {amount:+.0f}，来源 {item.get('source', '')}。",
                    item,
                    source="economy",
                    world_delta={"balance": amount},
                    importance=max(0.38, min(0.85, abs(amount) / 8000 + 0.35)),
                    sensitivity="private" if abs(amount) >= 2000 else "normal",
                    tags=["money", str(item.get("category") or "")],
                )
        for item in applied.get("consequences", []) or []:
            if isinstance(item, dict):
                add(
                    "consequence_added",
                    f"余韵：{item.get('kind') or 'afterglow'}",
                    str(item.get("text") or ""),
                    item,
                    source="consequence",
                    importance=self._as_float(item.get("intensity"), 0.45),
                    sensitivity=self._sensitivity_from_tags(item.get("tags", [])),
                    tags=["consequence"] + (item.get("tags", []) or []),
                )
        for item in applied.get("rest_recovery", []) or []:
            if isinstance(item, dict) and item.get("applied"):
                add(
                    "rest_recovery_applied",
                    "休息恢复",
                    str(item.get("reason") or "今天有恢复性留白。"),
                    item,
                    source="work",
                    mood_delta={"energy": item.get("rest_quality", 0)},
                    importance=0.58 if item.get("forced_rest") else 0.4,
                    sensitivity="normal",
                    tags=["rest", "fatigue"],
                )
        if changes.get("rumors"):
            for item in changes.get("rumors", []) or []:
                if isinstance(item, dict):
                    add(
                        "rumor_added",
                        str(item.get("title") or "传闻"),
                        str(item.get("text") or ""),
                        item,
                        source="world_tick",
                        importance=self._as_float(item.get("importance"), 0.42),
                        sensitivity="public",
                        tags=["rumor"],
                    )
        return out

    def rebuild_indexes(self) -> dict[str, Any]:
        self.ensure_defaults()
        daily: dict[str, list[str]] = {}
        entity: dict[str, list[str]] = {}
        causal: dict[str, list[str]] = {}
        count = 0
        for row in self.store.read_jsonl("events_log", "world_events.jsonl"):
            count += 1
            event_id = str(row.get("id") or "")
            if not event_id:
                continue
            daily.setdefault(str(row.get("date") or ""), []).append(event_id)
            for ent in row.get("entities", []) or []:
                if not isinstance(ent, dict):
                    continue
                key = self._entity_key(ent)
                if key:
                    entity.setdefault(key, []).append(event_id)
            for parent in row.get("caused_by", []) or []:
                causal.setdefault(str(parent), []).append(event_id)
        self.store.write_json("events_log", "daily_index.json", data=daily)
        self.store.write_json("events_log", "entity_index.json", data=entity)
        self.store.write_json("events_log", "causal_links.json", data=causal)
        return {
            "ok": True,
            "events": count,
            "dates": len(daily),
            "entities": len(entity),
        }

    def _index(self, row: dict[str, Any]) -> None:
        event_id = str(row.get("id") or "")
        date = str(row.get("date") or "")
        daily = self.store.read_json("events_log", "daily_index.json", default={})
        if not isinstance(daily, dict):
            daily = {}
        if event_id and event_id not in daily.setdefault(date, []):
            daily[date].append(event_id)
        self.store.write_json("events_log", "daily_index.json", data=daily)

        entity = self.store.read_json("events_log", "entity_index.json", default={})
        if not isinstance(entity, dict):
            entity = {}
        for ent in row.get("entities", []) or []:
            if not isinstance(ent, dict):
                continue
            key = self._entity_key(ent)
            if key and event_id not in entity.setdefault(key, []):
                entity[key].append(event_id)
        self.store.write_json("events_log", "entity_index.json", data=entity)

        causal = self.store.read_json("events_log", "causal_links.json", default={})
        if not isinstance(causal, dict):
            causal = {}
        for parent in row.get("caused_by", []) or []:
            if parent and event_id not in causal.setdefault(str(parent), []):
                causal[str(parent)].append(event_id)
        self.store.write_json("events_log", "causal_links.json", data=causal)

    def _event_exists(self, event_id: str) -> bool:
        if not event_id:
            return False
        mysql = self._mysql_backend()
        if mysql:
            try:
                existing = mysql.world_events(limit=1000, scope="world")
                for row in existing:
                    if isinstance(row, dict) and row.get("id") == event_id:
                        return True
            except Exception:
                pass
        for row in self.store.read_jsonl("events_log", "world_events.jsonl"):
            if isinstance(row, dict) and row.get("id") == event_id:
                return True
        return False

    def _write_mysql_event(self, row: dict[str, Any]) -> None:
        """Best-effort write of one event to the optional MySQL backend.

        Args:
            row: JSONL-shaped world event row.
        """
        mysql = self._mysql_backend()
        if not mysql:
            return
        try:
            if not self._mysql_migrated:
                self._migrate_jsonl_to_mysql(mysql)
                self._mysql_migrated = True
            mysql.add_world_event(row)
        except Exception as exc:
            logger.warning(
                "[WorldEventLog] MySQL write failed, JSONL fallback active: %s", exc
            )

    def _mysql_backend(self):
        """Return an available MySQL backend for world events.

        Returns:
            A configured ``MySQLBackend`` instance, or ``None``.
        """
        try:
            from .rag_backend import MySQLBackend, _load_config
        except ImportError:
            return None
        config = _load_config(self._runtime_get)
        if not config.enabled:
            return None
        if self._mysql is None:
            self._mysql = MySQLBackend(
                config, Path(__file__).with_name("rag_schema.sql")
            )
        self._mysql.config = config
        try:
            self._mysql.ensure_schema()
            if self._mysql.available():
                return self._mysql
        except Exception as exc:
            logger.warning(
                "[WorldEventLog] MySQL unavailable, JSONL fallback active: %s", exc
            )
        return None

    def _migrate_jsonl_to_mysql(self, mysql) -> None:
        """Import existing JSONL world events into MySQL once.

        Args:
            mysql: Ready ``MySQLBackend`` instance.
        """
        if mysql.has_migration(self.MYSQL_MIGRATION_VERSION):
            return
        imported = 0
        for row in self.store.read_jsonl("events_log", "world_events.jsonl"):
            if isinstance(row, dict):
                mysql.add_world_event({**row, "scope": row.get("scope") or "world"})
                imported += 1
        mysql.mark_migration(
            self.MYSQL_MIGRATION_VERSION,
            [f"imported {imported} jsonl world events"],
        )

    def _read_runtime(self) -> dict:
        """Load runtime config from settings.

        Returns:
            Runtime config dictionary.
        """
        settings = self.store.read_json("settings.json", default={})
        return settings.get("runtime_config", {}) if isinstance(settings, dict) else {}

    def _runtime_get(self, path: str, default=None):
        """Read a runtime config path.

        Args:
            path: Dot-separated config path.
            default: Fallback value.

        Returns:
            Resolved config value.
        """
        try:
            from ..plugin_settings import get_path
        except ImportError:
            from plugin_settings import get_path

        return get_path(self._read_runtime(), path, default)

    def _row_has_entity(self, row: dict[str, Any], entity_id: str) -> bool:
        entity_id = str(entity_id)
        return any(
            isinstance(ent, dict)
            and (
                str(ent.get("id") or "") == entity_id
                or str(ent.get("name") or "") == entity_id
            )
            for ent in row.get("entities", []) or []
        )

    def _entities_from_refs(self, data: dict[str, Any]) -> list[dict[str, str]]:
        refs = data.get("refs") if isinstance(data.get("refs"), dict) else {}
        entities = []
        for key, kind in (
            ("npc_id", "npc"),
            ("goal_id", "goal"),
            ("asset_id", "asset"),
            ("opportunity_id", "opportunity"),
            ("location_id", "location"),
        ):
            value = data.get(key) or refs.get(key)
            if value:
                entities.append(
                    {
                        "kind": kind,
                        "id": str(value),
                        "name": str(data.get("name") or data.get("title") or ""),
                    }
                )
        return entities

    def _entity_key(self, ent: dict[str, Any]) -> str:
        kind = str(ent.get("kind") or "entity")
        entity_id = str(ent.get("id") or ent.get("name") or "")
        return f"{kind}:{entity_id}" if entity_id else ""

    def _normalize_entity(self, item: dict[str, Any]) -> dict[str, str]:
        if not isinstance(item, dict):
            return {}
        return {
            "kind": str(item.get("kind") or "entity"),
            "id": str(item.get("id") or ""),
            "name": str(item.get("name") or ""),
        }

    def _normalize_visibility(
        self, visibility: dict[str, bool] | None, sensitivity: str
    ) -> dict[str, bool]:
        if isinstance(visibility, dict):
            return {
                "public": bool(
                    visibility.get("public", visibility.get("group", False))
                ),
                "owner": bool(visibility.get("owner", True)),
                "friend": bool(
                    visibility.get("friend", sensitivity in {"public", "normal"})
                ),
                "group": bool(visibility.get("group", sensitivity == "public")),
                "private": bool(
                    visibility.get("private", sensitivity in {"private", "secret"})
                ),
            }
        return {
            "public": sensitivity == "public",
            "owner": sensitivity != "unsafe",
            "friend": sensitivity in {"public", "normal"},
            "group": sensitivity == "public",
            "private": sensitivity in {"private", "secret"},
        }

    def _normalize_sensitivity(self, value: Any) -> str:
        value = str(value or "normal").strip().lower()
        return value if value in SENSITIVITY_ORDER else "normal"

    def _normalize_role(self, role: str) -> str:
        role = str(role or "unknown").strip().lower()
        aliases = {
            "group": "group_member",
            "member": "group_member",
            "private": "owner",
        }
        role = aliases.get(role, role)
        return role if role in ROLE_LIMITS else "unknown"

    def _sensitivity_from_tags(self, tags: Any) -> str:
        tags = {str(tag).lower() for tag in (tags if isinstance(tags, list) else [])}
        if {"unsafe", "danger"} & tags:
            return "unsafe"
        if {"secret"} & tags:
            return "secret"
        if {"money", "health", "dream", "private"} & tags:
            return "private"
        if {"rumor", "weather", "public"} & tags:
            return "public"
        return "normal"

    def _terms(self, query: str) -> list[str]:
        text = query.lower()
        for ch in "，。！？、；：,.!?;:()[]{}<>\"'":
            text = text.replace(ch, " ")
        return [part for part in text.split() if part]

    def _date_or_today(self, value: str, now: datetime) -> str:
        value = str(value or "").strip()
        try:
            datetime.strptime(value, "%Y-%m-%d")
            return value
        except ValueError:
            return now.strftime("%Y-%m-%d")

    def _time_or_now(self, value: str, now: datetime) -> str:
        value = str(value or "").strip()
        if len(value) >= 5 and value[2:3] == ":":
            return value[:5]
        return now.strftime("%H:%M")

    def _today(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _as_float(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _action_cn(self, action: str) -> str:
        return {"accepted": "接受", "declined": "放弃", "deferred": "搁置"}.get(
            action, "处理"
        )
