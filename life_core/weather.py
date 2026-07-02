"""
Daily weather generator.

Produces weather state for a given date, with seasonal probability weighting.
Weather affects timeline activities, mood, and diary context.
"""

from __future__ import annotations

import random
from typing import Any

from .clock import LifeClock
from .seasons import SeasonManager


class WeatherManager:
    """Generates and stores daily weather."""

    WEATHER_TYPES: tuple[str, ...] = (
        "晴",
        "多云",
        "阴",
        "小雨",
        "中雨",
        "大雨",
        "暴雨",
        "雾",
        "大风",
        "闷热",
        "雷暴",
        "冰雹",
        "大雪",
    )

    # Seasonal probability weights: season -> list of (weather, weight)
    SEASONAL_WEIGHTS: dict[str, list[tuple[str, float]]] = {
        "spring": [
            ("晴", 0.17),
            ("多云", 0.21),
            ("阴", 0.14),
            ("小雨", 0.19),
            ("中雨", 0.10),
            ("大雨", 0.04),
            ("暴雨", 0.02),
            ("雾", 0.05),
            ("大风", 0.02),
            ("闷热", 0.02),
            ("雷暴", 0.02),
            ("冰雹", 0.01),
            ("大雪", 0.01),
        ],
        "summer": [
            ("晴", 0.24),
            ("多云", 0.19),
            ("阴", 0.07),
            ("小雨", 0.09),
            ("中雨", 0.07),
            ("大雨", 0.06),
            ("暴雨", 0.05),
            ("雾", 0.02),
            ("大风", 0.04),
            ("闷热", 0.11),
            ("雷暴", 0.04),
            ("冰雹", 0.01),
            ("大雪", 0.01),
        ],
        "autumn": [
            ("晴", 0.21),
            ("多云", 0.24),
            ("阴", 0.14),
            ("小雨", 0.13),
            ("中雨", 0.07),
            ("大雨", 0.03),
            ("暴雨", 0.01),
            ("雾", 0.06),
            ("大风", 0.04),
            ("闷热", 0.02),
            ("雷暴", 0.02),
            ("冰雹", 0.01),
            ("大雪", 0.02),
        ],
        "winter": [
            ("晴", 0.12),
            ("多云", 0.16),
            ("阴", 0.16),
            ("小雨", 0.10),
            ("中雨", 0.06),
            ("大雨", 0.02),
            ("暴雨", 0.01),
            ("雾", 0.07),
            ("大风", 0.07),
            ("闷热", 0.03),
            ("雷暴", 0.01),
            ("冰雹", 0.01),
            ("大雪", 0.18),
        ],
    }

    WEATHER_MOOD: dict[str, str] = {
        "晴": "清爽",
        "多云": "平静",
        "阴": "低沉",
        "小雨": "慵懒",
        "中雨": "沉闷",
        "大雨": "紧绷",
        "暴雨": "不安",
        "雾": "迷茫",
        "大风": "焦躁",
        "闷热": "烦躁",
        "雷暴": "恐惧",
        "冰雹": "紧张",
        "大雪": "沉寂",
    }

    WEATHER_ACTIVITY_HINTS: dict[str, list[str]] = {
        "晴": [
            "阳光照进院子，晒在脸上的温度刚好",
            "巷子里光影分明，晾在外面的衣服干得很快",
        ],
        "多云": [
            "云一层一层叠着，偶尔漏下来的光像在换滤镜",
            "不太晒也不太暗，适合出门",
        ],
        "阴": [
            "天灰灰的，没有明确的影子",
            "光线很平，像一整天都没有打开的主灯",
        ],
        "小雨": [
            "雨不大，打在叶子上沙沙的",
            "巷子里有人撑伞有人没有，雨丝飘在脸上的时候凉凉的",
        ],
        "中雨": [
            "雨声盖住了大部分巷子的声音",
            "屋檐的滴水声变成了一整个下午的背景",
        ],
        "大雨": [
            "雨砸在瓦上像鼓点，屋里有点暗",
            "出门是不太可能了，泡了茶坐下来听雨",
        ],
        "暴雨": [
            "天暗得像傍晚，雨幕把院子对面都遮住了",
            "闪电过后有一瞬间特别安静，然后雨更大",
        ],
        "雾": [
            "雾把巷子收窄了，声音也变闷了",
            "十米以外的门都看不清，世界变小了",
        ],
        "大风": [
            "风把晾的衣服吹得乱飞，窗户被震得响",
            "走在巷子里得侧着身",
        ],
        "闷热": [
            "空气黏黏的，风扇吹出来的风也是热的",
            "坐着不动也出汗，琴颈握一会就有点滑",
        ],
        "雷暴": [
            "闪电劈下来的时候整条巷子都白了半秒，然后雷声才到",
            "雨砸在瓦上像有人在天上倒水，雷声一阵接一阵",
            "狗在叫，孩子在哭，猫不知道躲到哪里去了",
        ],
        "冰雹": [
            "冰雹砸在瓦片上像擂鼓，院子里刚开的花被打得七零八落",
            "乒乒乓乓响了十几分钟，地上铺了一层白",
        ],
        "大雪": [
            "雪从早上开始下，到下午已经积了半尺厚",
            "巷子里没有人走动，安静得只能听见雪落的声音",
            "南溪巷的瓦顶全白了，烟囱里的烟在雪天里格外清楚",
        ],
    }

    def __init__(self) -> None:
        self.seasons = SeasonManager()
        self.clock = LifeClock()
        self._cache: dict[str, str] = {}

    def roll_weather(self, date_str: str) -> str:
        if date_str in self._cache:
            return self._cache[date_str]
        season = self.seasons.season_for_date(date_str)
        weights = self.SEASONAL_WEIGHTS.get(season, self.SEASONAL_WEIGHTS["summer"])
        rng = random.Random(hash(date_str) ^ 42)
        total = sum(w for _, w in weights)
        roll = rng.random() * total
        cumulative = 0.0
        chosen = "多云"
        for weather, weight in weights:
            cumulative += weight
            if roll <= cumulative:
                chosen = weather
                break
        self._cache[date_str] = chosen
        return chosen

    def mood_hint(self, weather: str) -> str:
        return self.WEATHER_MOOD.get(weather, "平静")

    def activity_hint(self, date_str: str) -> str:
        weather = self.roll_weather(date_str)
        pool = self.WEATHER_ACTIVITY_HINTS.get(weather, ["天气没有特别影响今天"])
        return pool[hash(date_str + "hint") % len(pool)]

    def context_block(self, date_str: str) -> str:
        weather = self.roll_weather(date_str)
        hint = self.activity_hint(date_str)
        lines = [
            f"天气：{weather}",
            hint,
        ]
        if self.affects_outdoor(weather):
            lines.append("（不太适合在户外待太久）")
        if self.is_extreme(weather):
            lines.append("（极端天气，影响会持续数日）")
        return "\n".join(lines)

    # ── 极端天气系统 ──

    EXTREME_WEATHERS = ("雷暴", "冰雹", "大雪")

    def is_extreme(self, weather: str) -> bool:
        """判断是否为极端天气。"""
        return weather in self.EXTREME_WEATHERS

    def aftermath_days(self, weather: str) -> int:
        """
        极端天气的后续影响天数。
        - 雷暴: 0天（来得快去得快，但当晚吓人）
        - 冰雹: 1天（打坏的东西需要收拾）
        - 大雪: 2-3天（积雪持续，出行困难）
        """
        if weather == "雷暴":
            return 0
        if weather == "冰雹":
            return 1
        if weather == "大雪":
            return 2
        return 0

    def aftermath_description(self, weather: str, day: int = 1) -> str:
        """第N天的后续影响描述。"""
        if weather == "雷暴":
            if day == 0:
                return (
                    "昨晚那场雷暴把巷子的狗吓得叫了一夜。天亮的时候地上全是断枝和积水。"
                )
        if weather == "冰雹":
            if day == 1:
                return "昨天那场冰雹打坏了不少东西，花田和菜园都遭了殃，到处有人在修补屋顶和棚子。"
        if weather == "大雪":
            if day == 1:
                return "雪还在积着，出门得踩着没过脚踝的雪走。巷子里安静极了，烟囱的烟在雪天里格外清楚。"
            if day == 2:
                return (
                    "雪开始化了，屋檐滴水滴了一天，路上又湿又滑。空气倒是干净得发冷。"
                )
        return ""

    # ── 户外影响判断（含极端天气） ──

    def affects_outdoor(self, weather: str) -> bool:
        return weather in ("大雨", "暴雨", "大风", "雾", "闷热", "雷暴", "冰雹", "大雪")

    def should_cancel_outdoor(self, weather: str) -> bool:
        return weather in ("暴雨", "雷暴", "冰雹", "大雪")
