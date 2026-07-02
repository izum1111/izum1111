"""
Diary persistence and v3 prompt execution.

The world core owns facts.  This module only asks the provider to write from a
world-built prompt, then saves and retrieves diary entries.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Optional


class DiaryEntry:
    def __init__(self, date: str, content: str, metadata: dict = None):
        self.date = date
        self.content = content
        self.metadata = metadata or {}

    def to_dict(self) -> dict:
        return {"date": self.date, "content": self.content, "metadata": self.metadata}

    @classmethod
    def from_dict(cls, data: dict) -> "DiaryEntry":
        return cls(
            date=data.get("date", ""),
            content=data.get("content", ""),
            metadata=data.get("metadata", {}),
        )


class DiaryGenerator:
    def __init__(self, var_lib_manager, diary_dir: str, context):
        self.var_libs = var_lib_manager
        self.diary_dir = diary_dir
        self.context = context
        os.makedirs(diary_dir, exist_ok=True)

    async def generate_diary_from_prompt(
        self,
        date: str,
        prompt: str,
        metadata: dict = None,
        session_id: str = "phrolova_diary_v3",
    ) -> DiaryEntry:
        provider = self.context.get_using_provider()
        llm_response = await provider.text_chat(prompt=prompt, session_id=session_id)
        diary_text = (
            llm_response.completion_text
            if hasattr(llm_response, "completion_text")
            else str(llm_response)
        )
        if diary_text:
            diary_text = self._clean_llm_output(diary_text)

        if diary_text and not self._validate_diary(diary_text):
            retry_prompt = (
                prompt
                + "\n\n# 修正要求\n请重新写。必须是第一人称日记正文，至少200字，不要标题，不要解释。"
            )
            llm_response = await provider.text_chat(
                prompt=retry_prompt,
                session_id=session_id + "_retry",
            )
            diary_text = (
                llm_response.completion_text
                if hasattr(llm_response, "completion_text")
                else str(llm_response)
            )
            if diary_text:
                diary_text = self._clean_llm_output(diary_text)

        if not self._validate_diary(diary_text):
            raise RuntimeError(
                "LLM 返回的日记内容为空或格式不合格，请检查当前 Provider 输出。"
            )

        entry = DiaryEntry(
            date=date,
            content=diary_text or "",
            metadata={
                **(metadata or {}),
                "generator": "life_core_v3",
            },
        )
        # Extract post-diary affect delta from LLM output
        affect_delta = self._extract_affect_delta(diary_text)
        if affect_delta:
            entry.metadata["post_diary_affect_delta"] = affect_delta
        self._save_entry(entry)
        return entry

    @staticmethod
    def _extract_affect_delta(text: str) -> dict | None:
        """Extract JSON affect delta from end of diary text."""
        import re

        if not text:
            return None
        # Look for JSON pattern at the end: {"tension": -0.05, "warmth": 0.03, ...}
        match = re.search(
            r'\{[^{}]*"tension"[^{}]*"warmth"[^{}]*\}|\{[^{}]*"warmth"[^{}]*"tension"[^{}]*\}',
            text,
        )
        if not match:
            # Try generic JSON block
            match = re.search(r"\{[^{}]{20,200}\}", text[-400:])
        if match:
            try:
                import json

                delta = json.loads(match.group())
                return {
                    k: float(v)
                    for k, v in delta.items()
                    if isinstance(v, (int, float)) and abs(v) < 0.5
                }
            except Exception:
                pass
        return None

    def get_entry(self, date: str) -> Optional[DiaryEntry]:
        fp = os.path.join(self.diary_dir, f"{date}.json")
        if os.path.exists(fp):
            with open(fp, "r", encoding="utf-8") as f:
                return DiaryEntry.from_dict(json.load(f))
        return None

    def get_recent_entries(self, days: int = 7) -> list[DiaryEntry]:
        entries = []
        for i in range(days):
            d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            entry = self.get_entry(d)
            if entry:
                entries.append(entry)
        return entries

    def get_all_dates(self) -> list[str]:
        dates = []
        if not os.path.isdir(self.diary_dir):
            return dates
        for name in os.listdir(self.diary_dir):
            if name.endswith(".json"):
                dates.append(name.replace(".json", ""))
        return sorted(dates)

    def search_diary(self, keyword: str) -> list[DiaryEntry]:
        results = []
        if not os.path.isdir(self.diary_dir):
            return results
        for name in os.listdir(self.diary_dir):
            if not name.endswith(".json"):
                continue
            fp = os.path.join(self.diary_dir, name)
            with open(fp, "r", encoding="utf-8") as f:
                data = json.load(f)
            if keyword.lower() in data.get("content", "").lower():
                results.append(DiaryEntry.from_dict(data))
        return sorted(results, key=lambda item: item.date)

    def delete_entry(self, date: str) -> bool:
        fp = os.path.join(self.diary_dir, f"{date}.json")
        if os.path.exists(fp):
            os.remove(fp)
            return True
        return False

    def _save_entry(self, entry: DiaryEntry):
        fp = os.path.join(self.diary_dir, f"{entry.date}.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(entry.to_dict(), f, ensure_ascii=False, indent=2)

    @staticmethod
    def _clean_llm_output(text: str) -> str:
        text = text.strip()
        for prefix in ("# ", "**", "```", "日记", "【"):
            if text.startswith(prefix):
                index = text.find("\n")
                if index > 0:
                    text = text[index + 1 :].strip()
        return text.strip()

    @staticmethod
    def _validate_diary(content: str) -> bool:
        if not content or len(content) < 100:
            return False
        if content.count("?") / max(1, len(content)) > 0.35:
            return False
        if "我" not in content:
            return False
        bad = ["哈哈", "666", "绝绝子", "yyds", "家人们", "宝子们", "集美"]
        return not any(item in content for item in bad)

    # ── Task 5: 日记后主动回复 ──

    async def generate_casual_reply(self, diary_content: str, date: str) -> str | None:
        prompt = "你是弗洛洛。你刚写完今天的日记。现在你想随意说一句话——\n"
        prompt += "不是复述日记，不是总结，就是写完日记后嘴里残留的一个念头。\n"
        prompt += "一句话，不超过30字。可以是半句话。可以是自言自语。\n"
        prompt += f"刚刚写的日记是关于：{diary_content[:200]}\n\n"
        prompt += "不要解释，不要打招呼，不要说'我刚写了日记'。\n"
        prompt += "直接输出这句话。"
        try:
            provider = self.context.get_using_provider()
            response = await provider.text_chat(
                prompt=prompt, session_id="phrolova_casual_reply"
            )
            text = (
                response.completion_text
                if hasattr(response, "completion_text")
                else str(response)
            )
            return text.strip().strip('"').strip("'")[:60] if text else None
        except Exception:
            return None
