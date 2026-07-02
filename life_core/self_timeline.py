"""Self timeline built from world events, snapshots, diaries, and proactive logs."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from .models import LifeSnapshot
from .storage import JsonStore, stable_id
from .world_event_log import WorldEventLog


class SelfTimeline:
    """Stable recall surface for questions about what Phrolova did."""

    def __init__(self, store: JsonStore, events: WorldEventLog):
        self.store = store
        self.events = events
        self.store.ensure_dir("timeline")

    def ensure_defaults(self) -> None:
        self.store.ensure_dir("timeline")
        self.store.ensure_json("timeline", "timeline_index.json", default={})
        self.store.ensure_json("timeline", "daily_timeline_cache.json", default={})

    def build_for_date(
        self, date: str | None = None, *, force: bool = False
    ) -> list[dict[str, Any]]:
        self.ensure_defaults()
        date = date or self._today()
        cache = self.store.read_json(
            "timeline", "daily_timeline_cache.json", default={}
        )
        if isinstance(cache, dict) and not force and isinstance(cache.get(date), list):
            return cache[date]
        entries: list[dict[str, Any]] = []
        entries.extend(self._from_snapshot(date))
        entries.extend(self._from_world_events(date))
        entries.extend(self._from_proactive_audit(date))
        entries = self._dedupe(entries)
        entries.sort(key=lambda item: (item.get("start_time", ""), item.get("id", "")))
        if not isinstance(cache, dict):
            cache = {}
        cache[date] = entries
        self.store.write_json("timeline", "daily_timeline_cache.json", data=cache)
        index = self.store.read_json("timeline", "timeline_index.json", default={})
        if not isinstance(index, dict):
            index = {}
        index[date] = [item.get("id", "") for item in entries if item.get("id")]
        self.store.write_json("timeline", "timeline_index.json", data=index)
        return entries

    def query(
        self,
        question: str,
        *,
        date: str = "",
        limit: int = 8,
        role: str = "owner",
    ) -> list[dict[str, Any]]:
        question = str(question or "")
        target_dates = self._query_dates(question, date)
        candidates: list[dict[str, Any]] = []
        for target_date in target_dates:
            candidates.extend(self.build_for_date(target_date))
        if not candidates:
            return []
        scored: list[tuple[float, dict[str, Any]]] = []
        normalized = self._normalize(question)
        query_minutes = self._query_minutes(normalized)
        for entry in candidates:
            if not self._entry_visible(entry, role):
                continue
            score = self._score(entry, normalized, query_minutes)
            if score <= 0:
                continue
            scored.append((score, entry))
        scored.sort(
            key=lambda item: (
                item[0],
                item[1].get("date", ""),
                item[1].get("start_time", ""),
            ),
            reverse=True,
        )
        return [item for _, item in scored[: max(1, min(limit, 50))]]

    def asks_self_timeline(self, text: str) -> bool:
        normalized = self._normalize(text)
        if not normalized:
            return False
        has_self = any(
            token in normalized
            for token in ("你", "弗洛洛", "今天", "刚才", "刚刚", "最近", "昨天")
        )
        has_time = (
            any(
                token in normalized
                for token in (
                    "刚才",
                    "刚刚",
                    "今天",
                    "昨天",
                    "前天",
                    "最近",
                    "上午",
                    "中午",
                    "下午",
                    "晚上",
                    "几点",
                    "什么时候",
                )
            )
            or self._query_minutes(normalized) is not None
        )
        has_action = any(
            token in normalized
            for token in (
                "做了什么",
                "干了什么",
                "干嘛",
                "在干嘛",
                "忙什么",
                "为什么",
                "累",
                "开心",
                "发生",
                "见到",
                "想说",
            )
        )
        return has_self and has_time and has_action

    def context_for_reply(
        self,
        question: str,
        *,
        date: str = "",
        limit: int = 6,
        role: str = "owner",
    ) -> str:
        entries = self.query(question, date=date, limit=limit, role=role)
        if not entries and self.asks_self_timeline(question):
            return (
                "【自我时间线检索】\n"
                "用户在问弗洛洛某段时间做过什么，但当前没有检索到可靠记录。"
                "回复时可以承认记不准或记录里没有明确事件，不要编造具体事实。"
            )
        if not entries:
            return ""
        lines = [
            "【自我时间线检索】",
            "以下条目来自世界事件、每日快照、日记或主动审计。只根据这些线索回答；不要把计划说成已经发生，也不要泄露不可见内容。",
        ]
        for entry in entries[: max(1, limit)]:
            when = self._single_line(
                " ".join(
                    part
                    for part in (entry.get("date", ""), entry.get("start_time", ""))
                    if part
                ),
                40,
            )
            source = self._single_line(entry.get("source"), 24)
            title = self._single_line(entry.get("title"), 80)
            summary = self._single_line(entry.get("summary"), 160)
            hint = self._single_line(entry.get("reply_hint"), 160)
            line = f"- {when or '时间不详'}｜{source or '记录'}｜{title or summary}"
            if summary and summary != title:
                line += f"：{summary}"
            if hint:
                line += f"；回复提示：{hint}"
            lines.append(line)
        return "\n".join(lines)

    def record_diary(
        self,
        *,
        date: str,
        title: str,
        summary: str,
        event_id: str = "",
        visibility: dict[str, bool] | None = None,
        sensitivity: str = "private",
    ) -> dict[str, Any]:
        event = self.events.record(
            source="diary",
            event_type="diary_written",
            title=title or "写下日记",
            summary=summary,
            date=date,
            time=datetime.now().strftime("%H:%M"),
            importance=0.68,
            sensitivity=sensitivity,
            visibility=visibility,
            tags=["diary", "self_timeline"],
            raw_ref={"module": "diary", "file": f"../diary/{date}.json"},
            event_id=event_id
            or stable_id("evt_diary", date, title, summary[:80], length=20),
        )
        self.build_for_date(date, force=True)
        return event

    def _from_snapshot(self, date: str) -> list[dict[str, Any]]:
        data = self.store.read_json("daily_snapshots", f"{date}.json", default=None)
        if not isinstance(data, dict):
            return []
        try:
            snapshot = LifeSnapshot.from_dict(data)
        except Exception:
            snapshot = None
        timeline = snapshot.timeline if snapshot is not None else []
        entries: list[dict[str, Any]] = []
        for block in timeline:
            item = block.to_dict() if hasattr(block, "to_dict") else dict(block or {})
            title = str(item.get("activity") or "生活片段")
            entries.append(
                {
                    "id": stable_id(
                        "tl_snapshot",
                        date,
                        item.get("start", ""),
                        item.get("end", ""),
                        title,
                        length=18,
                    ),
                    "date": date,
                    "start_time": str(item.get("start") or ""),
                    "end_time": str(item.get("end") or ""),
                    "kind": self._kind_from_text(title),
                    "source": "daily_snapshot",
                    "title": title,
                    "summary": self._snapshot_summary(item),
                    "evidence_event_ids": [],
                    "confidence": 0.78,
                    "visibility": {"owner": True, "friend": True, "group": False},
                    "sensitivity": "normal",
                    "reply_hint": "这是每日快照推导出的活动，不要扩写成未记录的具体细节。",
                    "keywords": self._keywords(
                        title, item.get("location", ""), item.get("mood_delta", "")
                    ),
                }
            )
        return entries

    def _from_world_events(self, date: str) -> list[dict[str, Any]]:
        rows = self.events.list_events(
            date=date, limit=500, role="admin", include_hidden=True
        )
        entries: list[dict[str, Any]] = []
        for event in rows:
            title = str(event.get("title") or event.get("type") or "世界事件")
            summary = str(event.get("summary") or "")
            kind = self._kind_from_event(event)
            entries.append(
                {
                    "id": stable_id("tl_event", event.get("id", ""), length=18),
                    "date": str(event.get("date") or date),
                    "start_time": str(event.get("time") or ""),
                    "end_time": "",
                    "kind": kind,
                    "source": str(event.get("source") or "world_event"),
                    "title": title,
                    "summary": summary,
                    "evidence_event_ids": [event.get("id", "")],
                    "confidence": 0.9,
                    "visibility": event.get(
                        "visibility", {"owner": True, "friend": True, "group": False}
                    ),
                    "sensitivity": event.get("sensitivity", "normal"),
                    "reply_hint": self._reply_hint_for_event(event),
                    "keywords": self._keywords(
                        title, summary, " ".join(event.get("tags", []) or [])
                    ),
                }
            )
        return entries

    def _from_proactive_audit(self, date: str) -> list[dict[str, Any]]:
        rows = self.store.read_jsonl("proactive", "audit_log.jsonl")
        entries = []
        for row in rows[-120:]:
            if not isinstance(row, dict) or row.get("date") != date:
                continue
            cand = (
                row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
            )
            title = cand.get("title") or row.get("action") or "主动行为"
            entries.append(
                {
                    "id": stable_id(
                        "tl_proactive", row.get("id", ""), cand.get("id", ""), length=18
                    ),
                    "date": date,
                    "start_time": str(row.get("time") or "")[:5],
                    "end_time": "",
                    "kind": "interaction",
                    "source": "proactive_audit",
                    "title": title,
                    "summary": cand.get("message_seed") or row.get("reason") or "",
                    "evidence_event_ids": cand.get("source_ids", [])
                    if isinstance(cand.get("source_ids"), list)
                    else [],
                    "confidence": 0.86,
                    "visibility": cand.get(
                        "visibility", {"owner": True, "friend": True, "group": False}
                    ),
                    "sensitivity": cand.get("sensitivity", "normal"),
                    "reply_hint": "如果被问为什么主动说起，可以引用候选来源和审核结果。",
                    "keywords": self._keywords(
                        title, cand.get("message_seed", ""), row.get("action", "")
                    ),
                }
            )
        return entries

    def _snapshot_summary(self, item: dict[str, Any]) -> str:
        parts = [
            str(item.get("location") or ""),
            str(item.get("mood_delta") or ""),
        ]
        if item.get("energy_delta"):
            parts.append(f"精力变化 {item.get('energy_delta')}")
        if item.get("money_delta"):
            parts.append(f"金额变化 {item.get('money_delta')}")
        return "；".join(part for part in parts if part)

    def _kind_from_event(self, event: dict[str, Any]) -> str:
        source = str(event.get("source") or "")
        event_type = str(event.get("type") or "")
        if source == "diary" or "diary" in event_type:
            return "diary"
        if source == "npc" or "npc" in event_type:
            return "npc"
        if (
            source in {"work", "economy"}
            or "fatigue" in event_type
            or "balance" in event_type
        ):
            return (
                "work" if "work" in event_type or "fatigue" in event_type else "event"
            )
        if source == "goal" or "goal" in event_type:
            return "goal"
        if source == "opportunity" or "opportunity" in event_type:
            return "event"
        return self._kind_from_text(event.get("title", ""))

    def _kind_from_text(self, text: Any) -> str:
        text = str(text or "")
        if any(token in text for token in ("睡", "休息", "留白", "躺")):
            return "rest"
        if any(token in text for token in ("课", "工作", "委托", "演出", "排练")):
            return "work"
        if any(token in text for token in ("泉", "NPC", "见", "聊")):
            return "interaction"
        if any(token in text for token in ("琴", "曲", "谱", "练")):
            return "creative"
        return "activity"

    def _reply_hint_for_event(self, event: dict[str, Any]) -> str:
        sensitivity = str(event.get("sensitivity") or "normal")
        if sensitivity in {"secret", "unsafe"}:
            return "此事不可主动说出；如果没有明确授权，回答时只说记录里不方便细讲。"
        if event.get("source") == "economy":
            return "可以表达钱带来的感受，不要主动报精确数字，除非对方明确问。"
        if event.get("source") == "diary":
            return "这是日记表达，不要把日记扩写成新的事实。"
        return "可以作为事实依据简短引用，不要夸张。"

    def _score(
        self, entry: dict[str, Any], normalized_query: str, query_minutes: int | None
    ) -> float:
        score = 0.8 + self._as_float(entry.get("confidence"), 0.6)
        date = str(entry.get("date") or "")
        if "昨天" in normalized_query and date != self._date_delta(-1):
            return 0.0
        if "前天" in normalized_query and date != self._date_delta(-2):
            return 0.0
        if (
            any(token in normalized_query for token in ("今天", "刚才", "刚刚"))
            and date != self._today()
        ):
            return 0.0
        keywords = (
            str(entry.get("keywords") or "")
            + " "
            + str(entry.get("title") or "")
            + " "
            + str(entry.get("summary") or "")
        )
        normalized_keywords = self._normalize(keywords)
        matched = False
        for token, boost in (
            ("累", 2.2),
            ("疲", 2.0),
            ("钱", 1.6),
            ("目标", 1.8),
            ("机会", 1.8),
            ("见", 1.4),
            ("npc", 1.5),
            ("日记", 1.4),
            ("主动", 1.8),
            ("开心", 1.2),
            ("为什么", 1.0),
            ("做", 0.8),
            ("干嘛", 0.8),
        ):
            if token in normalized_query and token in normalized_keywords:
                score += boost
                matched = True
        for token in self._terms(normalized_query):
            if len(token) >= 2 and token in normalized_keywords:
                score += 0.4
                matched = True
        if query_minutes is not None:
            entry_minutes = self._parse_minutes(entry.get("start_time", ""))
            if entry_minutes >= 0:
                diff = abs(entry_minutes - query_minutes)
                if diff <= 30:
                    score += 3.0
                    matched = True
                elif diff <= 120:
                    score += 1.4
                    matched = True
                elif diff > 240:
                    score -= 1.5
        if not matched and not self.asks_self_timeline(normalized_query):
            return 0.0
        return score

    def _query_dates(self, question: str, explicit: str = "") -> list[str]:
        if explicit:
            return [explicit]
        normalized = self._normalize(question)
        if "前天" in normalized:
            return [self._date_delta(-2)]
        if "昨天" in normalized:
            return [self._date_delta(-1)]
        if "最近" in normalized:
            return [self._date_delta(-i) for i in range(0, 7)]
        return [self._today()]

    def _entry_visible(self, entry: dict[str, Any], role: str) -> bool:
        return self.events.is_visible(
            {
                "sensitivity": entry.get("sensitivity", "normal"),
                "visibility": entry.get("visibility", {}),
            },
            role,
        )

    def _dedupe(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        seen = set()
        for entry in entries:
            entry_id = str(entry.get("id") or "")
            if not entry_id or entry_id in seen:
                continue
            seen.add(entry_id)
            out.append(entry)
        return out

    def _keywords(self, *parts: Any) -> str:
        return " ".join(str(part or "") for part in parts)

    def _query_minutes(self, normalized_query: str) -> int | None:
        match = re.search(r"(?<!\d)([01]?\d|2[0-3])[:：点](\d{1,2})?", normalized_query)
        if not match:
            return None
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        if minute >= 60:
            minute = 0
        return hour * 60 + minute

    def _parse_minutes(self, value: Any) -> int:
        match = re.search(r"(\d{1,2}):(\d{2})", str(value or ""))
        if not match:
            return -1
        return int(match.group(1)) * 60 + int(match.group(2))

    def _normalize(self, text: Any) -> str:
        return re.sub(r"\s+", "", str(text or "")).lower()

    def _terms(self, text: str) -> list[str]:
        raw = str(text or "").lower()
        for ch in "，。！？、；：,.!?;:()[]{}<>\"'":
            raw = raw.replace(ch, " ")
        return [part for part in raw.split() if part]

    def _single_line(self, value: Any, limit: int) -> str:
        text = " ".join(str(value or "").split())
        if len(text) <= limit:
            return text
        return text[: max(0, limit - 3)] + "..."

    def _today(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _date_delta(self, days: int) -> str:
        return (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")

    def _as_float(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
