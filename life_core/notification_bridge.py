"""Notification bridge for proactivity.

This module detects important world changes and records them as notification
items.  It deliberately queues context for the existing proactive-message
bridge instead of sending chat messages directly.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any

from .storage import stable_id


class NotificationBridge:
    def __init__(self, life_core, plugin, config_value_fn):
        self.life_core = life_core
        self.plugin = plugin
        self.config_value = config_value_fn

    def check_and_notify(self, today: str | None = None) -> list[dict[str, Any]]:
        if not self.config_value("proactivity.event_notifications", True):
            return []
        today = today or datetime.now().strftime("%Y-%m-%d")
        changes = self._detect_changes(today)
        if not changes:
            return []

        seen = self._seen_ids()
        rows = []
        for change in changes:
            if change["id"] in seen:
                continue
            change["created_at"] = self._now()
            rows.append(change)
            seen.add(change["id"])

        if not rows:
            return []
        log = self.life_core.store.read_json("notification_log.json", default=[])
        if not isinstance(log, list):
            log = []
        log.extend(rows)
        self.life_core.store.write_json("notification_log.json", data=log[-200:])
        self._write_seen_ids(seen)
        for row in rows[:3]:
            self._queue_context(row)
        return rows

    def recent_log(self, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.life_core.store.read_json("notification_log.json", default=[])
        if not isinstance(rows, list):
            return []
        return rows[-limit:][::-1]

    def _detect_changes(self, today: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        rows.extend(
            self._opportunity_changes(today, "accepted", "opportunity_accepted")
        )
        rows.extend(
            self._opportunity_changes(today, "declined", "opportunity_declined")
        )
        rows.extend(self._goal_changes(today))
        rows.extend(self._music_milestones(today))
        rows.extend(self._weather_changes(today))
        rows.extend(self._schedule_tomorrow(today))
        return rows

    def _opportunity_changes(
        self, today: str, filename: str, kind: str
    ) -> list[dict[str, Any]]:
        data = self.life_core.store.read_json(
            "opportunities", f"{filename}.json", default=[]
        )
        if not isinstance(data, list):
            return []
        out = []
        for item in data[-12:]:
            if not isinstance(item, dict):
                continue
            when = str(item.get("accepted_at") or item.get("declined_at") or "")
            if when != today:
                continue
            title = str(item.get("title") or "这个机会")
            out.append(
                {
                    "id": stable_id("notification", kind, item.get("id", ""), today),
                    "date": today,
                    "type": kind,
                    "title": title,
                    "message": f"她{'接下了' if kind.endswith('accepted') else '推掉了'}「{title}」。",
                    "refs": {"opportunity_id": item.get("id", "")},
                    "severity": "normal",
                }
            )
        return out

    def _goal_changes(self, today: str) -> list[dict[str, Any]]:
        data = self.life_core.store.read_json("goals", "lifecycle_log.json", default=[])
        if not isinstance(data, list):
            return []
        out = []
        important_to = {"purchased", "dropped", "considering", "saving", "reserved"}
        for item in data[-12:]:
            if not isinstance(item, dict) or item.get("date") != today:
                continue
            to_state = str(item.get("to") or "")
            if to_state not in important_to:
                continue
            name = str(item.get("name") or "一个目标")
            message = self._goal_message(name, to_state)
            out.append(
                {
                    "id": stable_id(
                        "notification",
                        "goal_transition",
                        item.get("goal_id", ""),
                        to_state,
                        today,
                    ),
                    "date": today,
                    "type": "goal_transition",
                    "title": name,
                    "message": message,
                    "refs": {"goal_id": item.get("goal_id", "")},
                    "severity": "important"
                    if to_state in {"purchased", "dropped"}
                    else "normal",
                }
            )
        return out

    def _music_milestones(self, today: str) -> list[dict[str, Any]]:
        data = self.life_core.store.read_json("music", "milestones.json", default=[])
        if not isinstance(data, list):
            return []
        out = []
        for item in data[-12:]:
            if not isinstance(item, dict) or item.get("date") != today:
                continue
            title = str(item.get("title") or "音乐里程碑")
            out.append(
                {
                    "id": stable_id(
                        "notification", "music_milestone", item.get("id", ""), today
                    ),
                    "date": today,
                    "type": "music_milestone",
                    "title": title,
                    "message": str(item.get("text") or title),
                    "refs": {"milestone_id": item.get("id", "")},
                    "severity": "normal",
                }
            )
        return out

    def _weather_changes(self, today: str) -> list[dict[str, Any]]:
        weather_mgr = getattr(self.life_core, "weather", None)
        if weather_mgr is None:
            return []
        weather = weather_mgr.roll_weather(today)
        if not weather_mgr.is_extreme(weather):
            return []
        return [
            {
                "id": stable_id("notification", "extreme_weather", today, weather),
                "date": today,
                "type": "extreme_weather",
                "title": weather,
                "message": f"今天是{weather}，外面的安排会被天气压住。",
                "refs": {},
                "severity": "important",
            }
        ]

    def _schedule_tomorrow(self, today: str) -> list[dict[str, Any]]:
        manager = getattr(self.plugin, "schedule_manager", None)
        if manager is None:
            return []
        tomorrow = (datetime.strptime(today, "%Y-%m-%d") + timedelta(days=1)).strftime(
            "%Y-%m-%d"
        )
        schedules = (
            manager.get_all_schedules() if hasattr(manager, "get_all_schedules") else []
        )
        out = []
        for item in schedules:
            if not getattr(item, "contains_date", lambda d: False)(tomorrow):
                continue
            out.append(
                {
                    "id": stable_id(
                        "notification",
                        "schedule_tomorrow",
                        getattr(item, "event_id", ""),
                        tomorrow,
                    ),
                    "date": today,
                    "type": "schedule_tomorrow",
                    "title": getattr(item, "name", "明日日程"),
                    "message": f"明天有「{getattr(item, 'name', '日程')}」。",
                    "refs": {"event_id": getattr(item, "event_id", "")},
                    "severity": "normal",
                }
            )
        return out[:3]

    def _queue_context(self, row: dict[str, Any]) -> None:
        candidate = self._candidate_from_notification(row)
        if self._is_quiet_hours():
            self._audit(candidate, "deferred", reason="quiet_hours")
            self._append_pending(row)
            return
        target = None
        if hasattr(self.plugin, "_recent_groups"):
            try:
                target = self.plugin._recent_groups(max_age=24 * 3600)
            except Exception:
                target = None
        target = target or getattr(self.plugin, "_last_session_id", "")
        if not target or not hasattr(self.plugin, "queue_pending_proactive_context"):
            self._audit(candidate, "deferred", reason="no_target_or_queue")
            self._append_pending(row)
            return
        quota = self._quota(candidate)
        if not quota.get("ok", True):
            self._audit(
                candidate,
                "quota_blocked",
                reason=quota.get("reason", "quota_blocked"),
                target_session_id=target,
            )
            self._append_pending(row)
            return
        queued = self.plugin.queue_pending_proactive_context(
            target,
            {
                "date": row.get("date", ""),
                "diary_excerpt": "",
                "created_at": time.time(),
                "source": "notification_bridge",
                "notification": row,
                "interesting_highlights": None,
                "name_map": self.plugin.build_npc_name_map()
                if hasattr(self.plugin, "build_npc_name_map")
                else {},
            },
        )
        if not queued.get("queued"):
            self._audit(
                candidate,
                "deferred",
                reason=queued.get("reason", "queue_failed"),
                target_session_id=target,
            )
            self._append_pending(row)
            return
        self._mark_quota(candidate)
        self._audit(candidate, "queued", target_session_id=target)

    def _append_pending(self, row: dict[str, Any]) -> None:
        state = self.life_core.store.read_json("proactivity_state.json", default={})
        if not isinstance(state, dict):
            state = {}
        pending = state.get("pending_notifications", [])
        if not isinstance(pending, list):
            pending = []
        if not any(
            isinstance(x, dict) and x.get("id") == row.get("id") for x in pending
        ):
            pending.append(row)
        state["pending_notifications"] = pending[-40:]
        self.life_core.store.write_json("proactivity_state.json", data=state)

    def _seen_ids(self) -> set[str]:
        state = self.life_core.store.read_json("proactivity_state.json", default={})
        if not isinstance(state, dict):
            return set()
        seen = state.get("seen_notification_ids", [])
        return {str(x) for x in seen if x}

    def _write_seen_ids(self, seen: set[str]) -> None:
        state = self.life_core.store.read_json("proactivity_state.json", default={})
        if not isinstance(state, dict):
            state = {}
        state["seen_notification_ids"] = list(seen)[-400:]
        self.life_core.store.write_json("proactivity_state.json", data=state)

    def _candidate_from_notification(self, row: dict[str, Any]) -> dict[str, Any]:
        severity = str(row.get("severity") or "normal")
        importance = 0.72 if severity == "important" else 0.58
        return {
            "id": row.get("id", ""),
            "date": row.get("date", ""),
            "source": "notification_bridge",
            "source_ids": [row.get("id", "")],
            "title": row.get("title", ""),
            "message_seed": row.get("message", ""),
            "intent": "report",
            "importance": importance,
            "urgency": 0.5 if severity == "important" else 0.25,
            "visibility": {"owner": True, "friend": True, "group": True},
            "sensitivity": "normal",
        }

    def _quota(self, candidate: dict[str, Any]) -> dict[str, Any]:
        quota = getattr(self.life_core, "proactive_quota", None)
        if quota is None or not hasattr(quota, "can_send"):
            return {"ok": True}
        return quota.can_send(candidate=candidate)

    def _mark_quota(self, candidate: dict[str, Any]) -> None:
        quota = getattr(self.life_core, "proactive_quota", None)
        if quota is not None and hasattr(quota, "mark_sent"):
            quota.mark_sent(candidate_id=str(candidate.get("id") or ""))

    def _audit(
        self,
        candidate: dict[str, Any],
        action: str,
        *,
        reason: str = "",
        target_session_id: str = "",
    ) -> None:
        audit = getattr(self.life_core, "proactive_audit", None)
        if audit is not None and hasattr(audit, "record"):
            audit.record(
                candidate=candidate,
                action=action,
                reason=reason,
                target_session_id=target_session_id,
            )

    def _goal_message(self, name: str, to_state: str) -> str:
        if to_state == "purchased":
            return f"她把「{name}」带回来了。"
        if to_state == "dropped":
            return f"她想了很久，还是放下了「{name}」。"
        if to_state == "saving":
            return f"她开始认真给「{name}」留钱。"
        if to_state == "reserved":
            return f"她先把「{name}」留住了。"
        return f"她开始认真考虑「{name}」。"

    def _is_quiet_hours(self) -> bool:
        start = self._int_config("proactivity.quiet_hours_start", 22, 0, 23)
        end = self._int_config("proactivity.quiet_hours_end", 8, 0, 23)
        hour = datetime.now().hour
        if start == end:
            return False
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _int_config(self, path: str, default: int, low: int, high: int) -> int:
        try:
            value = int(float(self.config_value(path, default)))
        except (TypeError, ValueError):
            value = default
        return max(low, min(high, value))

    def _now(self) -> str:
        return datetime.now().isoformat(timespec="seconds")
