"""
Outline injection manager and multi-NPC coordinator.

OutlineManager: admin CRUD for NPC today/tomorrow outlines.
OutlineCoordinator: parses joint outlines across multiple NPCs.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .npc import NPCManager
from .models import NPC


_KOWN_NPC_NAMES: dict[str, str] = {
    "泉": "npc_quan",
    "薯条上将": "npc_general_shu",
    "薯条": "npc_general_shu",
    "鱼": "npc_fish",
    "凉": "npc_liang",
    "羽墨": "npc_yumo",
    "整宵安眠": "npc_all_night_sleeper",
    "安眠": "npc_all_night_sleeper",
}


class OutlineManager:
    """
    大纲注入管理器。
    支持单NPC和多NPC联合大纲的管理员CRUD。
    """

    def __init__(self, npc_manager: NPCManager):
        self.npc_mgr = npc_manager

    def set_today_outline(self, npc_id: str, outline: str) -> dict:
        """注入今日大纲（日记生成前调用）。"""
        npc = self.npc_mgr.get(npc_id)
        if not npc:
            return {"ok": False, "error": "npc_not_found", "id": npc_id}
        npc.today_outline = outline
        npc.outline_updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        npc.outline_source = "admin"
        npc.today_outline_consumed = False
        self.npc_mgr.upsert(npc)
        return {"ok": True, "npc_id": npc_id, "slot": "today", "outline": outline}

    def set_tomorrow_outline(self, npc_id: str, outline: str) -> dict:
        """注入明日大纲（今天结束时调用）。"""
        npc = self.npc_mgr.get(npc_id)
        if not npc:
            return {"ok": False, "error": "npc_not_found", "id": npc_id}
        npc.tomorrow_outline = outline
        npc.outline_updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        npc.outline_source = "admin"
        self.npc_mgr.upsert(npc)
        return {"ok": True, "npc_id": npc_id, "slot": "tomorrow", "outline": outline}

    def set_joint_outline(self, npc_ids: list[str], outline: str) -> dict:
        """
        联合大纲：为多个NPC同时注入同一大纲。
        每个NPC的today_outline被设为相同值，outline_source标记为"joint"。
        """
        results = []
        for nid in npc_ids:
            npc = self.npc_mgr.get(nid)
            if not npc:
                results.append({"npc_id": nid, "ok": False, "error": "not_found"})
                continue
            npc.today_outline = outline
            npc.outline_updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
            npc.outline_source = "joint"
            npc.today_outline_consumed = False
            self.npc_mgr.upsert(npc)
            results.append({"npc_id": nid, "ok": True})
        return {
            "ok": all(r["ok"] for r in results),
            "outline": outline,
            "results": results,
        }

    def get_outline(self, npc_id: str) -> dict:
        """查看NPC的大纲状态。"""
        npc = self.npc_mgr.get(npc_id)
        if not npc:
            return {"ok": False, "error": "not_found"}
        return {
            "ok": True,
            "npc_id": npc_id,
            "npc_name": npc.name,
            "today_outline": npc.today_outline,
            "tomorrow_outline": npc.tomorrow_outline,
            "outline_source": npc.outline_source,
            "outline_updated_at": npc.outline_updated_at,
            "today_outline_consumed": npc.today_outline_consumed,
        }

    def clear_outline(self, npc_id: str, slot: str = "all") -> dict:
        """清除大纲：today / tomorrow / all。"""
        npc = self.npc_mgr.get(npc_id)
        if not npc:
            return {"ok": False, "error": "not_found"}
        if slot in ("today", "all"):
            npc.today_outline = ""
            npc.today_outline_consumed = False
        if slot in ("tomorrow", "all"):
            npc.tomorrow_outline = ""
        npc.outline_updated_at = ""
        npc.outline_source = ""
        self.npc_mgr.upsert(npc)
        return {"ok": True, "npc_id": npc_id, "cleared": slot}

    def resolve_npc_id(self, name_or_id: str) -> str | None:
        """通过名称或ID模糊匹配NPC。"""
        # 精确ID匹配
        if self.npc_mgr.get(name_or_id):
            return name_or_id
        # 已知名称映射
        if name_or_id in _KOWN_NPC_NAMES:
            return _KOWN_NPC_NAMES[name_or_id]
        # 全局模糊匹配
        for npc in self.npc_mgr.npcs():
            if name_or_id in npc.name or name_or_id in npc.id:
                return npc.id
        return None

    def parse_joint_targets(self, text: str) -> list[str]:
        """解析联合大纲文本中的NPC提及。返回NPC ID列表。"""
        found = []
        # 按逗号/顿号/空格分割
        parts = re.split(r"[,，、\s]+", text)
        for part in parts:
            nid = self.resolve_npc_id(part.strip())
            if nid and nid not in found:
                found.append(nid)
        return found


class OutlineCoordinator:
    """
    多NPC故事协调器。
    当联合大纲涉及多个重要NPC时，生成协调提示词。
    """

    def __init__(self, npc_manager: NPCManager):
        self.npc_mgr = npc_manager

    def build_coordinated_prompt(
        self,
        date: str,
        outline: str,
        npc_ids: list[str],
    ) -> dict[str, str]:
        """
        为每个NPC生成协调后的日记提示词附加块。
        返回 {npc_id: 附加提示词文本}。
        """
        npcs = [self.npc_mgr.get(nid) for nid in npc_ids if self.npc_mgr.get(nid)]
        npcs = [n for n in npcs if n]

        if len(npcs) <= 1:
            return {}

        result = {}
        event_desc = self._extract_event_core(outline)
        other_names = [n.name for n in npcs]

        for npc in npcs:
            others = [name for name in other_names if name != npc.name]
            result[npc.id] = (
                f"[多NPC联合事件]\n"
                f"今天是和其他NPC共同经历的一天。事件核心：{event_desc}\n"
                f"共同参与者：{'、'.join(others)}\n"
                f"要求：你和其他NPC经历的是同一件事，事实细节（时间、地点、事件经过）必须一致。\n"
                f"但你的日记用 {npc.name} 的视角来写——你看到的、感受到的、在意的东西和别人不一样。\n"
                f"不要提到『其他人也会写日记』这件事。"
            )
        return result

    @staticmethod
    def _extract_event_core(outline: str) -> str:
        """从大纲中提取事件核心描述。"""
        cleaned = outline.strip()
        if len(cleaned) > 80:
            cleaned = cleaned[:80] + "……"
        return cleaned

    def validate_consistency(
        self, diaries: dict[str, str], npc_ids: list[str]
    ) -> list[str]:
        """验证多篇日记的一致性。返回矛盾点列表。"""
        # 这是一个简版一致性检查——更深入的检查在LLM生成时处理
        issues = []
        present_ids = [nid for nid in npc_ids if nid in diaries]
        if len(present_ids) < 2:
            return issues
        # 检查基本事实一致性（日记长度差异过大可能说明没围绕同一事件）
        lengths = {nid: len(diaries[nid]) for nid in present_ids}
        max_len = max(lengths.values())
        min_len = min(lengths.values())
        if max_len > 0 and min_len / max_len < 0.3:
            npc_names = [
                self.npc_mgr.get(nid).name
                for nid in present_ids
                if self.npc_mgr.get(nid)
            ]
            issues.append(f"日记长度差异大：{'、'.join(npc_names)} 可能没围绕同一事件")
        return issues
