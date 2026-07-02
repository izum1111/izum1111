"""
Flololo-NPC encounter system.

Random encounters (5-10% daily) and manual encounters (100%).
"""

from __future__ import annotations

import random
from typing import Any

from .models import NPC
from .npc import NPCManager
from .grid_map import GridMapManager


_ENCOUNTER_TYPES = [
    ("casual_greeting", "偶遇打招呼", 0.4, "低"),
    ("short_chat", "短暂交谈", 0.3, "低"),
    ("help_request", "被求助", 0.1, "中"),
    ("shared_activity", "一起做了什么", 0.1, "中"),
    ("story_trigger", "触发故事", 0.1, "高"),
]


_ENCOUNTER_SCENES: dict[str, list[str]] = {
    "casual_greeting": [
        "在街上碰见了，对方先看见你，点了个头。你也点了点头。然后各自走了。",
        "拐过巷口的时候差点撞上。两人都愣了一下，然后同时说「哦，是你」。",
    ],
    "short_chat": [
        "对方停下来问你最近怎么样。你说还行。他／她笑了一下说那就好。聊了大概两三分钟。",
        "在店门口遇见，对方问你是不是刚从城里回来。你说对。又问今天热不热。你说还行。",
    ],
    "help_request": [
        "对方说有个小忙想请你帮一下，语气有点犹豫。你问什么事。他／她说算了也不是很急——但表情不是这个意思。",
    ],
    "shared_activity": [
        "一起在路边的长椅上坐了一会儿。没说什么话，但也没觉得尴尬。",
    ],
    "story_trigger": [
        "对方说起一件很久以前的事。你不太记得了，但你听着。他／她说完了之后沉默了一会儿。",
    ],
}


class NPCMeetSystem:
    """弗洛洛与NPC的相遇系统。"""

    def __init__(self, npc_manager: NPCManager, grid_map: GridMapManager):
        self.npc_mgr = npc_manager
        self.gm = grid_map

    def should_encounter(
        self,
        phrolova_coord: str,
        is_manual: bool = False,
        days_since_last_outing: int = 0,
    ) -> dict | None:
        """
        判断是否触发相遇。
        - 手动触发: 100%
        - 随机触发: 基础8% + 加成
        """
        if is_manual:
            return self._generate_encounter(phrolova_coord, guaranteed=True)

        base = 0.08
        bonus = 0.0
        pool = self.gm.get_encounter_pool(phrolova_coord)
        if not pool:
            return None

        # 池中有故事性NPC +2%
        if any(
            self.npc_mgr.get(nid) and self.npc_mgr.get(nid).sub_type == "important"
            for nid in pool
        ):
            bonus += 0.02
        # 池中有乱晃NPC +3%
        roaming_here = self._roaming_at(phrolova_coord)
        if roaming_here:
            bonus += 0.03
        # 长期没出门 +5%
        if days_since_last_outing >= 3:
            bonus += 0.05

        if random.random() < min(base + bonus, 0.20):
            return self._generate_encounter(phrolova_coord, guaranteed=False)
        return None

    def manual_meet(self, npc_id: str) -> dict:
        """手动指定见某个NPC。"""
        npc = self.npc_mgr.get(npc_id)
        if not npc:
            return {"ok": False, "error": "npc_not_found"}
        return {
            "ok": True,
            "type": "manual_meet",
            "npc_id": npc_id,
            "npc_name": npc.name,
            "is_manual": True,
            "scene": f"今天专门去找了{npc.name}。",
            "memory_impact": "高",
        }

    def _generate_encounter(self, coord: str, guaranteed: bool = False) -> dict | None:
        pool = self.gm.get_encounter_pool(coord)
        if not pool:
            return None
        # 选择相遇NPC
        npc_id = random.choice(pool)
        npc = self.npc_mgr.get(npc_id)
        npc_name = npc.name if npc else npc_id

        # 选择相遇类型
        if guaranteed:
            types = _ENCOUNTER_TYPES[:]
        else:
            types = _ENCOUNTER_TYPES

        weights = [t[2] for t in types]
        chosen = random.choices(types, weights=weights, k=1)[0]
        type_key, type_label, _, impact = chosen

        scene = random.choice(_ENCOUNTER_SCENES.get(type_key, ["遇见了。"]))
        cell = self.gm.get_cell_by_coord(coord)
        location_name = cell["name"] if cell else coord

        return {
            "ok": True,
            "type": type_key,
            "type_label": type_label,
            "npc_id": npc_id,
            "npc_name": npc_name,
            "location": location_name,
            "location_coord": coord,
            "scene": f"在{location_name}遇到{npc_name}。{scene}",
            "memory_impact": impact,
            "is_manual": guaranteed,
        }

    def _roaming_at(self, coord: str) -> list[str]:
        """返回当前格子的乱晃NPC ID列表。"""
        roaming_positions = {}
        result = []
        for npc in self.npc_mgr.npcs():
            if npc.movement_type == "roaming" and npc.current_grid == coord:
                result.append(npc.id)
        return result
