"""
Multi-day event chain tracker.

Each chain represents a narrative thread that unfolds over several days.
Chains can involve NPCs, goals, locations, or ambient world changes.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from .storage import JsonStore, stable_id

# Built-in chain templates that can spawn organically
CHAIN_TEMPLATES: list[dict[str, Any]] = [
    {
        "id_template": "chain_student_exam",
        "name": "凉的音乐学院考试",
        "npc_ids": ["npc_student_nanxi"],
        "duration_days": 21,
        "stages": [
            "考试临近，练习强度变高",
            "发现自己有一段曲子一直过不去",
            "焦虑感上升，开始频繁确认时间",
            "考试前一天，反复练同一段",
            "考试当天",
        ],
    },
    {
        "id_template": "chain_luthier_competition",
        "name": "段宏的制琴比赛",
        "npc_ids": ["npc_luthier_shen"],
        "duration_days": 14,
        "stages": [
            "收到一个制琴交流活动的消息",
            "开始翻找以前的材料",
            "决定参加，准备作品",
            "作品收尾阶段",
            "交流活动",
        ],
    },
    {
        "id_template": "chain_violin_dream",
        "name": "手工红木小提琴的心思",
        "goal_ids": ["goal_hongmu_violin"],
        "duration_days": 30,
        "stages": [
            "开始在页面看它的参数和价格",
            "犹豫要不要去试琴",
            "去旧琴坊看了一次，没有说要买",
            "认真计算预算和分期",
            "做决定的关键时刻",
        ],
    },
    {
        "id_template": "chain_quan_work",
        "name": "泉的工作变动",
        "npc_ids": ["npc_quan"],
        "duration_days": 10,
        "stages": [
            "泉似乎有新的工作安排",
            "他在城里和南溪巷之间来回的频率变了",
            "提了一句可能有变动，但没有细说",
            "决定已做出，等合适的时机说",
        ],
    },
    {
        "id_template": "chain_aunt_lin_health",
        "name": "林姨的身体",
        "npc_ids": ["npc_aunt_lin"],
        "duration_days": 14,
        "stages": [
            "林姨最近咳嗽，说换季了没事",
            "厨房里开始少放辣",
            "去余医生那里拿了一次药",
            "被余医生建议休息几天",
        ],
    },
]


class StoryChainManager:
    """Tracks and progresses multi-day narrative chains."""

    def __init__(self, store: JsonStore):
        self.store = store

    def ensure_defaults(self) -> None:
        self.store.ensure_json("story_chains", "active.json", default=[])
        self.store.ensure_json("story_chains", "history.json", default=[])

    def active_chains(self) -> list[dict]:
        return self.store.read_json("story_chains", "active.json", default=[])

    def spawn_if_needed(self, date: str, state) -> list[dict]:
        """Attempt to spawn new chains based on current world state."""
        active = self.active_chains()
        active_ids = {c.get("template_id") for c in active}
        spawned = []

        for template in CHAIN_TEMPLATES:
            tid = template["id_template"]
            if tid in active_ids:
                continue
            rng = random.Random(stable_id("chain_spawn", date, tid))
            # Check preconditions
            npc_ok = True
            for nid in template.get("npc_ids", []):
                if nid == "npc_student_nanxi" and state:
                    pass  # always eligible
            budget_ok = rng.random() < 0.12  # 12% base spawn rate per day

            # Check goal-based chains
            if tid == "chain_violin_dream":
                budget_ok = rng.random() < 0.08
                if state and hasattr(state, "balance"):
                    if state.balance > 80000:
                        budget_ok = rng.random() < 0.15

            if not budget_ok:
                continue

            chain = {
                "id": stable_id("chain", date, tid),
                "template_id": tid,
                "name": template["name"],
                "start_date": date,
                "current_stage": 0,
                "total_stages": len(template["stages"]),
                "stages": template["stages"],
                "npc_ids": template.get("npc_ids", []),
                "goal_ids": template.get("goal_ids", []),
                "duration_days": template["duration_days"],
                "last_progress_date": date,
            }
            active.append(chain)
            spawned.append(chain)

        if spawned:
            self.store.write_json("story_chains", "active.json", data=active)
        return spawned

    def progress_chains(self, date: str) -> list[dict]:
        """Advance all active chains one stage if due."""
        active = self.active_chains()
        updated = []
        completed = []

        for chain in active:
            days_since = self._days_between(chain.get("last_progress_date", date), date)
            if days_since < 1:
                continue
            if chain["current_stage"] >= chain["total_stages"] - 1:
                completed.append(chain)
                continue
            chain["current_stage"] += 1
            chain["last_progress_date"] = date
            updated.append(chain)

        # Remove completed chains
        active = [c for c in active if c["id"] not in {cc["id"] for cc in completed}]

        if completed:
            history = self.store.read_json("story_chains", "history.json", default=[])
            for cc in completed:
                cc["completed_date"] = date
                history.append(cc)
            self.store.write_json("story_chains", "history.json", data=history[-180:])

        if updated or completed:
            self.store.write_json("story_chains", "active.json", data=active)

        return updated

    def context_block(self, date: str) -> str:
        active = self.active_chains()
        if not active:
            return ""
        lines = ["进行中的事件线："]
        for chain in active[:3]:
            stage = chain.get("current_stage", 0)
            stages = chain.get("stages", [])
            stage_text = stages[stage] if stage < len(stages) else "推进中"
            lines.append(f"- {chain['name']}：{stage_text}")
        return "\n".join(lines)

    @staticmethod
    def _days_between(d1: str, d2: str) -> int:
        try:
            a = datetime.strptime(d1, "%Y-%m-%d")
            b = datetime.strptime(d2, "%Y-%m-%d")
            return (b - a).days
        except (ValueError, TypeError):
            return 1


# Task 12: 动态弧线系统
DYNAMIC_ARC_TEMPLATES = {
    "growth": {
        "name": "成长弧线",
        "stages": ["练习瓶颈", "突破尝试", "小有进展", "技能提升"],
        "duration": 14,
    },
    "relationship": {
        "name": "关系弧线",
        "stages": ["平常接触", "深入交流", "共同经历", "关系质变"],
        "duration": 21,
    },
    "economic": {
        "name": "经济弧线",
        "stages": ["财务压力", "努力增收", "目标接近", "达成/调整"],
        "duration": 28,
    },
    "daily": {
        "name": "日常弧线",
        "stages": ["季节变化", "节日临近", "邻里事件", "季节收尾"],
        "duration": 30,
    },
}


def generate_dynamic_arc(date, state=None):
    active = state.get("story_chains", []) if state else []
    if len([c for c in active if isinstance(c, dict) and c.get("active")]) >= 2:
        return None
    import random

    arc_type = random.choice(list(DYNAMIC_ARC_TEMPLATES.keys()))
    t = DYNAMIC_ARC_TEMPLATES[arc_type]
    return {
        "id": stable_id("arc", date, arc_type),
        "type": arc_type,
        "name": t["name"],
        "stages": t["stages"],
        "duration": t["duration"],
        "start_date": date,
        "current_stage": 0,
        "active": True,
        "progress": [],
    }
