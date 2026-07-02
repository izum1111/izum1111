"""
Reputation and contact graph layer.

NPCManager stores people; NetworkManager stores generalized influence such as
reputation, sponsorship, work channels, and neighborhood channels.
"""

from __future__ import annotations

from .models import WorldState
from .storage import JsonStore, stable_id


DEFAULT_NETWORK = {
    "channels": {
        "teaching": {"strength": 0.42, "note": "学生、邻里和巷口小学介绍来的短课。"},
        "concert": {"strength": 0.46, "note": "小型演出、替班指挥、私人沙龙。"},
        "patron": {"strength": 0.18, "note": "赞助人还不稳定，只是偶尔浮现。"},
        "old_friends": {"strength": 0.34, "note": "旧友介绍来的零散机会。"},
        "nanxi_neighbors": {
            "strength": 0.5,
            "note": "南溪巷熟人社会，带来聚餐、照应、小麻烦和轻短课。",
        },
        "city_night": {
            "strength": 0.18,
            "note": "城里小寝室楼下夜市、酒吧街和年轻人群。",
        },
        "mall_theatre": {
            "strength": 0.28,
            "note": "澄桥剧院商场集合体的演出、购物和餐厅机会。",
        },
    },
    "debts": [],
}


class NetworkManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("npcs")

    def ensure_defaults(self) -> None:
        data = self.store.ensure_json(
            "npcs", "relationships.json", default=DEFAULT_NETWORK
        )
        if not isinstance(data, dict):
            data = DEFAULT_NETWORK
        channels = data.setdefault("channels", {})
        for key, value in DEFAULT_NETWORK["channels"].items():
            old = channels.get(key)
            if not isinstance(old, dict) or self._looks_corrupt(old):
                channels[key] = dict(value)
            else:
                old.setdefault("strength", value["strength"])
                if not old.get("note"):
                    old["note"] = value["note"]
        data.setdefault("debts", [])
        self.store.write_json("npcs", "relationships.json", data=data)

    def _looks_corrupt(self, row: dict) -> bool:
        text = str(row.get("note", ""))
        return any(marker in text for marker in ("瀛︾", "灏忓", "璧炲", "鏃у"))

    def apply_reputation_change(
        self, date: str, state: WorldState, delta: float, reason: str
    ) -> WorldState:
        state.reputation = round(max(0.0, min(1.0, state.reputation + delta)), 3)
        self.store.append_unique_list_item(
            "events",
            "history.json",
            item={
                "id": stable_id(date, "reputation", delta, reason),
                "date": date,
                "kind": "reputation",
                "delta": delta,
                "reason": reason,
            },
        )
        return state

    def apply_channel_change(
        self, date: str, channel: str, delta: float, reason: str
    ) -> dict:
        self.ensure_defaults()
        data = self.store.read_json("npcs", "relationships.json", default={})
        channels = data.setdefault("channels", {})
        row = channels.setdefault(channel, {"strength": 0.1, "note": ""})
        old = float(row.get("strength", 0.1))
        new = round(max(0.0, min(1.0, old + delta)), 3)
        row["strength"] = new
        row["note"] = reason or row.get("note", "")
        data["channels"] = channels
        self.store.write_json("npcs", "relationships.json", data=data)
        record = {
            "id": stable_id(date, "network", channel, delta, reason),
            "date": date,
            "kind": "network",
            "channel": channel,
            "old": old,
            "new": new,
            "delta": round(delta, 3),
            "reason": reason,
        }
        self.store.append_unique_list_item("events", "history.json", item=record)
        return record

    def add_debt_or_favor(
        self,
        date: str,
        person: str,
        description: str,
        weight: float = 0.3,
        direction: str = "owed_to_phrolova",
    ) -> dict:
        self.ensure_defaults()
        data = self.store.read_json("npcs", "relationships.json", default={})
        favor = {
            "id": stable_id(date, person, description, direction),
            "date": date,
            "person": person,
            "description": description,
            "weight": round(max(0.0, min(1.0, weight)), 3),
            "direction": direction,
        }
        data.setdefault("debts", []).append(favor)
        data["debts"] = data["debts"][-80:]
        self.store.write_json("npcs", "relationships.json", data=data)
        return favor

    def strongest_channels(self, limit: int = 3) -> list[dict]:
        self.ensure_defaults()
        data = self.store.read_json("npcs", "relationships.json", default={})
        channels = [
            {"id": key, **value}
            for key, value in data.get("channels", {}).items()
            if isinstance(value, dict)
        ]
        channels.sort(key=lambda x: x.get("strength", 0), reverse=True)
        return channels[:limit]

    def context_for_prompt(self) -> str:
        channels = self.strongest_channels()
        if not channels:
            return "暂时没有明显的人脉机会。"
        return "人脉渠道：" + "；".join(
            f"{c['id']} {c.get('strength', 0):.2f}（{c.get('note', '')}）"
            for c in channels
        )
