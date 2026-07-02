"""
Date and time helpers for world ticks and current activity inference.
"""

from __future__ import annotations

from datetime import datetime, timedelta


class LifeClock:
    def __init__(self, now_fn=None):
        self._now_fn = now_fn or datetime.now

    def now(self) -> datetime:
        return self._now_fn()

    def today(self) -> str:
        return self.now().strftime("%Y-%m-%d")

    def yesterday(self) -> str:
        return (self.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    @staticmethod
    def parse_date(date_str: str) -> datetime:
        return datetime.strptime(date_str, "%Y-%m-%d")

    @staticmethod
    def add_days(date_str: str, days: int) -> str:
        return (LifeClock.parse_date(date_str) + timedelta(days=days)).strftime(
            "%Y-%m-%d"
        )

    @staticmethod
    def date_range(start_date: str, end_date: str) -> list[str]:
        start = LifeClock.parse_date(start_date)
        end = LifeClock.parse_date(end_date)
        if end < start:
            return []
        out = []
        cur = start
        while cur <= end:
            out.append(cur.strftime("%Y-%m-%d"))
            cur += timedelta(days=1)
        return out

    def missing_tick_dates(self, last_tick: str, until: str | None = None) -> list[str]:
        until = until or self.today()
        if not last_tick:
            return [until]
        start = self.add_days(last_tick, 1)
        return self.date_range(start, until)

    @staticmethod
    def time_to_minutes(value: str) -> int:
        hour, minute = value.split(":", 1)
        return int(hour) * 60 + int(minute)

    @staticmethod
    def minutes_to_time(value: int) -> str:
        value = max(0, min(value, 23 * 60 + 59))
        return f"{value // 60:02d}:{value % 60:02d}"

    def current_time_str(self) -> str:
        return self.now().strftime("%H:%M")

    def current_minutes(self) -> int:
        return self.time_to_minutes(self.current_time_str())

    def period_of_day(self, time_str: str | None = None) -> str:
        minutes = self.time_to_minutes(time_str or self.current_time_str())
        if minutes < 6 * 60:
            return "深夜"
        if minutes < 9 * 60:
            return "清晨"
        if minutes < 12 * 60:
            return "上午"
        if minutes < 14 * 60:
            return "中午"
        if minutes < 18 * 60:
            return "下午"
        if minutes < 22 * 60:
            return "晚上"
        return "夜里"
