"""Additional diagnostics for the companion surface."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .storage import JsonStore


class WorldDiagnostics:
    def __init__(self, store: JsonStore):
        self.store = store

    def report(self) -> dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        issues = []
        counts = {}
        events = self.store.read_jsonl("events_log", "world_events.jsonl")
        counts["world_events"] = len(events)
        if not events:
            issues.append(
                self._issue(
                    "warning",
                    "event_log_empty",
                    "events_log/world_events.jsonl",
                    "世界事件日志为空，主动候选和时间线会缺少事实来源。",
                )
            )
        timeline_cache = self.store.read_json(
            "timeline", "daily_timeline_cache.json", default={}
        )
        today_timeline = (
            timeline_cache.get(today, []) if isinstance(timeline_cache, dict) else []
        )
        counts["today_timeline"] = (
            len(today_timeline) if isinstance(today_timeline, list) else 0
        )
        if not today_timeline:
            issues.append(
                self._issue(
                    "warning",
                    "today_timeline_empty",
                    "timeline/daily_timeline_cache.json",
                    "今天的自我时间线尚未生成。",
                )
            )
        candidates = self.store.read_json("proactive", "candidates.json", default=[])
        counts["proactive_candidates"] = (
            len(candidates) if isinstance(candidates, list) else 0
        )
        pending = (
            [
                item
                for item in candidates
                if isinstance(item, dict)
                and item.get("status") in {"pending", "approved", "deferred"}
            ]
            if isinstance(candidates, list)
            else []
        )
        counts["pending_proactive_candidates"] = len(pending)
        if len(pending) > 20:
            issues.append(
                self._issue(
                    "warning",
                    "too_many_proactive_candidates",
                    "proactive/candidates.json",
                    "主动候选积压过多，可能需要放宽额度或清理低价值候选。",
                )
            )
        token = self.store.read_json("token", "usage.json", default={})
        today_tokens = 0
        if isinstance(token, dict):
            by_day = token.get("by_day", {})
            if isinstance(by_day, dict) and isinstance(by_day.get(today), dict):
                today_tokens = int(by_day[today].get("total_tokens", 0) or 0)
        counts["today_tokens"] = today_tokens
        snapshot = self.store.read_json(
            "daily_snapshots", f"{today}.json", default=None
        )
        if not isinstance(snapshot, dict):
            issues.append(
                self._issue(
                    "warning",
                    "today_snapshot_missing",
                    f"daily_snapshots/{today}.json",
                    "今天还没有每日快照。",
                )
            )
        diary_recent = self._recent_diary_dates()
        counts["recent_diaries"] = len(diary_recent)
        backups = self._backup_files()
        counts["backups"] = len(backups)
        if backups and self._days_since_backup(backups[0].get("name", "")) > 14:
            issues.append(
                self._issue(
                    "warning", "backup_old", "backups", "最近一次备份超过 14 天。"
                )
            )
        return {
            "ok": not any(item["severity"] == "error" for item in issues),
            "checked_at": datetime.now().isoformat(timespec="seconds"),
            "counts": counts,
            "issues": issues,
            "data_version": self._data_version(),
        }

    def _recent_diary_dates(self) -> list[str]:
        diary_dir = self.store.root.parent / "diary"
        if not diary_dir.is_dir():
            return []
        cutoff = datetime.now() - timedelta(days=7)
        out = []
        for path in diary_dir.glob("*.json"):
            try:
                dt = datetime.strptime(path.stem, "%Y-%m-%d")
            except ValueError:
                continue
            if dt >= cutoff:
                out.append(path.stem)
        return sorted(out, reverse=True)

    def _backup_files(self) -> list[dict[str, Any]]:
        backup_dir = self.store.root / "backups"
        if not backup_dir.is_dir():
            return []
        rows = []
        for path in backup_dir.glob("*.zip"):
            rows.append({"name": path.name, "mtime": path.stat().st_mtime})
        rows.sort(key=lambda item: item["mtime"], reverse=True)
        return rows

    def _days_since_backup(self, name: str) -> int:
        import re

        match = re.search(r"(\d{8})", name)
        if not match:
            return 999
        try:
            dt = datetime.strptime(match.group(1), "%Y%m%d")
        except ValueError:
            return 999
        return (datetime.now() - dt).days

    def _data_version(self) -> str:
        data = self.store.read_json("migrations.json", default={})
        return str(data.get("data_version") or "") if isinstance(data, dict) else ""

    def _issue(
        self, severity: str, code: str, path: str, message: str
    ) -> dict[str, str]:
        return {
            "severity": severity,
            "code": code,
            "path": path,
            "label": code,
            "message": message,
        }
