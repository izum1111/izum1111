"""Append-only proactive decision audit log."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .storage import JsonStore, stable_id


class ProactiveAuditLog:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("proactive")

    def ensure_defaults(self) -> None:
        path = self.store.path("proactive", "audit_log.jsonl")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def record(
        self,
        *,
        candidate: dict[str, Any],
        action: str,
        decision: dict[str, Any] | None = None,
        reason: str = "",
        target_session_id: str = "",
    ) -> dict[str, Any]:
        self.ensure_defaults()
        now = datetime.now()
        row = {
            "id": stable_id(
                "pa",
                candidate.get("id", ""),
                action,
                now.isoformat(timespec="seconds"),
                length=20,
            ),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "created_at": now.isoformat(timespec="seconds"),
            "candidate_id": candidate.get("id", ""),
            "source_ids": candidate.get("source_ids", []),
            "action": action,
            "reason": reason or (decision or {}).get("reason", ""),
            "decision": decision or {},
            "target_session_id": target_session_id
            or candidate.get("target_session_id", ""),
            "candidate": {
                "id": candidate.get("id", ""),
                "title": candidate.get("title", ""),
                "message_seed": candidate.get("message_seed", ""),
                "intent": candidate.get("intent", ""),
                "source": candidate.get("source", ""),
                "source_ids": candidate.get("source_ids", []),
                "importance": candidate.get("importance", 0),
                "urgency": candidate.get("urgency", 0),
                "visibility": candidate.get("visibility", {}),
                "sensitivity": candidate.get("sensitivity", "normal"),
            },
        }
        self.store.append_jsonl("proactive", "audit_log.jsonl", row=row)
        return row

    def recent(self, limit: int = 40) -> list[dict[str, Any]]:
        self.ensure_defaults()
        rows = self.store.read_jsonl("proactive", "audit_log.jsonl")
        return rows[-max(1, min(limit, 200)) :][::-1]
