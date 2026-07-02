"""
Market and price index management.

The market system tracks category-level price movement and a base price table.
"""

from __future__ import annotations

from .config import BASE_PRICE_TABLE, MARKET_INDICES
from .storage import JsonStore, stable_id


class MarketManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("market")

    def ensure_defaults(self) -> None:
        data = self.store.ensure_json(
            "market",
            "prices.json",
            default={
                "base_prices": dict(BASE_PRICE_TABLE),
                "indices": dict(MARKET_INDICES),
                "notes": [],
            },
        )
        if isinstance(data, dict):
            data.setdefault("base_prices", dict(BASE_PRICE_TABLE))
            data.setdefault("indices", dict(MARKET_INDICES))
            data.setdefault("notes", [])
            self.store.write_json("market", "prices.json", data=data)
        self.store.ensure_json("market", "history.json", default=[])

    def load(self) -> dict:
        self.ensure_defaults()
        return self.store.read_json("market", "prices.json", default={})

    def save(self, data: dict) -> None:
        self.store.write_json("market", "prices.json", data=data)

    def price(self, key: str, category: str | None = None) -> float:
        data = self.load()
        base = data.get("base_prices", {}).get(key, BASE_PRICE_TABLE.get(key, 0))
        if category is None:
            category = self._category_for_key(key)
        index = data.get("indices", {}).get(category, 1.0)
        return round(float(base) * float(index), 2)

    def _category_for_key(self, key: str) -> str:
        if "meal" in key or key in ("tea_or_coffee",):
            return "food"
        if "taxi" in key or "subway" in key or "train" in key:
            return "transport"
        if "repair" in key or "string" in key:
            return "instrument_repair"
        if "concert" in key:
            return "concert_ticket"
        if "hotel" in key:
            return "lodging"
        return "art_material"

    def adjust_index(self, date: str, category: str, delta: float, reason: str) -> dict:
        data = self.load()
        indices = data.setdefault("indices", {})
        old = float(indices.get(category, 1.0))
        new = round(max(0.5, min(2.5, old + delta)), 3)
        indices[category] = new
        self.save(data)
        record = {
            "id": stable_id(date, category, reason, old, new),
            "date": date,
            "category": category,
            "old": old,
            "new": new,
            "delta": round(delta, 3),
            "reason": reason,
        }
        self.store.append_unique_list_item("market", "history.json", item=record)
        return record

    def context_for_prompt(self) -> str:
        data = self.load()
        indices = data.get("indices", {})
        labels = {
            "food": "饮食",
            "transport": "交通",
            "instrument_repair": "乐器维护",
            "concert_ticket": "演出票",
            "lodging": "住宿",
            "art_material": "艺术材料",
        }
        parts = []
        for key, value in sorted(indices.items()):
            label = labels.get(key, key)
            if value >= 1.12:
                parts.append(f"{label}偏贵({value:.2f})")
            elif value <= 0.9:
                parts.append(f"{label}偏便宜({value:.2f})")
        return "；".join(parts) if parts else "物价基本平稳"
