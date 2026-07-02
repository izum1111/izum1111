"""Proactive candidate pool generated from world events."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .storage import JsonStore, stable_id
from .world_event_log import WorldEventLog


class ProactiveCandidatePool:
    """Create and maintain auditable proactive message candidates."""

    def __init__(self, store: JsonStore, events: WorldEventLog):
        self.store = store
        self.events = events
        self.store.ensure_dir("proactive")

    def ensure_defaults(self) -> None:
        self.store.ensure_dir("proactive")
        self.store.ensure_json("proactive", "candidates.json", default=[])

    def generate_from_events(
        self,
        *,
        date: str | None = None,
        target_user_id: str = "",
        target_session_id: str = "",
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        self.ensure_defaults()
        date = date or datetime.now().strftime("%Y-%m-%d")
        existing = self.list(limit=500, include_inactive=True)
        existing_sources = {
            str(source_id)
            for item in existing
            for source_id in (
                item.get("source_ids", [])
                if isinstance(item.get("source_ids"), list)
                else []
            )
        }
        created: list[dict[str, Any]] = []
        for event in self.events.top_events(date, limit=limit * 3, role="owner"):
            event_id = str(event.get("id") or "")
            if not event_id or event_id in existing_sources:
                continue
            if not self._event_can_seed(event):
                continue
            candidate = self._candidate_from_event(
                event,
                target_user_id=target_user_id,
                target_session_id=target_session_id,
            )
            self.upsert(candidate)
            created.append(candidate)
            if len(created) >= limit:
                break
        return created

    def list(
        self,
        *,
        status: str = "",
        limit: int = 80,
        include_inactive: bool = False,
    ) -> list[dict[str, Any]]:
        self.ensure_defaults()
        rows = self.store.read_json("proactive", "candidates.json", default=[])
        if not isinstance(rows, list):
            return []
        if status:
            rows = [
                row
                for row in rows
                if isinstance(row, dict) and row.get("status") == status
            ]
        elif not include_inactive:
            rows = [
                row
                for row in rows
                if isinstance(row, dict)
                and row.get("status", "pending") in {"pending", "approved", "deferred"}
            ]
        rows.sort(
            key=lambda item: (item.get("created_at", ""), item.get("importance", 0)),
            reverse=True,
        )
        return rows[: max(1, min(limit, 500))]

    def pending(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.list(status="pending", limit=limit)

    def upsert(self, candidate: dict[str, Any]) -> dict[str, Any]:
        self.ensure_defaults()
        rows = self.store.read_json("proactive", "candidates.json", default=[])
        if not isinstance(rows, list):
            rows = []
        candidate = self._normalize(candidate)
        replaced = False
        for idx, row in enumerate(rows):
            if isinstance(row, dict) and row.get("id") == candidate.get("id"):
                rows[idx] = {**row, **candidate}
                replaced = True
                break
        if not replaced:
            rows.append(candidate)
        rows = rows[-500:]
        self.store.write_json("proactive", "candidates.json", data=rows)
        return candidate

    def update_status(
        self,
        candidate_id: str,
        status: str,
        *,
        reason: str = "",
        review: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        rows = self.store.read_json("proactive", "candidates.json", default=[])
        if not isinstance(rows, list):
            return None
        updated = None
        now = datetime.now().isoformat(timespec="seconds")
        for row in rows:
            if isinstance(row, dict) and row.get("id") == candidate_id:
                row["status"] = status
                row["updated_at"] = now
                if reason:
                    row["status_reason"] = reason
                if review is not None:
                    row["review"] = review
                updated = row
                break
        if updated is not None:
            self.store.write_json("proactive", "candidates.json", data=rows[-500:])
        return updated

    def _candidate_from_event(
        self,
        event: dict[str, Any],
        *,
        target_user_id: str,
        target_session_id: str,
    ) -> dict[str, Any]:
        now = datetime.now()
        importance = self._as_float(event.get("importance"), 0.5)
        source = str(event.get("source") or "world_event")
        intent = self._intent_for_event(event)
        emotional_value = self._emotional_value(event)
        disturbance_risk = 0.28 if importance < 0.65 else 0.18
        privacy_risk = self._privacy_risk(event)
        local_score = round(
            max(
                0.0,
                min(
                    1.0,
                    importance * 0.42
                    + emotional_value * 0.32
                    + (1.0 - disturbance_risk) * 0.14
                    + (1.0 - privacy_risk) * 0.12,
                ),
            ),
            3,
        )
        title = str(event.get("title") or "想分享一件小事")
        seed = self._message_seed(event)
        return {
            "id": stable_id(
                "pc", event.get("id", ""), target_user_id, target_session_id, length=20
            ),
            "created_at": now.isoformat(timespec="seconds"),
            "date": str(event.get("date") or now.strftime("%Y-%m-%d")),
            "source": source,
            "source_ids": [event.get("id", "")],
            "target_user_id": str(target_user_id or ""),
            "target_session_id": str(target_session_id or ""),
            "title": title,
            "message_seed": seed,
            "intent": intent,
            "importance": importance,
            "urgency": self._urgency_for_event(event),
            "emotional_value": emotional_value,
            "disturbance_risk": disturbance_risk,
            "privacy_risk": privacy_risk,
            "repeat_risk": 0.18,
            "visibility": event.get(
                "visibility", {"owner": True, "friend": True, "group": False}
            ),
            "sensitivity": event.get("sensitivity", "normal"),
            "status": "pending",
            "review": {
                "local_score": local_score,
                "llm_decision": "",
                "reason": "from_world_event",
            },
            "event_preview": {
                "title": event.get("title", ""),
                "summary": event.get("summary", ""),
                "source": event.get("source", ""),
                "type": event.get("type", ""),
            },
        }

    def _normalize(self, candidate: dict[str, Any]) -> dict[str, Any]:
        item = dict(candidate or {})
        now = datetime.now().isoformat(timespec="seconds")
        item.setdefault(
            "id",
            stable_id(
                "pc",
                now,
                item.get("title", ""),
                item.get("message_seed", ""),
                length=20,
            ),
        )
        item.setdefault("created_at", now)
        item.setdefault(
            "date",
            item.get("created_at", "")[:10] or datetime.now().strftime("%Y-%m-%d"),
        )
        item.setdefault("status", "pending")
        item.setdefault("source_ids", [])
        item.setdefault("visibility", {"owner": True, "friend": True, "group": False})
        item.setdefault("sensitivity", "normal")
        item.setdefault("review", {"local_score": 0.0})
        for key in (
            "importance",
            "urgency",
            "emotional_value",
            "disturbance_risk",
            "privacy_risk",
            "repeat_risk",
        ):
            item[key] = round(max(0.0, min(1.0, self._as_float(item.get(key), 0.0))), 3)
        return item

    def _event_can_seed(self, event: dict[str, Any]) -> bool:
        sensitivity = str(event.get("sensitivity") or "normal")
        if sensitivity in {"secret", "unsafe"}:
            return False
        if not self.events.is_visible(event, "owner"):
            return False
        importance = self._as_float(event.get("importance"), 0)
        source = str(event.get("source") or "")
        event_type = str(event.get("type") or "")
        if source in {"economy"} and importance < 0.55:
            return False
        return (
            importance >= 0.5
            or source in {"diary", "goal", "opportunity", "npc"}
            or "fatigue" in event_type
        )

    def _intent_for_event(self, event: dict[str, Any]) -> str:
        source = str(event.get("source") or "")
        event_type = str(event.get("type") or "")
        tags = set(event.get("tags", []) or [])
        if source == "consequence" or "rest" in tags or "fatigue" in event_type:
            return "report"
        if source == "goal":
            return "share"
        if source == "opportunity":
            return "share"
        if source == "npc":
            return "share"
        if source == "weather":
            return "report"
        return "share"

    def _message_seed(self, event: dict[str, Any]) -> str:
        title = str(event.get("title") or "有件小事")
        summary = str(event.get("summary") or "")
        source = str(event.get("source") or "")
        if source == "economy":
            return f"今天账本有点动静：{title}。"
        if source == "goal":
            return f"我今天又认真想了一下「{title.replace('目标变化：', '')}」。"
        if source == "opportunity":
            return f"今天有个安排让我想了一会儿：{title}。"
        if source == "npc":
            return f"今天身边人那边有点变化：{title}。"
        if source == "diary":
            return f"刚写完日记，里面有一小段我还想留在嘴边：{summary or title}"
        return summary or title

    def _urgency_for_event(self, event: dict[str, Any]) -> float:
        event_type = str(event.get("type") or "")
        importance = self._as_float(event.get("importance"), 0.5)
        if any(
            token in event_type for token in ("accepted", "declined", "rest", "fatigue")
        ):
            return max(0.25, min(0.75, importance))
        return max(0.05, min(0.45, importance * 0.45))

    def _emotional_value(self, event: dict[str, Any]) -> float:
        tags = {str(tag) for tag in (event.get("tags", []) or [])}
        source = str(event.get("source") or "")
        value = self._as_float(event.get("importance"), 0.5)
        if source in {"diary", "npc", "goal"}:
            value += 0.18
        if tags & {"rest", "fatigue", "goal", "choice", "npc"}:
            value += 0.12
        return max(0.0, min(1.0, value))

    def _privacy_risk(self, event: dict[str, Any]) -> float:
        sensitivity = str(event.get("sensitivity") or "normal")
        if sensitivity == "private":
            return 0.58
        if sensitivity == "normal":
            return 0.18
        if sensitivity == "public":
            return 0.05
        return 1.0

    def _as_float(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
