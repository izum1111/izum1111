"""
Longing and high-value target system.
"""

from __future__ import annotations

import random
from datetime import datetime
from typing import Any

from .models import Goal, WorldState
from .storage import JsonStore, stable_id, merge_templates
from ..plugin_settings import as_float, get_path


FINAL_GOAL_STATES = {"satisfied", "regretted", "dropped"}
ACTIVE_GOAL_STATES = {"watching", "considering", "saving", "reserved", "purchased"}

DEFAULT_GOAL_TEMPLATES = [
    {
        "id": "goal_hongmu_violin",
        "name": "手工红木小提琴",
        "price": 100_000,
        "kind": "instrument",
        "desire": 0.82,
        "rational_resistance": 0.74,
        "story_ref": "item_hongmu_violin_story",
        "weight": 1.0,
        "source_hook": "旧琴坊、段宏、红木背板短诗",
        "note": "太贵了。先记下来，不看第二遍。可她还是会看。",
        "tags": ["instrument", "violin", "high_value"],
    },
    {
        "id": "goal_old_french_bow",
        "name": "旧法国琴弓",
        "price": 42_000,
        "kind": "instrument_accessory",
        "desire": 0.62,
        "rational_resistance": 0.68,
        "story_ref": "item_old_french_bow_story",
        "weight": 0.72,
        "source_hook": "二手乐器店、试弓、音色变亮",
        "note": "它不如一把琴那样夸张，但价格仍然会让她把页面关掉。",
        "tags": ["instrument", "bow", "high_value"],
    },
    {
        "id": "goal_vienna_masterclass_trip",
        "name": "维也纳大师课短期行程",
        "price": 68_000,
        "kind": "study_trip",
        "desire": 0.7,
        "rational_resistance": 0.76,
        "story_ref": "study_vienna_masterclass_story",
        "weight": 0.58,
        "source_hook": "赞助人名片、大师课、短期出国学习",
        "note": "她想去，但不想把自己交给任何长期绑定的安排。",
        "tags": ["study", "travel", "high_value"],
    },
    {
        "id": "goal_chamber_music_festival",
        "name": "外地室内乐节全程票和旅费",
        "price": 18_000,
        "kind": "concert_trip",
        "desire": 0.66,
        "rational_resistance": 0.48,
        "story_ref": "concert_trip_chamber_festival",
        "weight": 0.8,
        "source_hook": "演出海报、想听的曲目、外地旅行",
        "note": "不算买不起，但她知道这会让接下来几天的消费变得谨慎。",
        "tags": ["concert", "travel", "high_value"],
    },
    {
        "id": "goal_private_score_collection",
        "name": "私人旧谱收藏",
        "price": 26_000,
        "kind": "score_collection",
        "desire": 0.58,
        "rational_resistance": 0.62,
        "story_ref": "score_collection_story",
        "weight": 0.54,
        "source_hook": "旧书摊、手写批注、没人要的乐谱",
        "note": "她说只是看一看，手指却已经把价格截了图。",
        "tags": ["score", "archive", "high_value"],
    },
    {
        "id": "goal_courtyard_music_shed",
        "name": "南溪大宅院露天小演奏棚",
        "price": 32_000,
        "kind": "home_music_space",
        "desire": 0.56,
        "rational_resistance": 0.58,
        "story_ref": "nanxi_courtyard_music_shed",
        "weight": 0.46,
        "source_hook": "晒谷坪长桌、邻里聚餐、院子里的雨棚和小型音响",
        "note": "如果院子里能有一个不怕小雨的演奏角，邻居和孩子们大概会常来听。",
        "tags": ["home", "village", "music_space", "high_value"],
    },
    {
        "id": "goal_city_studio_keyboard",
        "name": "城里小寝室静音电钢琴",
        "price": 12_000,
        "kind": "home_instrument",
        "desire": 0.52,
        "rational_resistance": 0.46,
        "story_ref": "city_studio_keyboard",
        "weight": 0.5,
        "source_hook": "二十三楼小寝室、夜里不想扰民、临时练习",
        "note": "不算奢侈，但会让城里那个小房间更像真正能过夜的地方。",
        "tags": ["city", "studio", "instrument"],
    },
    {
        "id": "goal_recording_microphone_set",
        "name": "小型录音麦克风套装",
        "price": 18_500,
        "kind": "recording_equipment",
        "desire": 0.54,
        "rational_resistance": 0.55,
        "story_ref": "recording_microphone_set",
        "weight": 0.48,
        "source_hook": "录音棚、夜里想记录一段旋律、城里小寝室",
        "note": "它会让很多短小念头被留下，但价格仍然不是随手能买。",
        "tags": ["recording", "city", "equipment", "high_value"],
    },
    {
        "id": "goal_weatherproof_violin_case",
        "name": "防潮轻量琴盒",
        "price": 9_600,
        "kind": "instrument_care",
        "desire": 0.5,
        "rational_resistance": 0.42,
        "story_ref": "weatherproof_violin_case",
        "weight": 0.62,
        "source_hook": "南溪巷雨季、城里通勤、琴盒被撞过一次",
        "note": "比起奢侈品，它更像给常用小提琴买一层安心。",
        "tags": ["instrument", "maintenance", "rain", "travel"],
    },
    {
        "id": "goal_night_train_concert_trip",
        "name": "夜车去外城听一场现场",
        "price": 7_800,
        "kind": "concert_trip",
        "desire": 0.68,
        "rational_resistance": 0.4,
        "story_ref": "night_train_concert_trip",
        "weight": 0.7,
        "source_hook": "刷手机看到只演一晚的曲目、夜车、临时旅行",
        "note": "如果真的很想听，她会去，只是订票时心里会沉一下。",
        "tags": ["concert", "travel", "desire"],
    },
    {
        "id": "goal_nanxi_piano_corner",
        "name": "南溪大宅院小琴角改造",
        "price": 24_000,
        "kind": "home_music_space",
        "desire": 0.57,
        "rational_resistance": 0.57,
        "story_ref": "nanxi_piano_corner",
        "weight": 0.42,
        "source_hook": "葡萄架、雨天、孩子们围观练琴",
        "note": "这会让家里多一个真正可以练习和发呆的角落。",
        "tags": ["home", "village", "music_space", "high_value"],
    },
    {
        "id": "goal_black_performance_coat",
        "name": "新的黑色演出长外套",
        "price": 8_800,
        "kind": "performance_clothing",
        "desire": 0.44,
        "rational_resistance": 0.46,
        "story_ref": "black_performance_coat",
        "weight": 0.5,
        "source_hook": "旧演出服袖口磨损、雨夜后台、商场橱窗",
        "note": "她不太承认自己在意这些，但演出前照镜子时会想起。",
        "tags": ["performance", "clothing", "city"],
    },
    {
        "id": "goal_private_rest_week",
        "name": "一周不接工作的私人休息预算",
        "price": 6_500,
        "kind": "rest_budget",
        "desire": 0.6,
        "rational_resistance": 0.38,
        "story_ref": "private_rest_week",
        "weight": 0.52,
        "source_hook": "连续工作、休息债、南溪巷雨声",
        "note": "它不是物品，却能买回一周不解释、不赶场、不接电话的自由。",
        "tags": ["rest", "autonomy", "budget"],
    },
    {
        "id": "goal_old_mahler_score",
        "name": "带手写批注的马勒旧总谱",
        "price": 15_000,
        "kind": "score_collection",
        "desire": 0.61,
        "rational_resistance": 0.58,
        "story_ref": "old_mahler_score",
        "weight": 0.46,
        "source_hook": "旧书摊、潮湿纸页、陌生人的手写批注",
        "note": "它像一段别人留下的思考，贵得不合理，又让人放不下。",
        "tags": ["score", "archive", "collection", "high_value"],
    },
    {
        "id": "goal_luthier_rehair_and_setup",
        "name": "琴弓重配毛和整琴保养",
        "price": 5_200,
        "kind": "instrument_care",
        "desire": 0.47,
        "rational_resistance": 0.34,
        "story_ref": "luthier_rehair_and_setup",
        "weight": 0.66,
        "source_hook": "段宏、雨季、常用小提琴状态",
        "note": "这不是想买新东西，而是让手里的旧东西继续可靠。",
        "tags": ["instrument", "maintenance", "violin"],
    },
]


