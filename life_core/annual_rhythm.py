"""
Seasonal events, holidays, annual rhythm, and rituals.

Extends SeasonManager with traditional/modern holidays, personal anniversaries,
and seasonal ritual events. Pure data layer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


# 传统节日（农历近似）
HOLIDAYS: dict[str, dict[str, Any]] = {
    "春节": {"date": "2026-02-17", "mood": "温暖", "days": 3, "type": "traditional"},
    "元宵": {"date": "2026-03-04", "mood": "温暖", "days": 1, "type": "traditional"},
    "清明": {"date": "2026-04-04", "mood": "低沉", "days": 1, "type": "traditional"},
    "端午": {"date": "2026-05-30", "mood": "平静", "days": 1, "type": "traditional"},
    "中秋": {"date": "2026-09-29", "mood": "怀念", "days": 1, "type": "traditional"},
    "除夕": {"date": "2026-02-16", "mood": "期待", "days": 1, "type": "traditional"},
}

MODERN_HOLIDAYS: dict[str, dict[str, Any]] = {
    "元旦": {"date": "2026-01-01", "mood": "期待", "days": 1, "type": "modern"},
    "圣诞": {"date": "2026-12-25", "mood": "平静", "days": 1, "type": "modern"},
    "情人节": {"date": "2026-02-14", "mood": "期待", "days": 1, "type": "modern"},
}

# 季节仪式事件
RITUALS: dict[str, list[dict[str, str]]] = {
    "spring": [
        {
            "title": "春日踏青",
            "desc": "巷子里有人约着去后山走走。花开了一小半，已经有人在树下铺了布。",
        },
        {
            "title": "清明扫墓",
            "desc": "谢老头在田边烧了些纸，说今年雨水好，让他们放心。",
        },
    ],
    "summer": [
        {
            "title": "夏日祭",
            "desc": "巷口挂起了灯笼。孩子们举着纸鱼跑来跑去，小卖部门口摆了汽水摊。",
        },
        {"title": "荷塘夜话", "desc": "晚风过来的时候荷花的香味像隔了一层薄纱。"},
    ],
    "autumn": [
        {
            "title": "中秋赏月",
            "desc": "林姨在晒谷坪摆了一桌，月饼是莲蓉蛋黄的，月亮很圆。",
        },
        {
            "title": "秋日晒谱",
            "desc": "天气好的时候把旧谱子拿出来晾一晾，纸页上的铅笔笔记有些淡了。",
        },
    ],
    "winter": [
        {
            "title": "冬日围炉",
            "desc": "巷子里有人生了炭火盆，路过的人都会停下烤一会儿手。",
        },
        {"title": "年末大扫除", "desc": "把琴房的柜子打开，翻出了一些忘掉的旧东西。"},
    ],
}


def get_holiday(date_str: str) -> dict | None:
    """Return holiday info for a date, or None."""
    for name, info in {**HOLIDAYS, **MODERN_HOLIDAYS}.items():
        if info.get("date") == date_str:
            return {"name": name, **info}
    # 春节持续多天
    for name, info in HOLIDAYS.items():
        start = info.get("date", "")
        dur = info.get("days", 1)
        if start and date_str >= start:
            from datetime import datetime as dt, timedelta

            try:
                s = dt.strptime(start, "%Y-%m-%d")
                cur = dt.strptime(date_str, "%Y-%m-%d")
                if 0 <= (cur - s).days < dur:
                    return {"name": name, **info, "day": (cur - s).days + 1}
            except:
                pass
    return None


def get_ritual(date_str: str, season: str) -> dict | None:
    """Return a ritual event for this date (low probability)."""
    import random

    pool = RITUALS.get(season, [])
    if not pool:
        return None
    # 用日期作为种子，每周约 1-2 次
    rng = random.Random(hash(date_str + "ritual") & 0xFFFFFFFF)
    if rng.random() < 0.15:
        return rng.choice(pool)
    return None


def annual_summary(date_str: str) -> str | None:
    """Check if this is the last day of the year."""
    if date_str.endswith("12-31"):
        return "今天是今年的最后一天。适合写点什么总结一下。"
    return None


def personal_anniversary(date_str: str, birth_date: str = "12-17") -> str | None:
    """Check for personal anniversaries."""
    mmdd = date_str[5:]
    if mmdd == birth_date:
        return "今天是弗洛洛的生日。"
    return None


def get_upcoming_rituals(date_str: str, days_ahead: int = 7) -> list[str]:
    """Return list of rituals coming up within the next N days."""
    from datetime import datetime, timedelta

    dt = datetime.strptime(date_str, "%Y-%m-%d")
    upcoming = []
    for _ in range(days_ahead):
        s = season_for_date(dt.strftime("%Y-%m-%d"))
        r = get_ritual(dt.strftime("%Y-%m-%d"), s)
        if r:
            upcoming.append(r["name"])
        dt += timedelta(days=1)
    return upcoming


def get_recent_rituals(date_str: str, days_back: int = 3) -> list[str]:
    """Return list of rituals that happened in the recent past."""
    from datetime import datetime, timedelta

    dt = datetime.strptime(date_str, "%Y-%m-%d") - timedelta(days=days_back)
    recent = []
    for _ in range(days_back):
        s = season_for_date(dt.strftime("%Y-%m-%d"))
        r = get_ritual(dt.strftime("%Y-%m-%d"), s)
        if r:
            recent.append(r["name"])
        dt += timedelta(days=1)
    return recent
