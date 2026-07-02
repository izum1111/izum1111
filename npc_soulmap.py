"""Interesting profile memory for mapped important NPC speakers."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


class NPCSoulMapManager:
    """Store only interesting profile facts for mapped NPC/user speakers."""

    DATA_VERSION = 1

    BORING_PATTERNS = (
        r"^(嗯+|哦+|好+|行+|可以|收到|知道了|谢谢|谢了)$",
        r"^(早|早安|晚安|午安|在吗|有人吗|hello|hi|嗨)$",
        r"^(哈+|哈哈+|hhh+|233+|草|笑死)$",
        r"^[。！？!?\s~…,.，、]+$",
    )
    COMMAND_PREFIXES = (
        "/",
        "!",
        "！",
        "日记",
        "生成日记",
        "世界",
        "NPC",
        "npc",
        "添加",
        "查看",
        "清除",
    )
    CATEGORY_KEYWORDS = {
        "重要互动": (
            "约",
            "见",
            "陪",
            "问",
            "提醒",
            "吵",
            "抱歉",
            "谢谢",
            "担心",
            "想你",
        ),
        "长期状态": (
            "最近",
            "一直",
            "长期",
            "准备",
            "计划",
            "目标",
            "考试",
            "演出",
            "工作",
            "项目",
        ),
        "压力/弱点": (
            "累",
            "压力",
            "怕",
            "担心",
            "焦虑",
            "崩溃",
            "失眠",
            "生病",
            "难受",
        ),
        "喜好/忌讳": ("喜欢", "讨厌", "不爱", "爱吃", "想吃", "忌口", "害怕"),
        "关系记忆": ("以前", "小时候", "记得", "那次", "上次", "第一次", "一起"),
        "秘密/反差": ("其实", "偷偷", "没告诉", "秘密", "装作", "忍着", "不想说"),
    }

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "world" / "npcs" / "soulmap.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": self.DATA_VERSION, "items_by_npc": {}}
        try:
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("root is not object")
            data.setdefault("version", self.DATA_VERSION)
            data.setdefault("items_by_npc", {})
            return data
        except Exception:
            return {"version": self.DATA_VERSION, "items_by_npc": {}}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _npc_value(npc: Any, attr: str, default: Any = "") -> Any:
        if isinstance(npc, dict):
            return npc.get(attr, default)
        return getattr(npc, attr, default)

    @staticmethod
    def _npc_meta(npc: Any) -> dict[str, Any]:
        if isinstance(npc, dict):
            return npc.get("metadata") or {}
        return getattr(npc, "metadata", None) or {}

    def _bucket(self, npc: Any, max_items: int | None = None) -> dict[str, Any]:
        npc_id = str(self._npc_value(npc, "id", "") or "")
        items_by_npc = self.data.setdefault("items_by_npc", {})
        bucket = items_by_npc.setdefault(npc_id, {"items": []})
        meta = self._npc_meta(npc)
        bucket.update(
            {
                "npc_id": npc_id,
                "npc_name": str(self._npc_value(npc, "name", "") or ""),
                "role": str(self._npc_value(npc, "role", "") or ""),
                "user_id": str(meta.get("user_id") or ""),
                "address_names": [
                    str(x) for x in meta.get("address_names", []) if str(x)
                ],
                "updated_at": self._now(),
            }
        )
        if max_items is not None:
            bucket["max_items"] = int(max_items)
        bucket.setdefault("items", [])
        return bucket

    def list_profiles(self) -> list[dict[str, Any]]:
        rows = []
        for bucket in (self.data.get("items_by_npc") or {}).values():
            if not isinstance(bucket, dict):
                continue
            items = [x for x in bucket.get("items", []) if isinstance(x, dict)]
            rows.append({**bucket, "items": items})
        rows.sort(
            key=lambda x: (len(x.get("items", [])), x.get("updated_at", "")),
            reverse=True,
        )
        return rows

    def get_profile(self, npc_id: str) -> dict[str, Any]:
        bucket = (self.data.get("items_by_npc") or {}).get(npc_id, {})
        if not isinstance(bucket, dict):
            return {"npc_id": npc_id, "items": []}
        items = [x for x in bucket.get("items", []) if isinstance(x, dict)]
        items.sort(
            key=lambda x: (float(x.get("score", 0) or 0), x.get("updated_at", "")),
            reverse=True,
        )
        return {**bucket, "items": items}

    def score_text(self, text: str) -> dict[str, Any]:
        clean = self._clean_text(text)
        if not clean:
            return {
                "score": 0.0,
                "field": "备注",
                "reason": "empty",
                "interesting": False,
            }
        for pat in self.BORING_PATTERNS:
            if re.search(pat, clean, re.I):
                return {
                    "score": 0.05,
                    "field": "闲聊",
                    "reason": "boring_short_reply",
                    "interesting": False,
                }
        if any(clean.startswith(prefix) for prefix in self.COMMAND_PREFIXES):
            return {
                "score": 0.08,
                "field": "命令",
                "reason": "command_like",
                "interesting": False,
            }

        score = 0.18
        reasons = []
        if len(clean) >= 12:
            score += 0.12
            reasons.append("具体表述")
        if len(clean) >= 28:
            score += 0.10
            reasons.append("信息量较高")
        if re.search(r"\d|今天|明天|昨天|周[一二三四五六日天]|月底|周末", clean):
            score += 0.08
            reasons.append("含时间/数字")
        if re.search(r"我|自己|家里|朋友|老师|学生|工作|身体|心情", clean):
            score += 0.08
            reasons.append("含个人状态")

        best_field = "备注"
        best_hits = 0
        for field, keywords in self.CATEGORY_KEYWORDS.items():
            hits = sum(1 for kw in keywords if kw in clean)
            if hits:
                score += min(0.28, hits * 0.10)
                reasons.append(field)
            if hits > best_hits:
                best_field = field
                best_hits = hits

        if re.search(
            r"其实|偷偷|第一次|记得|怕|压力|演出|考试|约|计划|喜欢|讨厌", clean
        ):
            score += 0.12
            reasons.append("可延展话题")

        score = max(0.0, min(1.0, score))
        return {
            "score": round(score, 3),
            "field": best_field,
            "reason": "、".join(dict.fromkeys(reasons)) or "普通信息",
            "interesting": score >= 0.55,
        }

    def auto_capture(
        self,
        npc: Any,
        text: str,
        *,
        min_score: float = 0.55,
        max_items: int = 24,
        source: str = "chat",
    ) -> dict[str, Any]:
        clean = self._clean_text(text)
        scored = self.score_text(clean)
        scored["min_score"] = float(min_score)
        if scored.get("score", 0) < float(min_score):
            return {"ok": False, "skipped": True, **scored}
        return self.upsert_item(
            npc,
            {
                "field": scored.get("field") or "备注",
                "text": clean,
                "score": scored.get("score", 0),
                "reason": scored.get("reason", ""),
                "source": source,
            },
            max_items=max_items,
            manual=False,
        )

    def upsert_item(
        self,
        npc: Any,
        item: dict[str, Any],
        *,
        max_items: int = 24,
        manual: bool = True,
    ) -> dict[str, Any]:
        bucket = self._bucket(npc, max_items=max_items)
        items = [x for x in bucket.get("items", []) if isinstance(x, dict)]
        text = self._clean_text(str(item.get("text") or ""))
        if not text:
            return {"ok": False, "error": "empty_text"}

        item_id = str(item.get("id") or "")
        now = self._now()
        existing = None
        if item_id:
            existing = next((x for x in items if x.get("id") == item_id), None)
        if existing is None:
            existing = self._find_similar(items, text)

        score = self._safe_score(item.get("score"), self.score_text(text)["score"])
        payload = {
            "field": str(item.get("field") or "备注").strip()[:32],
            "text": text[:280],
            "score": score,
            "reason": str(item.get("reason") or "").strip()[:120],
            "source": str(item.get("source") or ("manual" if manual else "chat")),
            "updated_at": now,
            "last_seen": now,
        }
        if existing:
            existing.update(payload)
            existing["hits"] = int(existing.get("hits", 1) or 1) + (0 if manual else 1)
            item_id = existing.get("id")
        else:
            payload.update(
                {
                    "id": item_id or f"nsm_{int(time.time() * 1000)}_{uuid4().hex[:8]}",
                    "created_at": now,
                    "hits": 1,
                }
            )
            items.append(payload)
            item_id = payload["id"]

        items.sort(
            key=lambda x: (float(x.get("score", 0) or 0), x.get("updated_at", "")),
            reverse=True,
        )
        bucket["items"] = items[: max(1, int(max_items))]
        self._save()
        return {
            "ok": True,
            "npc_id": bucket.get("npc_id"),
            "item_id": item_id,
            "profile": bucket,
        }

    def delete_item(self, npc_id: str, item_id: str) -> dict[str, Any]:
        bucket = (self.data.get("items_by_npc") or {}).get(npc_id)
        if not isinstance(bucket, dict):
            return {"ok": False, "error": "npc_not_found"}
        old = [x for x in bucket.get("items", []) if isinstance(x, dict)]
        new = [x for x in old if x.get("id") != item_id]
        if len(new) == len(old):
            return {"ok": False, "error": "item_not_found"}
        bucket["items"] = new
        bucket["updated_at"] = self._now()
        self._save()
        return {"ok": True, "npc_id": npc_id, "deleted": item_id, "profile": bucket}

    def clear_profile(self, npc_id: str) -> dict[str, Any]:
        bucket = (self.data.get("items_by_npc") or {}).get(npc_id)
        if not isinstance(bucket, dict):
            return {"ok": False, "error": "npc_not_found"}
        bucket["items"] = []
        bucket["updated_at"] = self._now()
        self._save()
        return {"ok": True, "npc_id": npc_id, "profile": bucket}

    def set_limit(self, npc_id: str, max_items: int) -> dict[str, Any]:
        bucket = (self.data.get("items_by_npc") or {}).setdefault(
            npc_id, {"npc_id": npc_id, "items": []}
        )
        if not isinstance(bucket, dict):
            return {"ok": False, "error": "npc_not_found"}
        max_items = max(1, min(200, int(max_items)))
        items = [x for x in bucket.get("items", []) if isinstance(x, dict)]
        items.sort(
            key=lambda x: (float(x.get("score", 0) or 0), x.get("updated_at", "")),
            reverse=True,
        )
        bucket["max_items"] = max_items
        bucket["items"] = items[:max_items]
        bucket["updated_at"] = self._now()
        self._save()
        return {"ok": True, "npc_id": npc_id, "max_items": max_items, "profile": bucket}

    def format_prompt_context(
        self, npc_id: str, limit: int = 6, min_score: float = 0.55
    ) -> str:
        profile = self.get_profile(npc_id)
        items = [
            x
            for x in profile.get("items", [])
            if float(x.get("score", 0) or 0) >= float(min_score)
        ][: max(1, int(limit))]
        if not items:
            return ""
        lines = ["[当前聊天对象画像]"]
        for item in items:
            lines.append(
                f"- {item.get('field', '备注')}({float(item.get('score', 0) or 0):.2f}): {item.get('text', '')}"
            )
        lines.append(
            "使用方式：这些是当前聊天对象长期画像中较有趣、可延展的事实；只在自然相关时轻轻呼应，不要逐条复述。"
        )
        return "\n".join(lines)

    @staticmethod
    def _clean_text(text: str) -> str:
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        text = re.sub(r"\[CQ:[^\]]+\]", "", text).strip()
        return text

    @staticmethod
    def _safe_score(value: Any, default: float) -> float:
        try:
            score = float(value)
        except (TypeError, ValueError):
            score = float(default)
        return round(max(0.0, min(1.0, score)), 3)

    @staticmethod
    def _find_similar(items: list[dict[str, Any]], text: str) -> dict[str, Any] | None:
        norm = re.sub(r"\W+", "", text.lower())
        if not norm:
            return None
        for item in items:
            old = re.sub(r"\W+", "", str(item.get("text", "")).lower())
            if not old:
                continue
            if norm == old or norm in old or old in norm:
                return item
            overlap = len(set(norm) & set(old)) / max(1, len(set(norm) | set(old)))
            if overlap >= 0.82:
                return item
        return None
