"""LLM-picked diary highlights for proactive chat context."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any


HIGHLIGHT_TYPES = {
    "npc_interaction",
    "main_activity",
    "funny_moment",
    "long_schedule",
    "goal_or_purchase",
    "emotional_afterglow",
    "unexpected_event",
    "money_or_work_pressure",
}


class InterestingHighlightsManager:
    def __init__(self, data_dir: str, context):
        self.data_dir = data_dir
        self.context = context
        self.path = os.path.join(data_dir, "world", "interesting_highlights.json")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)

    def list_records(self, limit: int | None = None) -> list[dict[str, Any]]:
        records = self._load().get("items", [])
        records = [r for r in records if isinstance(r, dict)]
        records.sort(key=lambda r: str(r.get("date", "")), reverse=True)
        if limit and limit > 0:
            records = records[:limit]
        return records

    def get(self, date: str) -> dict[str, Any] | None:
        for record in self.list_records():
            if record.get("date") == date:
                return record
        return None

    async def generate(
        self,
        *,
        date: str,
        diary_content: str,
        snapshot: Any = None,
        threshold: float = 0.62,
        max_items: int = 5,
    ) -> dict[str, Any]:
        max_items = max(1, min(8, int(max_items or 5)))
        threshold = self._clamp(float(threshold), 0.0, 1.0)
        prompt = self._build_prompt(
            date=date,
            diary_content=diary_content,
            snapshot=snapshot,
            max_items=max_items,
        )
        try:
            provider = self.context.get_using_provider()
            response = await provider.text_chat(
                prompt=prompt,
                session_id=f"phrolova_interesting_highlights_{date}",
            )
            raw = (
                response.completion_text
                if hasattr(response, "completion_text")
                else str(response)
            )
            parsed = self._parse_json(raw)
            record = self._normalize_record(
                parsed,
                date=date,
                threshold=threshold,
                max_items=max_items,
                raw_preview=str(raw or "")[:500],
            )
        except Exception as exc:
            record = self._failed_record(date, threshold, str(exc))
        self.upsert(record)
        return record

    def upsert(self, record: dict[str, Any]) -> dict[str, Any]:
        data = self._load()
        items = [r for r in data.get("items", []) if isinstance(r, dict)]
        date = str(record.get("date", ""))
        replaced = False
        out: list[dict[str, Any]] = []
        for item in items:
            if item.get("date") == date:
                old_created = item.get("created_at")
                merged = dict(record)
                if old_created and not merged.get("created_at"):
                    merged["created_at"] = old_created
                out.append(merged)
                replaced = True
            else:
                out.append(item)
        if not replaced:
            out.append(record)
        out.sort(key=lambda r: str(r.get("date", "")), reverse=True)
        data = {
            "version": 1,
            "updated_at": self._now(),
            "items": out,
        }
        self._save(data)
        return record

    def _load(self) -> dict[str, Any]:
        if not os.path.exists(self.path):
            return {"version": 1, "items": []}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("items", [])
                return data
            if isinstance(data, list):
                return {"version": 1, "items": data}
        except Exception:
            pass
        return {"version": 1, "items": []}

    def _save(self, data: dict[str, Any]) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def _build_prompt(
        self,
        *,
        date: str,
        diary_content: str,
        snapshot: Any,
        max_items: int,
    ) -> str:
        facts = self._snapshot_fact_block(snapshot)
        return f"""你要从弗洛洛刚写完的日记里挑出适合触发群聊主动发言的有趣内容。

要求：
1. 只提取日记和世界快照中真实出现或明确支撑的内容，不要编造。
2. 有趣内容包括但不限于：和重要 NPC 的互动、今天最重要的事情、发生的轻微趣事、长日程/巡演/旅行/课程等状态、目标或消费犹豫、情绪余韵、突发事件。
3. 评分 score 使用 0 到 1。0.75 以上表示很适合拿来主动开口；0.55-0.74 表示可用但一般；低于 0.55 表示今天没有足够自然的主动话题。
4. talk_angle 写成一句“可以怎样自然开口”的方向，不要写成要直接发送的话。
5. highlights 最多 {max_items} 条。每条必须有 type/title/detail/talk_angle/score。
6. type 只能从这些值里选择：npc_interaction, main_activity, funny_moment, long_schedule, goal_or_purchase, emotional_afterglow, unexpected_event, money_or_work_pressure。
7. 只输出 JSON，不要 Markdown，不要解释。

输出格式：
{{
  "score": 0.0,
  "summary": "今天最值得作为主动话题的核心动机",
  "talk_angle": "适合主动开口的方向",
  "highlights": [
    {{
      "type": "npc_interaction",
      "title": "短标题",
      "detail": "具体发生了什么",
      "talk_angle": "如何自然接成一句群聊话题",
      "score": 0.0,
      "npc_names": ["可选"],
      "evidence": "来自日记或快照的依据"
    }}
  ]
}}

# 日期
{date}

# 生成后的日记
{self._clip(diary_content, 2600)}

