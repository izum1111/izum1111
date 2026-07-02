"""Social media, phone life, and city dynamics.

Generates ambient daily texture: phone scrolling snippets, city news,
and social media fragments that feed into diary context.
"""

from __future__ import annotations

import random
from .storage import JsonStore, stable_id

PHONE_MOMENTS = [
    "刷到一只猫的视频，反复看了两遍",
    "朋友圈有人在晒演奏会的后台照片，她看了一眼就滑过去了",
    "刷到一篇讲如何管理自由职业收入的帖子，收藏了但没有打开第二遍",
    "看到泉三小时前发了一条定位在城东的动态，没有配文字",
    "收到一条演出推送，是她之前关注过的乐团",
    "在音乐论坛看到一个讨论巴赫恰空演奏版本的帖子，看了十分钟的回复",
    "刷到一条本地新闻，说澄桥商场要办夏季音乐节",
    "深夜刷到一个乐队的现场视频，音量开小了看完全程",
    "手机推送了一条天气预报，说明天有雨",
    "看到一个旧同学的动态，对方现在在做和自己完全无关的事",
    "刷到一条视频，一个人在厨房里边做饭边哼莫扎特",
    "在某平台上搜了一下旧琴谱的价格，第二天就开始推送相关广告",
]

CITY_RUMORS = [
    "听说澄桥商场下半年要重新装修，有些店铺可能要搬",
    "有人在群里说城东新开了一家独立书店，有卖黑胶",
    "剧院圈在传某位老指挥明年可能退休",
    "南溪巷口那条路下个月要修，公交会绕行一段时间",
    "夜市街有一家开了十年的烧烤摊要关门了，老板说做不动了",
    "有人在二手平台看到一把成色不错的旧琴，价格写的是面议",
]


class SocialLifeManager:
    """Generates ambient social media and city life texture."""

    def __init__(self, store: JsonStore):
        self.store = store

    def phone_scroll_moment(self, date: str) -> str:
        rng = random.Random(stable_id("phone", date))
        return rng.choice(PHONE_MOMENTS)

    def city_rumor(self, date: str) -> str:
        rng = random.Random(stable_id("city_rumor", date))
        return rng.choice(CITY_RUMORS)

    def daily_context_block(self, date: str) -> str:
        phone = self.phone_scroll_moment(date)
        rumor = self.city_rumor(date)
        return "\n".join(
            [
                "手机日常：",
                f"- {phone}",
                "城市消息：",
                f"- {rumor}",
            ]
        )

    # ═══════════════════════════════════════════
    # Task 22: 社交关系矩阵
    # ═══════════════════════════════════════════

    def relationship_matrix(self) -> dict:
        """18xNPC 社交关系矩阵."""
        mat = self.store.read_json("social", "relationship_matrix.json", default={})
        if not mat:
            mat = self._default_matrix()
            self.store.write_json("social", "relationship_matrix.json", data=mat)
        return mat

    def update_relation(self, npc_a: str, npc_b: str, delta: float) -> None:
        mat = self.relationship_matrix()
        key = "_".join(sorted([npc_a, npc_b]))
        cur = float(mat.get(key, 0.0))
        mat[key] = max(-1.0, min(1.0, cur + delta))
        self.store.write_json("social", "relationship_matrix.json", data=mat)

    def relation_impact(self, npc_id: str, all_npcs: list) -> dict:
        """NPC之间的关系传播效应."""
        mat = self.relationship_matrix()
        impact = {}
        for other in all_npcs:
            if other.id == npc_id:
                continue
            key = "_".join(sorted([npc_id, other.id]))
            val = float(mat.get(key, 0.0))
            if abs(val) > 0.3:
                impact[other.id] = round(val * 0.3, 3)
        return impact

    def _default_matrix(self) -> dict:
        pairs = [
            ("npc_quan", "npc_aunt_lin", 0.6),
            ("npc_quan", "npc_grandpa_zhao", 0.3),
            ("npc_aunt_lin", "npc_grandpa_zhao", 0.5),
        ]
        return {"_".join(sorted([a, b])): v for a, b, v in pairs}
