"""Background heartbeat for deterministic proactivity."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Any

from astrbot.api import logger

from .desire_engine import DesireEngine
from .notification_bridge import NotificationBridge
from .storage import stable_id


class ProactivityLoop:
    """Small background loop that checks world drift and executes drives."""

    def __init__(self, life_core, plugin, config_value_fn):
        self.life_core = life_core
        self.plugin = plugin
        self.config_value = config_value_fn
        self.interval_minutes = self._int_config(
            "proactivity.interval_minutes", 30, 1, 24 * 60
        )
        self._task: asyncio.Task | None = None
        self._running = False
        self._lock = asyncio.Lock()
        self._desire_engine = DesireEngine(life_core.store)
        self._notification_bridge = NotificationBridge(
            life_core, plugin, config_value_fn
        )

    async def start(self):
        if self._running:
            return
        self._running = True
        self._write_state({"running": True, "interval_minutes": self.interval_minutes})
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        self._running = False
        self._write_state({"running": False})
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def tick_once(self) -> dict[str, Any]:
        async with self._lock:
            return await self._tick()

    def status(self) -> dict[str, Any]:
        state = self._state()
        cfg = self._config_block()
        return {
            "ok": True,
            "running": self._running,
            "enabled": bool(self.config_value("proactivity.enable_heartbeat", True)),
            "interval_minutes": self.interval_minutes,
            "quiet_hours": {
                "start": cfg["quiet_hours_start"],
                "end": cfg["quiet_hours_end"],
                "active": self._is_quiet_hours(),
            },
            "quota": {
                "date": state.get("quota_date", ""),
                "llm_calls_today": int(state.get("llm_calls_today", 0) or 0),
                "max_llm_calls_per_day": cfg["max_llm_calls_per_day"],
            },
            "last_tick_at": state.get("last_tick_at", ""),
            "last_tick_result": state.get("last_tick_result", {}),
            "last_daily_share": state.get("last_daily_share", ""),
            "last_auto_thinking": state.get("last_auto_thinking", ""),
            "last_drives": self._desire_engine.last_drives(),
            "recent_log": self._desire_engine.recent_log(12),
            "notifications": self._notification_bridge.recent_log(8),
            "pending_notifications": state.get("pending_notifications", [])
            if isinstance(state.get("pending_notifications", []), list)
            else [],
            "pending_queue_count": self._pending_queue_count(),
            "candidates": self.life_core.proactive_candidates.list(limit=20),
            "audit": self.life_core.proactive_audit.recent(20),
            "send_quota": self.life_core.store.read_json(
                "proactive", "quota_state.json", default={}
            ),
        }

    async def _loop(self):
        await asyncio.sleep(2)
        while self._running:
            try:
                async with self._lock:
                    await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"[ProactivityLoop] 心跳出错: {exc}")
                self._write_state({"last_error": str(exc), "last_tick_at": self._now()})
            await asyncio.sleep(max(60, self.interval_minutes * 60))

    async def _tick(self) -> dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        self._reset_daily_quota(today)
        result: dict[str, Any] = {
            "date": today,
            "world_tick": None,
            "drives": [],
            "executed": [],
            "notifications": [],
            "daily_share": None,
            "proactive_candidate": None,
            "auto_thinking": None,
        }
        result["world_tick"] = self._check_world_tick(today)
        drives = self._desire_engine.evaluate(self.life_core, today)
        result["drives"] = [drive.to_dict() for drive in drives[:8]]
        for drive in drives[:4]:
            if self._drive_done_today(today, drive.name):
                continue
            executed = self._desire_engine.execute(drive, self.life_core, today)
            result["executed"].append({"drive": drive.to_dict(), "result": executed})
        if self.config_value("proactivity.event_notifications", True):
            result["notifications"] = self._notification_bridge.check_and_notify(today)
        if self.config_value("proactivity.daily_share", True):
            result["daily_share"] = self._maybe_daily_share(today)
        result["proactive_candidate"] = self._maybe_world_candidate(today)
        auto_days = self._int_config("proactivity.auto_thinking_days", 7, 0, 365)
        if auto_days > 0:
            result["auto_thinking"] = await self._maybe_auto_thinking(today, auto_days)
        self._write_state(
            {
                "last_tick_at": self._now(),
                "last_tick_result": result,
                "running": self._running,
            }
        )
        return result

    def _check_world_tick(self, today: str) -> dict[str, Any]:
        state = self.life_core.economy.load_state()
        if state.last_world_tick == today:
            return {
                "ran": False,
                "reason": "already_ticked",
                "last_world_tick": state.last_world_tick,
            }
        tick, snapshot = self.life_core.tick_and_simulate(today, force_simulation=False)
        return {
            "ran": True,
            "tick": tick,
            "snapshot": {
                "date": snapshot.date,
                "timeline_count": len(snapshot.timeline),
                "events_count": len(snapshot.events),
            },
        }

    def _detect_notifications(self, today: str) -> list[dict[str, Any]]:
        state = self._state()
        seen = state.get("seen_notification_ids", [])
        if not isinstance(seen, list):
            seen = []
        seen_set = {str(x) for x in seen}
        rows: list[dict[str, Any]] = []

        def scan(kind: str, path_name: str):
            data = self.life_core.store.read_json(
                "opportunities", path_name, default=[]
            )
            if not isinstance(data, list):
                return
            for item in data[-8:]:
                if not isinstance(item, dict):
                    continue
                when = str(
                    item.get("accepted_at")
                    or item.get("declined_at")
                    or item.get("date")
                    or ""
                )
                if when != today:
                    continue
                nid = stable_id("notification", kind, item.get("id", ""), today)
                if nid in seen_set:
                    continue
                rows.append(
                    {
                        "id": nid,
                        "date": today,
                        "type": kind,
                        "title": item.get("title", ""),
                        "message": self._notification_text(kind, item),
                        "created_at": self._now(),
                    }
                )
                seen_set.add(nid)

        scan("opportunity_accepted", "accepted.json")
        scan("opportunity_declined", "declined.json")
        if rows:
            log = self.life_core.store.read_json("notification_log.json", default=[])
            if not isinstance(log, list):
                log = []
            log.extend(rows)
            self.life_core.store.write_json("notification_log.json", data=log[-160:])
            self._write_state({"seen_notification_ids": list(seen_set)[-300:]})
        return rows

    def _maybe_daily_share(self, today: str) -> dict[str, Any]:
        state = self._state()
        if state.get("last_daily_share") == today:
            return {"queued": False, "reason": "already_queued"}
        if self._is_quiet_hours():
            return {"queued": False, "reason": "quiet_hours"}
        target = None
        if hasattr(self.plugin, "_recent_groups"):
            try:
                target = self.plugin._recent_groups(max_age=24 * 3600)
            except Exception:
                target = None
        target = target or getattr(self.plugin, "_last_session_id", "")
        if not target:
            return {"queued": False, "reason": "no_recent_session"}
        if not hasattr(self.plugin, "queue_pending_proactive_context"):
            return {"queued": False, "reason": "pending_queue_not_available"}
        highlight = self._highlight(today)
        queued = self.plugin.queue_pending_proactive_context(
            target,
            {
                "date": today,
                "diary_excerpt": "",
                "created_at": time.time(),
                "source": "proactivity_loop",
                "interesting_highlights": highlight,
                "name_map": self.plugin.build_npc_name_map()
                if hasattr(self.plugin, "build_npc_name_map")
                else {},
            },
        )
        if not queued.get("queued"):
            return queued
        self._write_state({"last_daily_share": today})
        return {
            "queued": True,
            "session_id": str(target)[:80],
            "has_highlight": bool(highlight),
            "queue_count": queued.get("queue_count", 0),
        }

    def _maybe_world_candidate(self, today: str) -> dict[str, Any]:
        if not self.config_value("proactivity.event_candidates", True):
            return {"queued": False, "reason": "disabled"}
        target = self._target_session()
        if not target:
            return {"queued": False, "reason": "no_recent_session"}
        try:
            self.life_core.proactive_surface(date=today, target_session_id=target)
        except Exception as exc:
            return {"queued": False, "reason": "surface_failed", "error": str(exc)}
        target_role = self._target_role(target)
        candidates = [
            item
            for item in self.life_core.proactive_candidates.list(limit=50)
            if item.get("status", "pending") in {"pending", "deferred"}
        ][:12]
        if not candidates:
            return {"queued": False, "reason": "no_candidate"}
        for candidate in candidates:
            candidate = dict(candidate)
            if not self.life_core.world_events.is_visible(candidate, target_role):
                updated = (
                    self.life_core.proactive_candidates.update_status(
                        candidate["id"],
                        "dropped",
                        reason=f"not_visible_to_{target_role}",
                    )
                    or candidate
                )
                self.life_core.proactive_audit.record(
                    candidate=updated,
                    action="dropped",
                    reason=f"not_visible_to_{target_role}",
                    target_session_id=target,
                )
                continue
            if not candidate.get("target_session_id"):
                candidate["target_session_id"] = target
                self.life_core.proactive_candidates.upsert(candidate)
            decision = self.life_core.proactive_reviewer.review(candidate)
            if decision.get("decision") == "drop":
                updated = (
                    self.life_core.proactive_candidates.update_status(
                        candidate["id"],
                        "dropped",
                        reason=decision.get("reason", ""),
                        review=decision,
                    )
                    or candidate
                )
                self.life_core.proactive_audit.record(
                    candidate=updated,
                    action="dropped",
                    decision=decision,
                )
                continue
            if decision.get("decision") == "defer":
                updated = (
                    self.life_core.proactive_candidates.update_status(
                        candidate["id"],
                        "deferred",
                        reason=decision.get("reason", ""),
                        review=decision,
                    )
                    or candidate
                )
                self.life_core.proactive_audit.record(
                    candidate=updated,
                    action="deferred",
                    decision=decision,
                )
                continue
            quota = self.life_core.proactive_quota.can_send(candidate=candidate)
            if not quota.get("ok"):
                updated = (
                    self.life_core.proactive_candidates.update_status(
                        candidate["id"],
                        "deferred",
                        reason=quota.get("reason", "quota_blocked"),
                        review=decision,
                    )
                    or candidate
                )
                self.life_core.proactive_audit.record(
                    candidate=updated,
                    action="quota_blocked",
                    decision=decision,
                    reason=quota.get("reason", ""),
                    target_session_id=target,
                )
                return {
                    "queued": False,
                    "reason": quota.get("reason", "quota_blocked"),
                    "candidate_id": candidate.get("id", ""),
                }
            queued = self._queue_candidate(target, candidate, decision)
            if not queued.get("queued"):
                updated = (
                    self.life_core.proactive_candidates.update_status(
                        candidate["id"],
                        "deferred",
                        reason=queued.get("reason", "queue_failed"),
                        review=decision,
                    )
                    or candidate
                )
                self.life_core.proactive_audit.record(
                    candidate=updated,
                    action="queue_deferred",
                    decision=decision,
                    reason=queued.get("reason", ""),
                    target_session_id=target,
                )
                return queued
            updated = (
                self.life_core.proactive_candidates.update_status(
                    candidate["id"],
                    "approved",
                    reason=decision.get("reason", ""),
                    review=decision,
                )
                or candidate
            )
            self.life_core.proactive_quota.mark_sent(candidate_id=candidate["id"])
            audit = self.life_core.proactive_audit.record(
                candidate=updated,
                action="queued",
                decision=decision,
                target_session_id=target,
            )
            return {
                "queued": True,
                "session_id": str(target)[:80],
                "candidate_id": candidate.get("id", ""),
                "audit_id": audit.get("id", ""),
            }
        return {"queued": False, "reason": "all_candidates_reviewed"}

    def _target_session(self) -> str:
        target = None
        if hasattr(self.plugin, "_recent_groups"):
            try:
                target = self.plugin._recent_groups(max_age=24 * 3600)
            except Exception:
                target = None
        return target or getattr(self.plugin, "_last_session_id", "")

    def _target_role(self, target: str) -> str:
        target = str(target or "")
        if "GroupMessage" in target or "GuildMessage" in target:
            return "group_member"
        return "owner"

    def _queue_candidate(
        self,
        target: str,
        candidate: dict[str, Any],
        decision: dict[str, Any],
    ) -> dict[str, Any]:
        if not hasattr(self.plugin, "queue_pending_proactive_context"):
            return {"queued": False, "reason": "pending_queue_not_available"}
        seed = str(
            candidate.get("message_seed") or candidate.get("title") or ""
        ).strip()
        if not seed:
            return {"queued": False, "reason": "empty_message_seed"}
        date = str(candidate.get("date") or datetime.now().strftime("%Y-%m-%d"))
        queued = self.plugin.queue_pending_proactive_context(
            target,
            {
                "date": date,
                "diary_excerpt": seed,
                "diary_date": date,
                "created_at": time.time(),
                "source": "proactive_candidate",
                "candidate": candidate,
                "review": decision,
                "world_event_ids": candidate.get("source_ids", []),
                "interesting_highlights": None,
                "name_map": self.plugin.build_npc_name_map()
                if hasattr(self.plugin, "build_npc_name_map")
                else {},
            },
        )
        if not queued.get("queued"):
            return queued
        return {
            "queued": True,
            "session_id": str(target)[:80],
            "queue_count": queued.get("queue_count", 0),
        }

    def _pending_queue_count(self) -> int:
        if hasattr(self.plugin, "pending_proactive_context_count"):
            try:
                return int(self.plugin.pending_proactive_context_count())
            except Exception:
                return 0
        pending = getattr(self.plugin, "_pending_proactive_by_group", {}) or {}
        return len(pending) if isinstance(pending, dict) else 0

    async def _maybe_auto_thinking(
        self, today: str, interval_days: int
    ) -> dict[str, Any]:
        state = self._state()
        last = str(state.get("last_auto_thinking", "") or "")
        if last == today:
            return {"ran": False, "reason": "already_ran"}
        if last and self._days_between(last, today) < interval_days:
            return {"ran": False, "reason": "interval_not_reached", "last": last}
        if self._is_quiet_hours():
            return {"ran": False, "reason": "quiet_hours"}
        if int(state.get("llm_calls_today", 0) or 0) >= self._int_config(
            "proactivity.max_llm_calls_per_day", 3, 0, 20
        ):
            return {"ran": False, "reason": "quota_exhausted"}
        starter = getattr(self.plugin, "start_thinking_time", None)
        if not callable(starter):
            return {"ran": False, "reason": "thinking_process_not_available"}
        started = starter()
        if not started.get("started"):
            return {
                "ran": False,
                "reason": started.get("reason", "thinking_not_started"),
            }
        state = self._state()
        calls = int(state.get("llm_calls_today", 0) or 0) + 1
        self._write_state({"last_auto_thinking": today, "llm_calls_today": calls})
        return {"ran": True, "llm_calls_today": calls}

    def _drive_done_today(self, today: str, name: str) -> bool:
        for row in self._desire_engine.recent_log(80):
            if row.get("date") != today:
                continue
            drive = row.get("drive", {}) if isinstance(row.get("drive"), dict) else {}
            result = (
                row.get("result", {}) if isinstance(row.get("result"), dict) else {}
            )
            if drive.get("name") == name and result.get("ok"):
                return True
        return False

    def _highlight(self, today: str) -> dict | None:
        data = self.life_core.store.read_json("interesting_highlights.json", default={})
        if isinstance(data, dict):
            items = data.get("items", [])
        else:
            items = data if isinstance(data, list) else []
        for item in items:
            if isinstance(item, dict) and item.get("date") == today:
                return item
        return None

    def _reset_daily_quota(self, today: str) -> None:
        state = self._state()
        if state.get("quota_date") != today:
            self._write_state({"quota_date": today, "llm_calls_today": 0})

    def _state(self) -> dict[str, Any]:
        data = self.life_core.store.read_json("proactivity_state.json", default={})
        return data if isinstance(data, dict) else {}

    def _write_state(self, patch: dict[str, Any]) -> None:
        data = self._state()
        data.update(patch)
        self.life_core.store.write_json("proactivity_state.json", data=data)

    def _notification_log(self, limit: int) -> list[dict[str, Any]]:
        rows = self.life_core.store.read_json("notification_log.json", default=[])
        if not isinstance(rows, list):
            return []
        return rows[-limit:][::-1]

    def _notification_text(self, kind: str, item: dict[str, Any]) -> str:
        title = str(item.get("title") or "这个机会")
        if kind == "opportunity_accepted":
            return f"她接下了「{title}」。"
        if kind == "opportunity_declined":
            return f"她推掉了「{title}」。"
        return title

    def _config_block(self) -> dict[str, int]:
        return {
            "quiet_hours_start": self._int_config(
                "proactivity.quiet_hours_start", 22, 0, 23
            ),
            "quiet_hours_end": self._int_config(
                "proactivity.quiet_hours_end", 8, 0, 23
            ),
            "max_llm_calls_per_day": self._int_config(
                "proactivity.max_llm_calls_per_day", 3, 0, 20
            ),
        }

    def _is_quiet_hours(self) -> bool:
        cfg = self._config_block()
        start = cfg["quiet_hours_start"]
        end = cfg["quiet_hours_end"]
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

    def _days_between(self, left: str, right: str) -> int:
        try:
            return (
                datetime.strptime(right, "%Y-%m-%d")
                - datetime.strptime(left, "%Y-%m-%d")
            ).days
        except Exception:
            return 0

    def _now(self) -> str:
        return datetime.now().isoformat(timespec="seconds")
