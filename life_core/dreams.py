"""
Dream and night system.

Generates dream fragments based on the previous day's affect state.
Dreams only happen some nights, and reflect subconscious concerns.
"""

from __future__ import annotations

import random
from .storage import stable_id

DREAMS = {
    "money": [
        "梦到自己在数钱，数来数去都少一张。醒过来的时候忘了是多少。",
        "梦到琴行的红木小提琴标价一直在变，每次抬头看都不一样。",
        "梦到在剧院门口站着，手里有票但找不到入口。",
    ],
    "goal": [
        "梦到那把琴自己会出声，音色是她听过最好的一次。醒来后记不住旋律了。",
        "梦到段宏把琴递给她，说拿去吧。她伸手的时候醒了。",
    ],
    "music": [
        "梦到在台上拉一首没练过的曲子，手指自己会动。台下是空的。",
        "梦到一段旋律，非常清楚，梦里想着一定要记住。醒来只记得最后一个音。",
    ],
    "people": [
        "梦到泉站在很远的地方，喊了一声她没有听见。",
        "梦到小时候练琴的房间，窗户开着，风把谱子吹了一地。",
        "梦到巷子里在摆长桌饭，所有人都在，但没有人叫她。",
    ],
    "general": [
        "梦到在下雨。一直在走，没有目的地。",
        "梦到自己从很高的地方往下看，没有害怕。",
        "梦到窗台的彼岸花开了，颜色比现实中深。",
        "梦到在调音，怎么都调不准。醒过来之后第一个念头是去碰琴。",
        "梦到一条很长的路，路边都是旧书摊。她一本一本翻过去，没找到想找的。",
    ],
}


class DreamGenerator:
    """Generates dream fragments based on daily state context."""

    DREAM_RAG_PROBABILITY = 0.15

    def __init__(self, rag_store=None):
        self.rag_store = rag_store

    def should_have_dream(self, date: str, affect_context: dict | None = None) -> bool:
        rng = random.Random(stable_id("dream_yn", date))
        base_chance = 0.3
        if affect_context:
            scores = affect_context.get("scores", {})
            if isinstance(scores, dict):
                tension = scores.get("tension", 0)
                longing = scores.get("longing", 0)
                if tension > 0.5 or longing > 0.5:
                    base_chance += 0.2
        return rng.random() < base_chance

    def generate(
        self,
        date: str,
        base_mood: str = "平静",
        focus_goals: list | None = None,
        affect_context: dict | None = None,
    ) -> str:
        if not self.should_have_dream(date, affect_context):
            return ""
        rng = random.Random(stable_id("dream_text", date))

        pool_key = "general"
        if base_mood in ("紧绷", "不安", "焦躁"):
            pool_key = "money"
        elif base_mood in ("怀念", "期待"):
            pool_key = "people"
        elif base_mood == "满足":
            pool_key = "music"
        elif focus_goals and not rng.random() < 0.4:
            pool_key = "goal"

        pool = DREAMS.get(pool_key, DREAMS["general"])
        dream_text = rng.choice(pool)
        # Task 21: 15% 概率写入 RAG
        if dream_text and self.rag_store and rng.random() < self.DREAM_RAG_PROBABILITY:
            try:
                self.rag_store.add_entry(
                    date=date,
                    kind="dream_residue",
                    title="梦境碎片",
                    text=dream_text,
                    tags=["dream", "subconscious"],
                    importance=0.4,
                )
            except Exception:
                pass
        return dream_text

    def context_block(
        self,
        date: str,
        base_mood: str = "平静",
        focus_goals: list | None = None,
        affect_context: dict | None = None,
    ) -> str:
        dream = self.generate(date, base_mood, focus_goals, affect_context)
        if dream:
            return f"梦：{dream}"
        return ""