# 当天世界快照摘要
{facts}
"""

    def _snapshot_fact_block(self, snapshot: Any) -> str:
        if snapshot is None:
            return "无快照。"
        data = snapshot.to_dict() if hasattr(snapshot, "to_dict") else snapshot
        if not isinstance(data, dict):
            return "无快照。"
        lines: list[str] = []
        mood = data.get("mood_state") or {}
        if isinstance(mood, dict):
            lines.append(
                "心情："
                + " / ".join(
                    x
                    for x in [
                        str(mood.get("base_mood") or ""),
                        str(mood.get("surface_mood") or ""),
                        str(mood.get("afterglow") or ""),
                        str(mood.get("private_thought") or ""),
                    ]
                    if x
                )
            )
        self._append_dict_items(lines, "时间线", data.get("timeline"), 8)
        self._append_dict_items(lines, "事件", data.get("events"), 6)
        self._append_dict_items(lines, "NPC影响", data.get("npc_impacts"), 6)
        self._append_dict_items(lines, "目标", data.get("goals_in_focus"), 5)
        self._append_dict_items(lines, "机会", data.get("opportunities"), 5)
        self._append_dict_items(lines, "流水", data.get("money_changes"), 6)
        affect = data.get("affect_context") or {}
        if isinstance(affect, dict):
            summary = affect.get("summary") or ""
            if summary:
                lines.append(f"情绪惯性：{self._clip(summary, 240)}")
            self._append_dict_items(lines, "情绪锚点", affect.get("anchors"), 5)
        seeds = data.get("diary_seeds") or []
        if isinstance(seeds, list) and seeds:
            lines.append("日记素材：")
            lines.extend(f"- {self._clip(x, 180)}" for x in seeds[:8])
        refs = data.get("rag_refs") or []
        if isinstance(refs, list) and refs:
            lines.append("相关记忆：")
            lines.extend(f"- {self._clip(x, 180)}" for x in refs[:6])
        return "\n".join(line for line in lines if str(line).strip()) or "无快照摘要。"

    def _append_dict_items(
        self,
        lines: list[str],
        label: str,
        items: Any,
        limit: int,
    ) -> None:
        if not isinstance(items, list) or not items:
            return
        lines.append(f"{label}：")
        for item in items[:limit]:
            if isinstance(item, dict):
                text = "；".join(
                    str(v)
                    for k, v in item.items()
                    if k not in {"metadata", "refs"} and v not in ("", None, [], {})
                )
            else:
                text = str(item)
            lines.append(f"- {self._clip(text, 220)}")

    def _normalize_record(
        self,
        parsed: dict[str, Any],
        *,
        date: str,
        threshold: float,
        max_items: int,
        raw_preview: str,
    ) -> dict[str, Any]:
        if not isinstance(parsed, dict):
            parsed = {}
        score = self._clamp(self._as_float(parsed.get("score"), 0.0), 0.0, 1.0)
        highlights = []
        for item in (parsed.get("highlights") or [])[:max_items]:
            if not isinstance(item, dict):
                continue
            item_score = self._clamp(self._as_float(item.get("score"), score), 0.0, 1.0)
            kind = str(item.get("type") or "main_activity").strip()
            if kind not in HIGHLIGHT_TYPES:
                kind = "main_activity"
            title = self._clip(item.get("title") or "", 80)
            detail = self._clip(item.get("detail") or item.get("evidence") or "", 360)
            talk_angle = self._clip(item.get("talk_angle") or "", 220)
            if not title and not detail:
                continue
            highlights.append(
                {
                    "type": kind,
                    "title": title or detail[:40],
                    "detail": detail,
                    "talk_angle": talk_angle,
                    "score": item_score,
                    "npc_names": self._safe_str_list(item.get("npc_names"))[:5],
                    "evidence": self._clip(item.get("evidence") or "", 260),
                }
            )
        pass_threshold = bool(score >= threshold and highlights)
        now = self._now()
        return {
            "date": date,
            "score": score,
            "threshold": threshold,
            "pass_threshold": pass_threshold,
            "summary": self._clip(parsed.get("summary") or "", 260),
            "talk_angle": self._clip(parsed.get("talk_angle") or "", 260),
            "highlights": highlights,
            "created_at": now,
            "updated_at": now,
            "source": "llm",
            "prompt_version": "interesting_highlights_v1",
            "raw_preview": raw_preview,
        }

    def _failed_record(self, date: str, threshold: float, error: str) -> dict[str, Any]:
        now = self._now()
        return {
            "date": date,
            "score": 0.0,
            "threshold": threshold,
            "pass_threshold": False,
            "summary": "",
            "talk_angle": "",
            "highlights": [],
            "created_at": now,
            "updated_at": now,
            "source": "llm",
            "prompt_version": "interesting_highlights_v1",
            "error": self._clip(error, 300),
        }

    def _parse_json(self, text: str) -> dict[str, Any]:
        raw = (text or "").strip()
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            pass
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(raw[start : end + 1])
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}
        return {}

    @staticmethod
    def _safe_str_list(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        if value:
            return [str(value).strip()]
        return []

    @staticmethod
    def _clip(value: Any, limit: int) -> str:
        text = " ".join(str(value or "").split())
        if len(text) <= limit:
            return text
        return text[: max(0, limit - 3)] + "..."

    @staticmethod
    def _as_float(value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
