"""
User participation system (Task 11).

Suggestion system, gift receiving, event triggering, and relationship depth.
Integrates with Flololo's affect, assets, and NPC relationship systems.
"""

from __future__ import annotations

import random
from typing import Any

from .storage import stable_id


class UserInteraction:
    """Handles user-initiated interactions with Flololo."""

    def __init__(
        self,
        npc_manager=None,
        affect_manager=None,
        asset_manager=None,
        rag_store=None,
        opportunity_manager=None,
    ):
        self.npc_mgr = npc_manager
        self.affect = affect_manager
        self.assets = asset_manager
        self.rag = rag_store
        self.opportunities = opportunity_manager

    def process_suggestion(self, text: str, date: str) -> dict:
        """用户建议 → 弗洛洛根据性格决定是否采纳。"""
        suggestion_type = self._classify_suggestion(text)
        accepted = random.random() < 0.65  # 65% 采纳率

        result = {
            "type": suggestion_type,
            "accepted": accepted,
            "response": "嗯，你说的有道理。" if accepted else "我知道了，我再想想。",
            "affect_delta": {},
        }
        if accepted:
            if suggestion_type == "rest":
                result["affect_delta"] = {"tension": -0.05, "energy": 0.03}
            elif suggestion_type == "work":
                result["affect_delta"] = {"motivation": 0.05, "tension": 0.02}
            elif suggestion_type == "social":
                result["affect_delta"] = {"warmth": 0.04}

        return result

    def receive_gift(self, gift_desc: str, date: str) -> dict:
        """用户送礼 → 进入资产系统。"""
        gift_id = stable_id("gift", date, gift_desc)
        thoughtfulness = 0.5
        if len(gift_desc) > 10:
            thoughtfulness = min(
                1.0, thoughtfulness + 0.1 * min(5, len(gift_desc) // 5)
            )

        result = {
            "gift_id": gift_id,
            "thoughtfulness": thoughtfulness,
            "mood": "温暖" if thoughtfulness > 0.6 else "平静",
            "affect_delta": {
                "warmth": round(thoughtfulness * 0.1, 2),
                "surprise": 0.05,
            },
        }

        if self.rag and thoughtfulness > 0.6:
            try:
                self.rag.add_entry(
                    date=date,
                    kind="gift",
                    title="收到礼物",
                    text=gift_desc,
                    tags=["gift", "user"],
                    importance=round(0.4 + thoughtfulness * 0.3, 2),
                )
            except:
                pass

        return result

    def trigger_event(self, text: str, date: str) -> dict | None:
        """特定聊天内容→触发真实机会，供主动性驱动调用。"""
        triggers = [
            {
                "keywords": ["音乐会", "演出"],
                "title": "城东小音乐厅临时演出",
                "kind": "performance",
                "income": 1800,
                "fatigue": 0.18,
                "description": "有人临时缺一段小提琴，时间短，可以接也可以推。",
            },
            {
                "keywords": ["吃饭", "约饭", "出去"],
                "title": "南溪巷晚饭邀约",
                "kind": "social",
                "cost": 80,
                "fatigue": 0.05,
                "description": "熟人顺口问她要不要一起吃点东西，不是正式社交。",
            },
            {
                "keywords": ["买琴", "旧琴", "琴坊"],
                "title": "去旧琴坊看一眼",
                "kind": "instrument",
                "cost": 0,
                "fatigue": 0.08,
                "description": "不一定买，只是去听听那把琴的声音。",
            },
        ]
        for item in triggers:
            if not any(keyword in text for keyword in item["keywords"]):
                continue
            if not self.opportunities:
                return {
                    "ok": False,
                    "reason": "opportunity_manager_not_available",
                    "title": item["title"],
                }
            opp = self.opportunities.create(
                date=date,
                title=item["title"],
                kind=item["kind"],
                days_valid=2,
                cost=float(item.get("cost", 0) or 0),
                income=float(item.get("income", 0) or 0),
                fatigue=float(item.get("fatigue", 0) or 0),
                desire=0.7,
                pressure=0.15,
                source="user_interaction_trigger",
                description=item["description"],
                metadata={"trigger_text": text[:120]},
            )
            if self.rag:
                try:
                    self.rag.add_entry(
                        date=date,
                        kind="triggered_opportunity",
                        title=item["title"],
                        text=f"由触发词产生机会：{text[:120]}",
                        tags=["proactivity", "trigger", item["kind"]],
                        refs={"opportunity_id": opp.id},
                        importance=0.48,
                    )
                except Exception:
                    pass
            return {"ok": True, "event": item["title"], "opportunity": opp.to_dict()}
        return None

    @staticmethod
    def _classify_suggestion(text: str) -> str:
        if any(w in text for w in ["休息", "别太累", "休息一下", "早点睡", "放松"]):
            return "rest"
        if any(w in text for w in ["工作", "练琴", "练习", "接活", "演出"]):
            return "work"
        if any(w in text for w in ["出去", "找朋友", "泉", "林姨", "社交"]):
            return "social"
        return "general"
