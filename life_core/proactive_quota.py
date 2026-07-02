"""Quota and cooldown controls for proactive behavior."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from .storage import JsonStore


class ProactiveQuota:
    def __init__(
        self, store: JsonStore, config_value: Callable[[str, Any], Any] | None = None
    ):
        self.store = store
        self.config_value = config_value or (lambda _path, default=None: default)
        self.store.ensure_dir("proactive")

    def ensure_defaults(self) -> None:
        self.store.ensure_json(
            "proactive",
            "quota_state.json",
            default={"date": "", "sent_today": 0, "last_sent_at": ""},
        )

    def can_send(
        self, *, now: datetime | None = None, candidate: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.ensure_defaults()
        now = now or datetime.now()
        today = now.strftime("%Y-%m-%d")
        state = self._state(today)
        daily_limit = self._int("proactivity.max_daily_candidates", 2, 0, 20)
        min_interval = self._int("proactivity.min_interval_minutes", 180, 0, 24 * 60)
        if self._is_quiet_hours(now):
            return {"ok": False, "reason": "quiet_hours", "state": state}
        if daily_limit > 0 and int(state.get("sent_today", 0) or 0) >= daily_limit:
            return {"ok": False, "reason": "daily_quota_exhausted", "state": state}
        last_sent_at = str(state.get("last_sent_at") or "")
        if last_sent_at and min_interval > 0:
            try:
                last_dt = datetime.fromisoformat(last_sent_at)
                gap_minutes = (now - last_dt).total_seconds() / 60
                urgency = self._as_float((candidate or {}).get("urgency"), 0)
                if gap_minutes < min_interval and urgency < 0.82:
                    return {
                        "ok": False,
                        "reason": "cooldown",
                        "next_minutes": round(min_interval - gap_minutes, 1),
                        "state": state,
                    }
            except ValueError:
                pass
        return {"ok": True, "reason": "ok", "state": state}

    def mark_sent(
        self, *, now: datetime | None = None, candidate_id: str = ""
    ) -> dict[str, Any]:
        self.ensure_defaults()
        now = now or datetime.now()
        today = now.strftime("%Y-%m-%d")
        state = self._state(today)
        state["sent_today"] = int(state.get("sent_today", 0) or 0) + 1
        state["last_sent_at"] = now.isoformat(timespec="seconds")
        if candidate_id:
            recent = state.setdefault("recent_candidate_ids", [])
            if isinstance(recent, list):
                recent.append(candidate_id)
                state["recent_candidate_ids"] = recent[-80:]
        self.store.write_json("proactive", "quota_state.json", data=state)
        return state

    def _state(self, today: str) -> dict[str, Any]:
        state = self.store.read_json("proactive", "quota_state.json", default={})
        if not isinstance(state, dict) or state.get("date") != today:
            state = {
                "date": today,
                "sent_today": 0,
                "last_sent_at": "",
                "recent_candidate_ids": [],
            }
            self.store.write_json("proactive", "quota_state.json", data=state)
        return state

    def _is_quiet_hours(self, now: datetime) -> bool:
        start = self._int("proactivity.quiet_hours_start", 22, 0, 23)
        end = self._int("proactivity.quiet_hours_end", 8, 0, 23)
        hour = now.hour
        if start == end:
            return False
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _int(self, path: str, default: int, low: int, high: int) -> int:
        try:
            value = int(float(self.config_value(path, default)))
        except (TypeError, ValueError):
            value = default
        return max(low, min(high, value))

    def _as_float(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