_MOJIBAKE_MARKERS = ("鎵嬪", "缁翠", "绉佷汉", "澶栧", "鏃ф", "涓€")


def _looks_corrupt(row: dict) -> bool:
    text = " ".join(str(row.get(key, "")) for key in ("name", "source_hook", "note"))
    return sum(1 for marker in _MOJIBAKE_MARKERS if marker in text) >= 2


class GoalManager:
    def __init__(self, store: JsonStore, rag_store=None):
        self.store = store
        self.rag_store = rag_store
        self.store.ensure_dir("goals")

    def _safety_reserve(self) -> float:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        return as_float(get_path(runtime, "economy.safety_reserve", 60_000), 60_000)

    def _base_balance(self) -> float:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        return as_float(get_path(runtime, "economy.base_balance", 100_000), 100_000)

    def ensure_defaults(self) -> None:
        self._ensure_goal_templates()
        self.store.ensure_json("goals", "goals.json", default=[])
        self.store.ensure_json("goals", "goal_history.json", default=[])
        self.store.ensure_json("goals", "lifecycle_log.json", default=[])

    def _ensure_goal_templates(self) -> None:
        defaults = [self._normalize_template(item) for item in DEFAULT_GOAL_TEMPLATES]
        merge_templates(
            self.store,
            ["goals", "templates.json"],
            defaults,
            self._normalize_template,
            _looks_corrupt,
        )

    def goal_templates(self) -> list[dict]:
        self.ensure_defaults()
        rows = self.store.read_json("goals", "templates.json", default=[])
        if not isinstance(rows, list):
            return []
        return [
            self._normalize_template(row)
            for row in rows
            if isinstance(row, dict) and not _looks_corrupt(row)
        ]

    def all_goals(self) -> list[Goal]:
        self.ensure_defaults()
        return [
            Goal.from_dict(row)
            for row in self.store.read_json("goals", "goals.json", default=[])
            if isinstance(row, dict)
        ]

    def active_goals(self) -> list[Goal]:
        return [goal for goal in self.all_goals() if goal.status in ACTIVE_GOAL_STATES]

    def upsert_goal(self, goal: Goal) -> None:
        self.store.upsert_list_item("goals", "goals.json", item=goal.to_dict())

    def add_goal(
        self,
        name: str,
        price: float,
        kind: str,
        date: str,
        goal_id: str = "",
        desire: float = 0.55,
        rational_resistance: float = 0.5,
        story_ref: str = "",
        note: str = "",
        metadata: dict | None = None,
    ) -> Goal:
        goal = Goal(
            id=goal_id or stable_id("goal", name, price, kind),
            name=name,
            price=price,
            kind=kind,
            desire=desire,
            rational_resistance=rational_resistance,
            status="watching",
            created_at=date,
            story_ref=story_ref,
            progress_note=note,
            metadata=metadata or {},
        )
        self.upsert_goal(goal)
        self._history(date, "add", goal, note or f"开始关注{name}")
        return goal

    def update_status(
        self, goal_id: str, status: str, date: str, note: str = ""
    ) -> bool:
        goals = self.all_goals()
        changed = False
        for goal in goals:
            if goal.id == goal_id:
                goal.status = status
                if note:
                    goal.progress_note = note
                self._history(date, status, goal, note)
                changed = True
                break
        if changed:
            self.store.write_json(
                "goals", "goals.json", data=[x.to_dict() for x in goals]
            )
        return changed

    def maybe_seed_goal_candidate(self, date: str, state: WorldState) -> dict | None:
        self.ensure_defaults()
        active = self.active_goals()
        if len(active) >= 5:
            return None

        all_goals = self.all_goals()
        known_ids = {goal.id for goal in all_goals}
        known_names = {goal.name for goal in all_goals}
        candidates = [
            item
            for item in self.goal_templates()
            if item.get("id") not in known_ids and item.get("name") not in known_names
        ]
        if not candidates:
            return None

        rng = random.Random(
            stable_id("goal_seed", date, round(state.balance, 2), state.current_date)
        )
        wealth_factor = max(
            0.0,
            min(
                1.0,
                (state.balance - self._base_balance()) / max(1.0, self._base_balance()),
            ),
        )
        pressure = float(state.flags.get("goal_pressure", 0) or 0)
        chance = (
            0.035
            + state.spending_temperature * 0.075
            + state.financial_security * 0.025
            + wealth_factor * 0.06
        )
        if pressure >= 0.45:
            chance *= 0.45
        if len(active) >= 3:
            chance *= 0.55
        chance = max(0.015, min(0.18, chance))
        if rng.random() > chance:
            return None

        weighted = []
        for item in candidates:
            weight = float(item.get("weight", 0.5) or 0.5)
            affordability = state.balance / max(1.0, float(item.get("price", 1) or 1))
            if affordability < 0.18:
                weight *= 0.55
            elif affordability > 1.2:
                weight *= 1.18
            weighted.append((max(0.01, weight), item))
        total = sum(weight for weight, _ in weighted)
        pick = rng.random() * total
        current = 0.0
        selected = weighted[-1][1]
        for weight, item in weighted:
            current += weight
            if current >= pick:
                selected = item
                break

        return {
            "goal_id": selected["id"],
            "action": "watch",
            "name": selected["name"],
            "price": selected["price"],
            "kind": selected["kind"],
            "desire": selected["desire"],
            "rational_resistance": selected["rational_resistance"],
            "story_ref": selected.get("story_ref", ""),
            "note": selected.get("note", ""),
            "importance": max(
                0.5, min(0.82, float(selected.get("desire", 0.55) or 0.55))
            ),
            "metadata": {
                "source": "auto_goal_seed",
                "source_hook": selected.get("source_hook", ""),
                "tags": selected.get("tags", []),
                "discovered_at": date,
            },
        }

    def advance_lifecycle(self, date: str, state: WorldState) -> list[dict[str, Any]]:
        """Move goals through see -> hesitate -> save -> reserve -> buy -> reflect."""
        self.ensure_defaults()
        goals = self.all_goals()
        transitions: list[dict[str, Any]] = []
        lifecycle_log = self.store.read_json("goals", "lifecycle_log.json", default=[])
        existing_ids = {row.get("id") for row in lifecycle_log if isinstance(row, dict)}

        for goal in goals:
            if goal.status in FINAL_GOAL_STATES:
                continue

            old_status = goal.status or "watching"
            meta = dict(goal.metadata or {})
            meta["seen_count"] = int(meta.get("seen_count", 0) or 0) + 1
            meta["last_reviewed"] = date

            affordability = state.balance / max(1.0, goal.price)
            pressure = (
                goal.desire
                * goal.rational_resistance
                * (1.0 - min(0.9, affordability * 0.55))
            )
            meta["restraint_level"] = round(max(0.0, min(1.0, pressure)), 3)

            note = ""
            purchase_amount = 0.0
            if old_status == "watching":
                if meta["seen_count"] >= 2 or goal.desire >= 0.72:
                    goal.status = "considering"
                    note = f"她不再只是看见《{goal.name}》，而是开始认真比较价格、声音和自己还能不能承担。"
            elif old_status == "considering":
                meta["days_in_considering"] = (
                    int(meta.get("days_in_considering", 0) or 0) + 1
                )
                days_considering = meta["days_in_considering"]
                if days_considering > 10 and goal.desire < 0.65:
                    if random.random() < 0.08:
                        goal.status = "watching"
                        meta["seen_count"] = 1
                        meta["days_in_considering"] = 0
                        note = f"她又看了一眼《{goal.name}》，但这次没有打开页面。"
                if not note and (
                    goal.price > state.balance * 0.42
                    or goal.rational_resistance >= 0.62
                ):
                    goal.status = "saving"
                    note = f"《{goal.name}》进入存钱和限制消费状态。她会少一点随手花钱，把欲望压进预算里。"
                elif (
                    affordability >= 1.45
                    and goal.desire > goal.rational_resistance + 0.08
                ):
                    goal.status = "reserved"
                    meta["reserved_at"] = date
                    note = f"她给《{goal.name}》留了一个预约窗口，还没有买，只是允许自己认真靠近一次。"
            elif old_status == "saving":
                meta["days_in_saving"] = int(meta.get("days_in_saving", 0) or 0) + 1
                if affordability >= 1.65 and state.financial_security >= 0.55:
                    goal.status = "reserved"
                    meta["reserved_at"] = date
                    meta["days_in_saving"] = 0
                    note = f"钱已经不那么紧，她把《{goal.name}》从收藏夹挪到预约列表。"
                elif (
                    state.financial_security < 0.25
                    and goal.rational_resistance > goal.desire
                ):
                    note = f"她把《{goal.name}》继续压后。不是不要，是今天不能让它支配账本。"
                days_saving = meta["days_in_saving"]
                if not note and days_saving > 14:
                    drop_chance = 0.15 if days_saving > 30 else 0.05
                    if random.random() < drop_chance:
                        goal.status = "dropped"
                        note = (
                            f"她最终决定不买《{goal.name}》了。不是不想要，是算不过来。"
                        )
                        meta["days_in_saving"] = 0
                        # 写入 RAG
                        if self.rag_store:
                            self.rag_store.add_entry(
                                date=date,
                                kind="goal_drop",
                                title=f"放弃目标：{goal.name}",
                                text=note,
                                tags=["goal", "drop", goal.kind],
                                importance=0.65,
                            )
                        # 安排回响（7-14天后）
                        meta["echo_after_days"] = random.randint(7, 14)
                        meta["dropped_date"] = date
                        meta["echo_count"] = 0
            elif old_status == "reserved":
                can_buy = state.balance - goal.price >= max(
                    self._safety_reserve(), state.balance * 0.25
                ) and goal.desire >= max(0.72, goal.rational_resistance + 0.06)
                if can_buy:
                    goal.status = "purchased"
                    meta["purchased_at"] = date
                    purchase_amount = float(goal.price)
                    note = f"她买下了《{goal.name}》。这不是冲动消费，而是一个已经反复克制过的决定。"
                elif affordability < 0.9:
                    goal.status = "saving"
                    note = f"预约被她放回存钱状态。余额提醒她，现在还不是把它带回家的时候。"
            elif old_status == "purchased":
                purchased_at = str(meta.get("purchased_at", date))
                if self._days_between(purchased_at, date) >= 2:
                    if (
                        state.financial_security < 0.28
                        or state.balance < self._base_balance() * 0.3
                    ):
                        goal.status = "regretted"
                        note = f"买下《{goal.name}》后的账本压力太明显。她并不否认喜欢它，但后悔也是真的。"
                    else:
                        goal.status = "satisfied"
                        note = f"《{goal.name}》已经进入她的生活。昂贵的决定没有消失，但满足感压过了犹豫。"

            if note:
                goal.progress_note = note
            goal.metadata = meta

            if goal.status != old_status or note:
                transition = {
                    "id": stable_id(
                        date, "goal_lifecycle", goal.id, old_status, goal.status, note
                    ),
                    "date": date,
                    "goal_id": goal.id,
                    "name": goal.name,
                    "from": old_status,
                    "to": goal.status,
                    "note": note,
                    "price": goal.price,
                    "purchase_amount": purchase_amount,
                    "restraint_level": meta["restraint_level"],
                    "importance": max(
                        0.45,
                        min(0.88, goal.desire * 0.55 + meta["restraint_level"] * 0.35),
                    ),
                }
                transitions.append(transition)
                if transition["id"] not in existing_ids:
                    lifecycle_log.append(transition)
                self._history(date, f"lifecycle:{goal.status}", goal, note)

        # 放弃回响检查
        for goal in goals:
            meta = dict(goal.metadata or {})
            if goal.status != "dropped" or not meta.get("dropped_date"):
                continue
            dropped_date = str(meta.get("dropped_date", ""))
            echo_days = int(meta.get("echo_after_days", 0))
            echo_count = int(meta.get("echo_count", 0))
            if echo_count >= 2 or not dropped_date or not echo_days:
                continue
            try:
                from datetime import datetime as dt

                gap = (
                    dt.strptime(date, "%Y-%m-%d")
                    - dt.strptime(dropped_date, "%Y-%m-%d")
                ).days
                if gap >= echo_days:
                    if self.rag_store:
                        self.rag_store.add_entry(
                            date=date,
                            kind="goal_echo",
                            title=f"放弃回响：{goal.name}",
                            text=f"她又看到了《{goal.name}》的信息。这次没有点进去。",
                            tags=["goal", "echo", goal.kind],
                            importance=0.42,
                        )
                    meta["echo_count"] = echo_count + 1
                    meta["echo_after_days"] = echo_days + random.randint(14, 21)
                    goal.metadata = meta
            except:
                pass

        self.store.write_json(
            "goals", "goals.json", data=[goal.to_dict() for goal in goals]
        )
        self.store.write_json("goals", "lifecycle_log.json", data=lifecycle_log[-720:])
        return transitions

    def apply_goal_budget_lock(
        self, date: str, state: WorldState
    ) -> tuple[WorldState, dict[str, Any]]:
        pressure = self.goal_pressure(state)
        focus = self.focus_goals(state, limit=1)
        locked = 0.0
        if focus:
            goal = focus[0]
            locked = min(
                max(0.0, state.balance),
                goal.price * goal.desire * goal.rational_resistance * 0.18,
            )

        level = "none"
        if pressure >= 0.62:
            level = "strong"
        elif pressure >= 0.36:
            level = "medium"
        elif pressure >= 0.16:
            level = "light"

        state.flags["goal_pressure"] = pressure
        state.flags["goal_consumption_restraint"] = level
        state.flags["goal_locked_amount"] = round(locked, 2)
        state.budgets["goals"] = round(locked, 2)
        return state, {
            "date": date,
            "pressure": pressure,
            "restraint": level,
            "locked_amount": round(locked, 2),
            "focus_goal": focus[0].to_dict() if focus else None,
        }

    def apply_update(
        self, date: str, update: dict, state: WorldState | None = None
    ) -> Goal | None:
        action = update.get("action", "note")
        goal_id = update.get("goal_id", "")
        goals = self.all_goals()
        target = None
        if goal_id:
            for goal in goals:
                if goal.id == goal_id:
                    target = goal
                    break
        if not target and update.get("name"):
            for goal in goals:
                if goal.name == update["name"]:
                    target = goal
                    break

        if not target:
            if not update.get("name") or not update.get("price"):
                return None
            return self.add_goal(
                name=update["name"],
                price=float(update.get("price", 0)),
                kind=update.get("kind", "item"),
                date=date,
                goal_id=goal_id,
                desire=float(update.get("desire", 0.55)),
                rational_resistance=float(update.get("rational_resistance", 0.5)),
                story_ref=update.get("story_ref", ""),
                note=update.get("note", ""),
                metadata=update.get("metadata", {}),
            )

        status_map = {
            "watch": "watching",
            "consider": "considering",
            "save": "saving",
            "reserve": "reserved",
            "drop": "dropped",
            "purchased": "purchased",
            "satisfied": "satisfied",
            "regretted": "regretted",
        }
        if action in status_map:
            target.status = status_map[action]
        if update.get("price"):
            target.price = float(update["price"])
        if update.get("desire") is not None:
            target.desire = float(update["desire"])
        if update.get("rational_resistance") is not None:
            target.rational_resistance = float(update["rational_resistance"])
        if update.get("note"):
            target.progress_note = update["note"]
        if update.get("story_ref"):
            target.story_ref = update["story_ref"]
        if isinstance(update.get("metadata"), dict):
            merged = dict(target.metadata or {})
            merged.update(update["metadata"])
            target.metadata = merged
        self.upsert_goal(target)
        self._history(date, action, target, update.get("note", ""))
        return target

    def review_goals(self, date: str, state: WorldState) -> list[dict]:
        updates = []
        for goal in self.active_goals():
            ratio = state.balance / max(1.0, goal.price)
            old_note = goal.progress_note
            if ratio >= 2.0 and goal.desire > 0.7:
                goal.progress_note = (
                    "钱已经足够宽裕，真正的问题变成：它是不是值得被带回家。"
                )
            elif ratio < 0.35:
                goal.progress_note = (
                    "先不碰它。余额离这个价格太远，看多了只会让人发紧。"
                )
            elif state.flags.get("goal_pressure", 0) > 0.45 or goal.status == "saving":
                goal.progress_note = "它仍然很想要，但这份想要正在限制今天的消费。"
            if goal.progress_note != old_note:
                self.upsert_goal(goal)
                self._history(date, "review", goal, goal.progress_note)
                updates.append(goal.to_dict())
        return updates

    def goal_pressure(self, state: WorldState | None = None) -> float:
        goals = self.active_goals()
        if not goals:
            return 0.0
        balance = state.balance if state else self._base_balance()
        pressure = 0.0
        for goal in goals:
            affordability = max(0.0, min(1.0, balance / max(1.0, goal.price)))
            pressure += (
                goal.desire
                * goal.rational_resistance
                * (1.0 - min(0.85, affordability * 0.85))
            )
        return round(max(0.0, min(1.0, pressure / max(1, len(goals)))), 3)

    def focus_goals(
        self, state: WorldState | None = None, limit: int = 3
    ) -> list[Goal]:
        balance = state.balance if state else self._base_balance()
        goals = self.active_goals()
        goals.sort(
            key=lambda g: (
                g.desire * 0.55
                + g.rational_resistance * 0.25
                + (1 if g.price > balance * 0.5 else 0) * 0.2
            ),
            reverse=True,
        )
        return goals[:limit]

    def context_for_prompt(self, state: WorldState | None = None) -> str:
        goals = self.focus_goals(state)
        if not goals:
            return "最近没有特别强烈的高价值目标。"
        lines = ["近期目标/欲望："]
        for goal in goals:
            lines.append(
                f"- {goal.name}，约 {goal.price:.0f} 元，状态 {goal.status}，欲望 {goal.desire:.2f}，理性阻力 {goal.rational_resistance:.2f}。{goal.progress_note}"
            )
        return "\n".join(lines)

    def lifecycle_summary(self, limit: int = 8) -> dict[str, Any]:
        rows = self.store.read_json("goals", "lifecycle_log.json", default=[])
        return {
            "active": [goal.to_dict() for goal in self.active_goals()],
            "recent_transitions": rows[-limit:],
        }

    def _history(self, date: str, action: str, goal: Goal, note: str = "") -> None:
        self.store.append_unique_list_item(
            "goals",
            "goal_history.json",
            item={
                "id": stable_id(date, action, goal.id, note),
                "date": date,
                "action": action,
                "goal_id": goal.id,
                "name": goal.name,
                "note": note,
            },
        )

    def _days_between(self, start: str, end: str) -> int:
        try:
            return (
                datetime.strptime(end, "%Y-%m-%d")
                - datetime.strptime(start, "%Y-%m-%d")
            ).days
        except ValueError:
            return 0

    def _normalize_template(self, row: dict) -> dict:
        item = dict(row)
        name = str(item.get("name") or "未命名高价值目标").strip()
        kind = str(item.get("kind") or "item").strip()
        item["id"] = str(
            item.get("id") or stable_id("goal_template", name, kind, length=14)
        ).strip()
        item["name"] = name
        item["kind"] = kind
        try:
            item["price"] = float(item.get("price", 0) or 0)
        except (TypeError, ValueError):
            item["price"] = 0.0
        try:
            item["desire"] = max(0.0, min(1.0, float(item.get("desire", 0.55) or 0.55)))
        except (TypeError, ValueError):
            item["desire"] = 0.55
        try:
            item["rational_resistance"] = max(
                0.0, min(1.0, float(item.get("rational_resistance", 0.5) or 0.5))
            )
        except (TypeError, ValueError):
            item["rational_resistance"] = 0.5
        try:
            item["weight"] = max(0.01, float(item.get("weight", 0.5) or 0.5))
        except (TypeError, ValueError):
            item["weight"] = 0.5
        item["story_ref"] = str(item.get("story_ref") or "")
        item["source_hook"] = str(item.get("source_hook") or "")
        item["note"] = str(item.get("note") or "")
        tags = item.get("tags", [])
        item["tags"] = tags if isinstance(tags, list) else []
        return item
