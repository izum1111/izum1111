"""
上下文注入管理模块 v2.0
按权重组装对话历史 + 日记摘要，注入到 session_context（动态，不污染静态 prompt）。
"""

import json
import os
import re
import time
from datetime import datetime, timedelta
from typing import Optional

from .diary_generator import DiaryGenerator


class ConversationRecord:
    def __init__(
        self, role: str, content: str, timestamp: float = None, metadata: dict = None
    ):
        self.role = role
        self.content = content
        self.timestamp = timestamp or time.time()
        self.metadata = metadata or {}

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ConversationRecord":
        return cls(
            role=data.get("role", ""),
            content=data.get("content", ""),
            timestamp=data.get("timestamp", time.time()),
            metadata=data.get("metadata", {}),
        )

    @property
    def date_str(self) -> str:
        return datetime.fromtimestamp(self.timestamp).strftime("%Y-%m-%d")

    @property
    def days_ago(self) -> int:
        return (
            datetime.now().date() - datetime.fromtimestamp(self.timestamp).date()
        ).days


class ContextManager:
    TIER_RECENT_DAYS = 2
    TIER_MEDIUM_DAYS = 10

    def __init__(self, context_dir: str, diary_generator: DiaryGenerator):
        self.context_dir = context_dir
        self.diary_generator = diary_generator
        os.makedirs(context_dir, exist_ok=True)
        self.conversations: list[ConversationRecord] = []
        self._load_conversations()

    def add_conversation(self, role: str, content: str, metadata: dict = None):
        record = ConversationRecord(role=role, content=content, metadata=metadata)
        self.conversations.append(record)
        if len(self.conversations) > 500:
            self.conversations = self.conversations[-300:]
        self._save_conversations()

    def add_user_message(self, content: str, user_name: str = None):
        self.add_conversation(
            "user", content, {"user_name": user_name} if user_name else {}
        )

    def add_bot_message(self, content: str):
        self.add_conversation("bot", content)

    def clear_old_conversations(self, keep_days: int = 30):
        cutoff = time.time() - keep_days * 86400
        self.conversations = [r for r in self.conversations if r.timestamp >= cutoff]
        self._save_conversations()

    # ==================== 分层压缩 ====================

    def compress_recent(self, records: list[ConversationRecord]) -> str:
        if not records:
            return ""
        parts = []
        for r in records:
            content = re.sub(r"([。！？，、])\1{2,}", r"\1\1", r.content)
            content = re.sub(r"……{2,}", "……", content)
            content = re.sub(r"\n{3,}", "\n\n", content)
            prefix = "弗洛洛" if r.role == "bot" else "对方"
            parts.append(f"[{r.date_str}]{prefix}: {content}")
        return "\n".join(parts)

    def compress_medium(self, records: list[ConversationRecord]) -> str:
        if not records:
            return ""
        parts = []
        for r in records:
            content = re.sub(r"(嗯|啊|哦|呢|吧|嘛|哈){2,}", r"\1", r.content)
            content = re.sub(
                r"(你好|嗨|hi|hello|在吗|在不在)[。！？，]*",
                "",
                content,
                flags=re.IGNORECASE,
            )
            content = re.sub(r"(……算了。){2,}", "……算了。", content)
            if len(content) > 200:
                content = content[:180] + "……"
            prefix = "弗洛洛" if r.role == "bot" else "对方"
            parts.append(f"[{r.date_str}]{prefix}: {content}")
        return "\n".join(parts)

    def compress_old(self, records: list[ConversationRecord]) -> str:
        if not records:
            return ""
        daily: dict[str, list] = {}
        for r in records:
            daily.setdefault(r.date_str, []).append(r)

        summaries = []
        for date_str, day_records in sorted(daily.items()):
            topics = []
            names = set()
            for r in day_records:
                if r.role == "user" and r.metadata.get("user_name"):
                    names.add(r.metadata["user_name"])
                topic = self._extract_topic(r.content)
                if topic and topic not in topics:
                    topics.append(topic)

            parts = [f"[{date_str}]"]
            if names:
                parts.append(f"和{'、'.join(names)}聊天")
            if topics:
                parts.append("; ".join(topics[:3]))
            if len(parts) > 1:
                summaries.append("，".join(parts))
        return "\n".join(summaries)

    def _extract_topic(self, content: str) -> str:
        patterns = [
            (r"吃(.{1,6})", "吃过{}"),
            (r"去(.{1,6})", "去过{}"),
            (r"音乐|曲子|演奏|演出|排练|指挥", "音乐"),
            (r"天气|下雨|下雪|晴天", "天气"),
            (r"作业|考试|加课|学生", "教学"),
            # forbidden_words removed to avoid hardcoding sensitive info
            (r"小提琴|提琴|乐谱", "乐器"),
            (r"饭|面|咖啡|茶|食物", "食物"),
        ]
        for pat, tpl in patterns:
            m = re.search(pat, content)
            if m:
                try:
                    return tpl.format(m.group(1))
                except (IndexError, ValueError):
                    return tpl
        return content[:15] + "…" if len(content) > 20 else ""

    # ==================== 构建注入内容 ====================

    def build_injection_context(self) -> str:
        recent, medium, old = [], [], []
        for r in self.conversations:
            d = r.days_ago
            if d <= self.TIER_RECENT_DAYS:
                recent.append(r)
            elif d <= self.TIER_MEDIUM_DAYS:
                medium.append(r)
            else:
                old.append(r)

        parts = []
        if old:
            s = self.compress_old(old)
            if s:
                parts.append("【更早的记忆】\n" + s)
        if medium:
            s = self.compress_medium(medium)
            if s:
                parts.append("【近期对话】\n" + s)
        if recent:
            s = self.compress_recent(recent)
            if s:
                parts.append("【最近对话】\n" + s)

        entries = self.diary_generator.get_recent_entries(3)
        if entries:
            diary_parts = []
            for e in entries:
                c = e.content[:100] + "…" if len(e.content) > 100 else e.content
                diary_parts.append(f"[{e.date}] {c}")
            parts.append("【最近日记】\n" + "\n".join(diary_parts))

        return "\n\n".join(parts)

    # ==================== 注入提示（精简，不构建独立 system prompt） ====================

    def get_injection_prompt(self) -> str:
        """返回压缩后的上下文文本，供主插件注入 session_context。
        不再构造独立的 system prompt——提示词由 Scriptor 统一管理。"""
        return self.build_injection_context()

    # ==================== 持久化 ====================

    def _save_conversations(self):
        fp = os.path.join(self.context_dir, "conversations.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(
                [r.to_dict() for r in self.conversations],
                f,
                ensure_ascii=False,
                indent=2,
            )

    def _load_conversations(self):
        fp = os.path.join(self.context_dir, "conversations.json")
        if os.path.exists(fp):
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    self.conversations = [
                        ConversationRecord.from_dict(d) for d in json.load(f)
                    ]
            except (json.JSONDecodeError, IOError):
                self.conversations = []

    def get_stats(self) -> dict:
        total = len(self.conversations)
        recent = len(
            [r for r in self.conversations if r.days_ago <= self.TIER_RECENT_DAYS]
        )
        medium = len(
            [
                r
                for r in self.conversations
                if self.TIER_RECENT_DAYS < r.days_ago <= self.TIER_MEDIUM_DAYS
            ]
        )
        old = total - recent - medium
        return {
            "total_conversations": total,
            "recent_tier": recent,
            "medium_tier": medium,
            "old_tier": old,
            "diary_count": len(self.diary_generator.get_all_dates()),
        }
