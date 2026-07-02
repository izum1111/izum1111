"""
Important objects that can be damaged, repaired, upgraded, or remembered.
"""

from __future__ import annotations

from .models import Asset
from .storage import JsonStore, stable_id


DEFAULT_ASSETS = [
    Asset(
        id="asset_main_violin",
        name="常用小提琴",
        kind="instrument",
        condition=0.78,
        emotional_value=0.94,
        repair_cost_estimate=6_000,
        status="normal",
        story_ref="asset_main_violin_memory",
    ).to_dict(),
    Asset(
        id="asset_baton",
        name="旧指挥棒",
        kind="tool",
        condition=0.86,
        emotional_value=0.82,
        repair_cost_estimate=300,
        status="normal",
    ).to_dict(),
    Asset(
        id="asset_performance_clothes",
        name="黑色演出服",
        kind="clothing",
        condition=0.72,
        emotional_value=0.46,
        repair_cost_estimate=900,
        status="worn",
    ).to_dict(),
]


_MOJIBAKE_MARKERS = ("甯哥", "鏃ф", "榛戣", "灏忔", "婕斿")


def _looks_corrupt(row: dict) -> bool:
    text = " ".join(str(row.get(key, "")) for key in ("name", "kind", "status"))
    return any(marker in text for marker in _MOJIBAKE_MARKERS)


class AssetManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("assets")

    def ensure_defaults(self) -> None:
        existing = self.store.ensure_json(
            "assets", "assets.json", default=DEFAULT_ASSETS
        )
        if not isinstance(existing, list):
            existing = []
        defaults_by_id = {item["id"]: item for item in DEFAULT_ASSETS}
        rows: list[dict] = []
        seen: set[str] = set()
        for row in existing:
            if not isinstance(row, dict):
                continue
            row_id = str(row.get("id") or "")
            if row_id in defaults_by_id:
                if _looks_corrupt(row):
                    rows.append(dict(defaults_by_id[row_id]))
                else:
                    merged = dict(defaults_by_id[row_id])
                    for key in (
                        "condition",
                        "emotional_value",
                        "repair_cost_estimate",
                        "status",
                        "metadata",
                    ):
                        if key in row:
                            merged[key] = row[key]
                    rows.append(merged)
                seen.add(row_id)
            elif row_id and not _looks_corrupt(row):
                rows.append(row)
                seen.add(row_id)
        for item in DEFAULT_ASSETS:
            if item["id"] not in seen:
                rows.append(dict(item))
        if rows != existing:
            self.store.write_json("assets", "assets.json", data=rows)
        self.store.ensure_json("assets", "maintenance_log.json", default=[])

    def assets(self) -> list[Asset]:
        self.ensure_defaults()
        return [
            Asset.from_dict(row)
            for row in self.store.read_json("assets", "assets.json", default=[])
            if isinstance(row, dict)
        ]

    def get(self, asset_id: str) -> Asset | None:
        for asset in self.assets():
            if asset.id == asset_id:
                return asset
        return None

    def upsert(self, asset: Asset) -> None:
        self.store.upsert_list_item("assets", "assets.json", item=asset.to_dict())

    def acquire(
        self,
        date: str,
        name: str,
        kind: str,
        cost: float,
        story_ref: str = "",
        emotional_value: float = 0.7,
        source_goal_id: str = "",
    ) -> Asset:
        asset = Asset(
            id=stable_id("asset", name, kind, source_goal_id or date),
            name=name,
            kind=kind,
            condition=1.0,
            emotional_value=max(0.0, min(1.0, emotional_value)),
            repair_cost_estimate=max(300.0, float(cost) * 0.04),
            status="normal",
            story_ref=story_ref,
            metadata={
                "acquired_at": date,
                "cost": round(float(cost), 2),
                "source_goal_id": source_goal_id,
            },
        )
        self.upsert(asset)
        self._log(date, asset, "acquire", f"购入：{name}", 0.0, cost)
        return asset

    def damage(
        self, date: str, asset_id: str, amount: float, reason: str
    ) -> Asset | None:
        asset = self.get(asset_id)
        if not asset:
            return None
        asset.condition = round(max(0.0, asset.condition - amount), 3)
        if asset.condition < 0.35:
            asset.status = "damaged"
        elif asset.condition < 0.7:
            asset.status = "worn"
        self.upsert(asset)
        self._log(date, asset, "damage", reason, -abs(amount))
        return asset

    def repair(
        self, date: str, asset_id: str, amount: float, cost: float, reason: str
    ) -> Asset | None:
        asset = self.get(asset_id)
        if not asset:
            return None
        asset.condition = round(min(1.0, asset.condition + amount), 3)
        asset.status = "normal" if asset.condition >= 0.7 else "worn"
        self.upsert(asset)
        self._log(date, asset, "repair", reason, amount, cost)
        return asset

    def apply_update(self, date: str, update: dict) -> Asset | None:
        action = update.get("action", "note")
        asset_id = update.get("asset_id", "")
        reason = update.get("reason", "")
        delta = float(update.get("condition_delta", 0) or 0)
        cost = float(update.get("cost", 0) or 0)
        if action == "damage":
            return self.damage(date, asset_id, abs(delta) or 0.08, reason)
        if action == "repair":
            return self.repair(date, asset_id, abs(delta) or 0.12, cost, reason)
        asset = self.get(asset_id)
        if not asset:
            return None
        self._log(date, asset, "note", reason, 0.0, cost)
        return asset

    def maintenance_needs(self, limit: int = 3) -> list[dict]:
        needs = []
        for asset in self.vulnerable_assets(limit=limit):
            if asset.condition >= 0.72:
                continue
            urgency = (1.0 - asset.condition) * 0.65 + asset.emotional_value * 0.35
            needs.append(
                {
                    "asset_id": asset.id,
                    "name": asset.name,
                    "kind": asset.kind,
                    "condition": asset.condition,
                    "status": asset.status,
                    "repair_cost_estimate": asset.repair_cost_estimate,
                    "urgency": round(max(0.0, min(1.0, urgency)), 3),
                }
            )
        needs.sort(key=lambda x: x["urgency"], reverse=True)
        return needs

    def vulnerable_assets(self, limit: int = 3) -> list[Asset]:
        items = self.assets()
        items.sort(key=lambda x: (x.condition, -x.emotional_value))
        return items[:limit]

    def context_for_prompt(self) -> str:
        items = self.vulnerable_assets()
        lines = []
        for asset in items:
            if asset.condition < 0.8 or asset.emotional_value > 0.8:
                lines.append(
                    f"- {asset.name}: 状态 {asset.status}/{asset.condition:.2f}，情感价值 {asset.emotional_value:.2f}，维修约 {asset.repair_cost_estimate:.0f} 元。"
                )
        return "重要物品：\n" + "\n".join(lines) if lines else "重要物品状态平稳。"

    def _log(
        self,
        date: str,
        asset: Asset,
        action: str,
        reason: str,
        condition_delta: float,
        cost: float = 0.0,
    ) -> None:
        self.store.append_unique_list_item(
            "assets",
            "maintenance_log.json",
            item={
                "id": stable_id(date, asset.id, action, reason),
                "date": date,
                "asset_id": asset.id,
                "name": asset.name,
                "action": action,
                "condition_delta": round(condition_delta, 3),
                "cost": round(cost, 2),
                "reason": reason,
            },
        )
