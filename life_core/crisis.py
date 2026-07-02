"""
Crisis system — low-probability high-impact events for narrative tension.

P0: Tasks 5, 10
Types: health, instrument, economy, relationship, npc_departure
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from .storage import JsonStore, stable_id


CRISIS_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "health": [
        {
            "title": "右眼急性炎症",
            "days": 3,
            "mood": "tension+0.3",
            "desc": "右眼发炎红肿，医生让休息三天。不能看谱不能练琴。",
        },
        {
            "title": "重感冒",
            "days": 4,
            "mood": "energy-0.4",
            "desc": "高烧两天，躺在床上听雨声。泉送了粥放在门口。",
        },
    ],
    "instrument": [
        {
            "title": "琴弦断裂",
            "days": 2,
            "mood": "tension+0.2",
            "desc": "A弦在调音时断了，需要去琴行配新弦。",
        },
        {
            "title": "琴桥松动",
            "days": 3,
            "mood": "tension+0.25",
            "desc": "琴桥位置偏移，音准出问题。得找段宏看看。",
        },
    ],
    "economy": [
        {
            "title": "意外维修支出",
            "days": 2,
            "mood": "money_worry+0.3",
            "desc": "老宅院的水管爆了，修理费比预想的高。",
        },
        {
            "title": "乐器保养支出",
            "days": 1,
            "mood": "money_worry+0.2",
            "desc": "小提琴需要做年度保养，是笔不算小但必须花的钱。",
        },
    ],
    "relationship": [
        {
            "title": "和泉有了分歧",
            "days": 3,
            "mood": "tension+0.2, warmth-0.1",
            "desc": "因为一件小事说了重话，两个人都沉默了一会儿。",
        },
    ],
}


class CrisisManager:
    """危机管理器。低概率高影响事件。"""

    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("crisis")

    def load_state(self) -> dict:
        return self.store.read_json("crisis", "state.json", default={})

    def save_state(self, data: dict) -> None:
        self.store.write_json("crisis", "state.json", data=data)

    def check_trigger(self, date: str, world_state) -> dict | None:
        """每月15%基础概率触发一次危机。"""
        state = self.load_state()
        if state.get("active"):
            return None
        last_crisis = state.get("last_crisis_date", "")
        if last_crisis:
            try:
                gap = (
                    datetime.strptime(date, "%Y-%m-%d")
                    - datetime.strptime(last_crisis, "%Y-%m-%d")
                ).days
                if gap < 30:
                    return None
            except:
                pass
        rng = random.Random(stable_id("crisis", date))
        if rng.random() > 0.15:
            return None
        crisis_type = rng.choice(list(CRISIS_TEMPLATES.keys()))
        template = rng.choice(CRISIS_TEMPLATES[crisis_type])
        crisis = {
            "id": stable_id("crisis", date, crisis_type),
            "type": crisis_type,
            "title": template["title"],
            "days": template["days"],
            "mood": template["mood"],
            "desc": template["desc"],
            "start_date": date,
            "phase": "onset",
            "day_in_crisis": 0,
            "active": True,
        }
        self.save_state(
            {
                "active": True,
                "current_crisis": crisis,
                "last_crisis_date": date,
            }
        )
        return crisis

    def tick(self, date: str) -> dict | None:
        state = self.load_state()
        crisis = state.get("current_crisis")
        if not crisis or not crisis.get("active"):
            return None
        crisis["day_in_crisis"] = crisis.get("day_in_crisis", 0) + 1
        days = crisis.get("days", 3)
        if crisis["day_in_crisis"] >= days:
            crisis["phase"] = "resolved"
            crisis["active"] = False
        elif crisis["day_in_crisis"] >= days - 1:
            crisis["phase"] = "resolving"
        else:
            crisis["phase"] = "active" if crisis["day_in_crisis"] > 1 else "onset"
        state["current_crisis"] = crisis
        self.save_state(state)
        return crisis

    def current(self) -> dict | None:
        state = self.load_state()
        return state.get("current_crisis")

    def affect_impact(self) -> dict[str, float]:
        crisis = self.current()
        if not crisis or not crisis.get("active"):
            return {}
        mood_str = crisis.get("mood", "")
        result = {}
        for part in mood_str.split(","):
            part = part.strip()
            if "+" in part:
                k, v = part.split("+")
                result[k.strip()] = round(float(v), 2)
            elif "-" in part:
                k, v = part.split("-")
                result[k.strip()] = -round(float(v), 2)
        return result
