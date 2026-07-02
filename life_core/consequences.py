"""
Afterglow, regret, pressure, satisfaction, and other cross-day effects.
"""

from __future__ import annotations

from .clock import LifeClock
from .models import Consequence
from .storage import JsonStore, stable_id


class ConsequenceManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("consequences")

    def ensure_defaults(self) -> None:
        self.store.ensure_json("consequences", "active.json", default=[])
        self.store.ensure_json("consequences", "history.json", default=[])

    def active(self, date: str | None = None) -> list[Consequence]:
        self.ensure_defaults()
        date = date or LifeClock().today()
        self.expire(date)
        return [
            Consequence.from_dict(row)
            for row in self.store.read_json("consequences", "active.json", default=[])
            if isinstance(row, dict)
        ]

    def add(
        self,
        date: str,
        kind: str,
        intensity: float,
        text: str,
        days: int = 2,
        tags: list[str] | None = None,
    ) -> Consequence:
        item = Consequence(
            id=stable_id("consequence", date, kind, text),
            date=date,
            kind=kind,
            intensity=max(0.0, min(1.0, intensity)),
            text=text,
            expires_at=LifeClock.add_days(date, days),
            tags=tags or [],
        )
        self.store.append_unique_list_item(
            "consequences", "active.json", item=item.to_dict()
        )
        return item

    def expire(self, date: str) -> list[Consequence]:
        active_rows = self.store.read_json("consequences", "active.json", default=[])
        keep = []
        expired = []
        for row in active_rows:
            if not isinstance(row, dict):
                continue
            if row.get("expires_at") and row["expires_at"] < date:
                expired.append(row)
            else:
                keep.append(row)
        if expired:
            self.store.write_json("consequences", "active.json", data=keep)
            history = self.store.read_json("consequences", "history.json", default=[])
            history.extend(expired)
            self.store.write_json("consequences", "history.json", data=history)
        return [Consequence.from_dict(row) for row in expired]

    def dominant(self, date: str | None = None) -> Consequence | None:
        items = self.active(date)
        if not items:
            return None
        items.sort(key=lambda x: x.intensity, reverse=True)
        return items[0]

    def context_for_prompt(self, date: str | None = None) -> str:
        items = self.active(date)
        if not items:
            return "没有明显余韵。"
        lines = ["近期余韵："]
        for item in sorted(items, key=lambda x: x.intensity, reverse=True)[:4]:
            lines.append(f"- {item.kind} {item.intensity:.2f}: {item.text}")
        return "\n".join(lines)
