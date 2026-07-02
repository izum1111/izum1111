"""
Seasonal context provider.

Provides season-aware strings and metadata for diary generation,
timeline building, and weather system.  Pure data, no persistent state.
"""

from __future__ import annotations

from datetime import datetime


class SeasonManager:
    """Read-only seasonal context derived from a date."""

    SEASON_NAMES = ("spring", "summer", "autumn", "winter")

    SEASON_CN: dict[str, str] = {
        "spring": "春天",
        "summer": "夏天",
        "autumn": "秋天",
        "winter": "冬天",
    }

    SENSORY: dict[str, str] = {
        "spring": (
            "空气中的湿度开始回来，傍晚比白天短，花开得很快谢得也快。"
            "回南天琴弦容易滑，练琴时指尖比冬天灵活一点。"
        ),
        "summer": (
            "天黑得晚，傍晚延长得像偷来的时间。空调声此起彼伏，"
            "荷塘的蛙鸣从傍晚一直到深夜。琴房不开空调没法待，开了又有低频震动。"
        ),
        "autumn": (
            "天黑得一天比一天早，空气变干，琴的声音更脆。"
            "彼岸花在秋分前后开几天就走，像认真的告别。"
        ),
        "winter": (
            "天亮得晚，早上不想从被子出来。手指冷，刚练琴时音不准。"
            "南溪巷比城里冷几度，城里小寝室有空调但要省着用。"
        ),
    }

    ACTIVITIES: dict[str, list[str]] = {
        "spring": [
            "在院子里坐了一会，风吹过来还是凉的",
            "路过巷口看到新冒出来的野花",
            "翻出一件薄外套发现口袋里还有去年的收据",
            "傍晚的云走得很快",
        ],
        "summer": [
            "风扇摇头的声音是今天的背景白噪音",
            "荷塘边站了一会，蚊子咬了好几个包",
            "傍晚的晒谷坪有人在打水",
            "天黑之后巷子里凉快了一点",
        ],
        "autumn": [
            "空气干干的，琴声比夏天脆一点",
            "路过旧书摊时闻到纸页干燥的气味",
            "天色暗得比预想中快",
            "风吹过来有一点点凉，但没有到要加衣服的程度",
        ],
        "winter": [
            "早上在被子里多赖了一会才起来烧水",
            "手指冷，刚开始练的时候音不太准",
            "天黑得很早，路灯亮起来的时候才刚过五点",
            "巷子里炖汤的味道比平时浓",
        ],
    }

    FOODS: dict[str, list[str]] = {
        "spring": ["青团", "春笋炒肉", "荠菜馄饨"],
        "summer": ["绿豆汤", "凉面", "西瓜", "盐水毛豆"],
        "autumn": ["烤红薯", "糖炒栗子", "莲藕排骨汤"],
        "winter": ["羊肉汤", "热姜茶", "砂锅煲", "炖得久一点的白菜"],
    }

    MOOD_BIAS: dict[str, str] = {
        "spring": "微倦",
        "summer": "浮躁",
        "autumn": "平静",
        "winter": "低沉",
    }

    @staticmethod
    def season_for_date(date_str: str) -> str:
        """Return 'spring'|'summer'|'autumn'|'winter' for a YYYY-MM-DD date."""
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return "summer"
        m = dt.month
        if 3 <= m <= 5:
            return "spring"
        if 6 <= m <= 8:
            return "summer"
        if 9 <= m <= 11:
            return "autumn"
        return "winter"

    def cn(self, date_str: str) -> str:
        return self.SEASON_CN.get(self.season_for_date(date_str), "")

    def sensory(self, date_str: str) -> str:
        return self.SENSORY.get(self.season_for_date(date_str), "")

    def activity(self, date_str: str) -> str:
        pool = self.ACTIVITIES.get(self.season_for_date(date_str), [])
        return pool[hash(date_str) % len(pool)] if pool else ""

    def food_hint(self, date_str: str) -> str:
        pool = self.FOODS.get(self.season_for_date(date_str), [])
        return pool[hash(date_str) % len(pool)] if pool else ""

    def mood_bias(self, date_str: str) -> str:
        return self.MOOD_BIAS.get(self.season_for_date(date_str), "平静")

    def context_block(self, date_str: str) -> str:
        season = self.season_for_date(date_str)
        lines = [
            f"季节：{self.SEASON_CN.get(season, '')}",
            self.SENSORY.get(season, ""),
        ]
        return "\n".join(lines)
