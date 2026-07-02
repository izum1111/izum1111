"""
Calendar-aware weekday and holiday system.

Provides weekday/weekend distinction, holiday calendar,
and special-date awareness for the simulation.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta


# Perpetual holiday table: month-day -> (name_cn, kind, mood_hint, weight)
HOLIDAYS: dict[tuple[int, int], tuple[str, str, str, float]] = {
    (1, 1): ("元旦", "holiday", "放松", 0.7),
    (2, 14): ("情人节", "social", "微暖", 0.3),
    (4, 5): ("清明", "traditional", "怀念", 0.5),
    (5, 1): ("劳动节", "holiday", "放松", 0.6),
    (6, 1): ("儿童节", "social", "微暖", 0.2),
    (6, 22): ("夏至", "seasonal", "平静", 0.15),
    (8, 15): ("中秋", "traditional", "温暖", 0.7),
    (10, 1): ("国庆", "holiday", "放松", 0.65),
    (12, 21): ("冬至", "traditional", "温暖", 0.45),
    (12, 24): ("平安夜", "social", "微暖", 0.4),
    (12, 25): ("圣诞节", "social", "微暖", 0.35),
    (12, 31): ("跨年夜", "social", "期待", 0.5),
}

# Lunar-ish approximations for 2026
APPROX_LUNAR: dict[str, tuple[int, int]] = {
    "spring_festival": (2, 17),  # 除夕
    "lantern_festival": (3, 3),  # 元宵
    "dragon_boat": (6, 19),  # 端午
    "qixi": (8, 19),  # 七夕
    "mid_autumn": (9, 27),  # 中秋（农历八月十五）
    "chongyang": (10, 28),  # 重阳
}


class CalendarEventProvider:
    """Provides holiday, weekday, and special-date awareness."""

    NPC_BIRTHDAYS: dict[str, tuple[int, int]] = {
        "npc_quan": (3, 12),
        "npc_student_nanxi": (8, 5),
        "npc_aunt_lin": (11, 20),
        "npc_luthier_shen": (10, 8),
    }

    PHRASE_POOL: dict[str, list[str]] = {
        "holiday": [
            "今天是{name}，路上人少了，巷子比平时安静",
            "{name}，街上有些店关门了，但巷口的小卖部还开着",
            "放假的日子，时间走得不太一样",
        ],
        "traditional": [
            "今天是{name}。空气里有某种仪式感，淡淡的，不一定参与但会被它包围",
            "{name}。巷口有人烧了纸钱，气味飘过来又散了",
            "日子被{name}标记了一下，然后继续走",
        ],
        "social": [
            "今天是{name}。街上的情侣比平时多，她看了一眼就把目光移开了",
            "{name}的氛围在空气里，不过远没有到需要改变日程的程度",
            "朋友圈有人在晒{name}。她刷到的时候顿了一下",
        ],
        "seasonal": [
            "今天是{name}。一年走到这里，白天开始变短/变长了",
            "{name}。没有什么特别的安排，只是知道这个节点",
        ],
        "birthday": [
            "今天是{name}的生日。她在想要不要说一句，又觉得太正式",
            "{name}生日，她记着。没有特意准备什么",
        ],
    }

    @staticmethod
    def weekday_cn(date_str: str) -> str:
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return ""
        return ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][dt.weekday()]

    @staticmethod
    def is_weekend(date_str: str) -> bool:
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            return dt.weekday() >= 5
        except ValueError:
            return False

    def holiday_for_date(self, date_str: str) -> dict | None:
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return None
        key = (dt.month, dt.day)
        if key in HOLIDAYS:
            name, kind, mood, weight = HOLIDAYS[key]
            return {"name": name, "kind": kind, "mood_hint": mood, "weight": weight}
        # Check NPC birthdays
        for npc_id, bday in self.NPC_BIRTHDAYS.items():
            if bday == key:
                return {
                    "name": f"{npc_id}的生日",
                    "kind": "birthday",
                    "mood_hint": "微暖",
                    "weight": 0.4,
                    "npc_id": npc_id,
                }
        return None

    def holiday_phrase(self, date_str: str, name: str, kind: str) -> str:
        pool = self.PHRASE_POOL.get(kind, self.PHRASE_POOL["holiday"])
        text = random.Random(date_str).choice(pool)
        return text.replace("{name}", name)

    def context_block(self, date_str: str) -> str:
        lines = [f"星期：{self.weekday_cn(date_str)}"]
        if self.is_weekend(date_str):
            lines.append("休息日，街上和巷子里的节奏比平时慢一点。")
        holiday = self.holiday_for_date(date_str)
        if holiday:
            phrase = self.holiday_phrase(date_str, holiday["name"], holiday["kind"])
            lines.append(f"特殊日期：{phrase}")
        return "\n".join(lines)
