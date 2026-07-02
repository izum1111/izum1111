"""Role-aware chat context assembled from current state and world facts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .self_timeline import SelfTimeline
from .world_event_log import WorldEventLog


class ContextSurface:
    """Build concise factual context for passive replies."""

    def __init__(self, life_core, events: WorldEventLog, timeline: SelfTimeline):
        self.life_core = life_core
        self.events = events
        self.timeline = timeline

    def build(
        self,
        *,
        message: str = "",
        date: str = "",
        time_str: str = "",
        role: str = "owner",
        level: str = "auto",
    ) -> str:
        date = date or datetime.now().strftime("%Y-%m-%d")
        level = self._decide_level(message, level)
        if level == "none":
            return ""
        current = self.life_core.current_state.get(date=date, time_str=time_str or None)
        lines = [
            "【世界事实表层】",
            "这些是弗洛洛当前世界的事实依据，只用于自然调整回复。不要逐条复述字段名，不要编造未记录事实。",
            f"当前：{current.now}，{current.location}，正在做：{current.activity}。",
            f"心情：{current.mood_state.surface_mood or current.mood_state.base_mood}；精力 {current.energy:.2f}；疲劳 {current.work_fatigue:.2f}。",
        ]
        if current.mood_state.afterglow:
            lines.append(f"余韵：{current.mood_state.afterglow}")
        if role in {"owner", "admin"} and current.private_thought:
            lines.append(f"私下想法：{current.private_thought}")

        top_limit = 1 if level == "light" else 4
        top_events = self.events.top_events(date, limit=top_limit, role=role)
        if top_events:
            lines.append("今日重要事件：")
            for event in top_events:
                lines.append(f"- {self._event_line(event)}")

        if level in {"standard", "deep"}:
            related = self.events.related_events(message, date=date, limit=4, role=role)
            related = [
                row
                for row in related
                if row.get("id") not in {e.get("id") for e in top_events}
            ]
            if related:
                lines.append("与本轮话题相关的世界线索：")
                for event in related[:4]:
                    lines.append(f"- {self._event_line(event)}")

        timeline_context = ""
        if level == "deep" or self.timeline.asks_self_timeline(message):
            timeline_context = self.timeline.context_for_reply(
                message, date=date, limit=6, role=role
            )
        if timeline_context:
            lines.append(timeline_context)

        if role not in {"owner", "admin"}:
            lines.append(
                "可见性边界：当前对象不是主人时，避免主动透露私密日记、精确财务压力、秘密或其他用户相关信息。"
            )
        return "\n".join(line for line in lines if line).strip()

    def _decide_level(self, message: str, level: str) -> str:
        if level in {"none", "light", "standard", "deep"}:
            return level
        text = str(message or "")
        normalized = "".join(text.split()).lower()
        if not normalized:
            return "light"
        technical_markers = (
            "代码",
            "python",
            "javascript",
            "报错",
            "api",
            "linux",
            "windows",
            "配置",
            "插件",
        )
        if any(token in normalized for token in technical_markers) and not any(
            token in normalized
            for token in ("你今天", "你刚", "弗洛洛", "心情", "日记")
        ):
            return "none"
        deep_markers = (
            "为什么",
            "今天",
            "昨天",
            "刚才",
            "刚刚",
            "最近",
            "发生",
            "累",
            "开心",
            "见到",
        )
        if any(token in normalized for token in deep_markers):
            return "deep"
        if any(
            token in normalized for token in ("目标", "机会", "泉", "npc", "钱", "工作")
        ):
            return "standard"
        return "light"

    def _event_line(self, event: dict[str, Any]) -> str:
        title = self._single_line(event.get("title"), 80)
        summary = self._single_line(event.get("summary"), 140)
        source = self._single_line(event.get("source"), 24)
        sensitivity = self._single_line(event.get("sensitivity"), 16)
        if summary and summary != title:
            return (
                f"{event.get('time', '')} {title}：{summary}（{source}/{sensitivity}）"
            )
        return f"{event.get('time', '')} {title}（{source}/{sensitivity}）"

    def _single_line(self, value: Any, limit: int) -> str:
        text = " ".join(str(value or "").split())
        if len(text) <= limit:
            return text
        return text[: max(0, limit - 3)] + "..."
