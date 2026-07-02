"""
Validation and impact selection for generated world changes.

LLM output should not be trusted as the source of truth.  This resolver keeps
changes small, bounded, and tied to known world objects whenever possible.
"""

from __future__ import annotations

from typing import Any

from .config import DAILY_EVENT_LIMITS, MARKET_INDICES
from .storage import JsonStore, stable_id


class ImpactResolver:
    def __init__(self, store: JsonStore | None = None):
        self.store = store
        self.market_categories = set(MARKET_INDICES)
        self.opportunity_kinds = {
            "art",
            "charity",
            "commission",
            "comfort_meal",
            "comfort_plan",
            "conducting",
            "concert",
            "concert_trip",
            "daily",
            "freelance",
            "home_music_space",
            "instrument",
            "instrument_assist",
            "instrument_repair",
            "misc",
            "performance",
            "recording",
            "rehearsal",
            "rest",
            "salon",
            "sheet_music",
            "study",
            "teaching",
            "travel",
            "work",
        }
        self.blocked_work_terms = (
            "996",
            "长时间坐班",
            "全职坐班",
            "固定坐班",
            "强制加班",
            "连续加班",
            "通宵加班",
            "无休",
            "大小周",
            "单休",
            "随叫随到",
        )
        self.asset_actions = {"damage", "repair", "note"}
        self.goal_actions = {"watch", "reserve", "drop", "purchased", "note"}

    def _limit(self, key: str) -> int:
        fallback = DAILY_EVENT_LIMITS.get(key, 3)
        if self.store is None:
            return fallback
        try:
            settings = self.store.read_json("settings.json", default={})
            runtime = (
                settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
            )
            value = runtime.get("limits", {}).get(key, fallback)
            return max(0, int(value))
        except (TypeError, ValueError, KeyError):
            return fallback

    def normalize_world_changes(self, date: str, changes: dict) -> dict:
        changes = self._unwrap_changes(changes)
        opportunities, rejected_work_impacts = self._normalize_opportunities(
            self._as_list(changes.get("new_opportunities"))
        )
        direct_impacts = [
            x
            for x in (
                self._normalize_direct_impact(i)
                for i in self._as_list(changes.get("direct_impacts_on_phrolova"))
            )
            if x
        ]
        direct_impacts = rejected_work_impacts + direct_impacts
        return {
            "npc_updates": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_npc_update(i)
                        for i in self._as_list(changes.get("npc_updates"))
                    )
                    if x
                ],
                "npc_updates",
            ),
            "market_changes": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_market_change(i)
                        for i in self._as_list(changes.get("market_changes"))
                    )
                    if x
                ],
                "world_changes",
            ),
            "location_changes": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_location_change(i)
                        for i in self._as_list(changes.get("location_changes"))
                    )
                    if x
                ],
                "world_changes",
            ),
            "network_changes": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_network_change(i)
                        for i in self._as_list(changes.get("network_changes"))
                    )
                    if x
                ],
                "world_changes",
            ),
            "goal_updates": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_goal_update(i)
                        for i in self._as_list(changes.get("goal_updates"))
                    )
                    if x
                ],
                "world_changes",
            ),
            "asset_updates": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_asset_update(i)
                        for i in self._as_list(changes.get("asset_updates"))
                    )
                    if x
                ],
                "world_changes",
            ),
            "new_opportunities": self._limit_list(opportunities, "opportunities"),
            "item_lore_updates": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_memory_item(i, "物品故事", ["item"])
                        for i in self._as_list(changes.get("item_lore_updates"))
                    )
                    if x
                ],
                "world_changes",
            ),
            "rumors": self._limit_list(
                [
                    x
                    for x in (
                        self._normalize_memory_item(i, "城市传闻", ["rumor"])
                        for i in self._as_list(changes.get("rumors"))
                    )
                    if x
                ],
                "world_changes",
            ),
            "direct_impacts_on_phrolova": self._limit_list(
                direct_impacts, "direct_impacts"
            ),
            "id": stable_id("world_changes", date, repr(changes)),
            "date": date,
        }

    def score_direct_impacts(self, impacts: list[dict]) -> list[dict]:
        scored = []
        for item in impacts:
            item = dict(item)
            score = self._float(item.get("importance"), 0.5, 0.0, 1.0)
            if item.get("money_delta"):
                score += min(
                    0.4,
                    abs(self._float(item["money_delta"], 0.0, -50_000, 50_000))
                    / 10_000,
                )
            if item.get("npc_id") or item.get("goal_id") or item.get("asset_id"):
                score += 0.2
            item["impact_score"] = round(min(1.0, score), 3)
            scored.append(item)
        scored.sort(key=lambda x: x.get("impact_score", 0), reverse=True)
        return scored[: self._limit("direct_impacts")]

    def _limit_list(self, items: list, key: str) -> list:
        if not isinstance(items, list):
            return []
        limit = self._limit(key)
        return items[:limit]

    def _unwrap_changes(self, changes: Any) -> dict:
        if not isinstance(changes, dict):
            return {}
        if isinstance(changes.get("changes"), dict):
            changes = changes["changes"]
        if isinstance(changes.get("world_changes"), dict):
            changes = changes["world_changes"]
        return changes

    def _as_list(self, value: Any) -> list:
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value]
        return []

    def _normalize_npc_update(self, item: Any) -> dict | None:
        if not isinstance(item, dict):
            return None
        npc_id = self._text(item.get("npc_id"), 80)
        if not npc_id:
            return None
        return {
            "npc_id": npc_id,
            "state": self._text(item.get("state"), 180),
            "story": self._text(item.get("story"), 320),
            "pressure_delta": self._float(item.get("pressure_delta"), 0.0, -0.18, 0.18),
            "importance": self._float(item.get("importance"), 0.55, 0.0, 1.0),
        }

    def _normalize_market_change(self, item: Any) -> dict | None:
        if not isinstance(item, dict):
            return None
        category = self._text(item.get("category"), 40)
        if category not in self.market_categories:
            return None
        return {
            "category": category,
            "delta": self._float(item.get("delta"), 0.0, -0.08, 0.08),
            "reason": self._text(item.get("reason"), 180, "物价出现小幅波动。"),
        }

    def _normalize_location_change(self, item: Any) -> dict | None:
        if not isinstance(item, dict):
            return None
        location_id = self._text(item.get("location_id"), 80)
        change = self._text(
            item.get("change") or item.get("text") or item.get("description"), 260
        )
        if not location_id or not change:
            return None
        return {
            "location_id": location_id,
            "change": change,
            "impact": self._text(item.get("impact"), 220),
            "price_delta": self._float(item.get("price_delta"), 0.0, -0.08, 0.08),
            "importance": self._float(item.get("importance"), 0.45, 0.0, 1.0),
            "tags": self._tags(item.get("tags"), ["location"]),
        }

    def _normalize_network_change(self, item: Any) -> dict | None:
        if not isinstance(item, dict):
            return None
        channel = self._text(item.get("channel"), 60)
        reason = self._text(
            item.get("reason") or item.get("text") or item.get("description"), 260
        )
        if not channel or not reason:
            return None
        return {
            "channel": channel,
            "delta": self._float(item.get("delta"), 0.0, -0.12, 0.12),
            "reason": reason,
            "reputation_delta": self._float(
                item.get("reputation_delta"), 0.0, -0.08, 0.08
            ),
            "importance": self._float(item.get("importance"), 0.5, 0.0, 1.0),
        }

    def _normalize_goal_update(self, item: Any) -> dict | None:
        if not isinstance(item, dict):
            return None
        action = self._text(item.get("action"), 30, "watch")
        if action not in self.goal_actions:
            action = "note"
        goal_id = self._text(item.get("goal_id"), 80)
        name = self._text(item.get("name"), 100)
        note = self._text(
            item.get("note") or item.get("progress_note") or item.get("description"),
            320,
        )
        if not goal_id and not name:
            return None
        return {
            "action": action,
            "goal_id": goal_id,
            "name": name,
            "price": self._float(item.get("price"), 0.0, 0.0, 300_000.0),
            "kind": self._text(item.get("kind"), 40, "item"),
            "desire": self._float(item.get("desire"), 0.55, 0.0, 1.0),
            "rational_resistance": self._float(
                item.get("rational_resistance"), 0.5, 0.0, 1.0
            ),
            "note": note,
            "importance": self._float(item.get("importance"), 0.55, 0.0, 1.0),
        }

    def _normalize_asset_update(self, item: Any) -> dict | None:
        if not isinstance(item, dict):
            return None
        asset_id = self._text(item.get("asset_id"), 80)
        if not asset_id:
            return None
        action = self._text(item.get("action"), 30, "note")
        if action not in self.asset_actions:
            action = "note"
        reason = self._text(
            item.get("reason") or item.get("text") or item.get("description"), 320
        )
        if not reason:
            return None
        return {
            "asset_id": asset_id,
            "action": action,
            "condition_delta": self._float(
                item.get("condition_delta"), 0.0, -0.25, 0.25
            ),
            "cost": self._float(item.get("cost"), 0.0, 0.0, 20_000.0),
            "reason": reason,
            "importance": self._float(item.get("importance"), 0.55, 0.0, 1.0),
        }

    def _normalize_opportunities(
        self, items: list[Any]
    ) -> tuple[list[dict], list[dict]]:
        opportunities = []
        rejected_impacts = []
        for item in items:
            opportunity, rejected_impact = self._normalize_opportunity(item)
            if opportunity:
                opportunities.append(opportunity)
            if rejected_impact:
                rejected_impacts.append(rejected_impact)
        return opportunities, rejected_impacts

    def _normalize_opportunity(self, item: Any) -> tuple[dict | None, dict | None]:
        if not isinstance(item, dict):
            return None, None
        if item.get("id"):
            normalized = dict(item)
            normalized["kind"] = self._text(normalized.get("kind"), 40, "misc")
            if normalized["kind"] not in self.opportunity_kinds:
                normalized["kind"] = "misc"
            return normalized, None

        title = self._text(item.get("title"), 80)
        if not title:
            return None, None
        kind = self._text(item.get("kind"), 40, "misc")
        if kind not in self.opportunity_kinds:
            kind = "misc"
        description = self._text(item.get("description"), 420)
        days_valid = int(round(self._float(item.get("days_valid"), 3.0, 1.0, 14.0)))
        cost = self._bounded_opportunity_cost(item.get("cost"), kind)
        income = self._bounded_opportunity_income(item.get("income"), kind)
        fatigue = self._float(item.get("fatigue"), 0.0, -0.6, 0.85)
        pressure = self._float(item.get("pressure"), 0.0, 0.0, 1.0)

        text_blob = f"{title} {description}"
        if kind in {
            "work",
            "teaching",
            "freelance",
            "commission",
            "performance",
            "salon",
        }:
            if self._contains_blocked_work(text_blob):
                return None, self._blocked_work_rejection_impact(
                    title=title,
                    description=description,
                    kind=kind,
                    item=item,
                )

        return {
            "title": title,
            "kind": kind,
            "days_valid": days_valid,
            "cost": round(cost, 2),
            "income": round(income, 2),
            "fatigue": round(fatigue, 3),
            "desire": self._float(item.get("desire"), 0.5, 0.0, 1.0),
            "pressure": round(pressure, 3),
            "source": self._text(item.get("source"), 60, "world_tick"),
            "description": description,
        }, None

    def _blocked_work_rejection_impact(
        self,
        title: str,
        description: str,
        kind: str,
        item: dict,
    ) -> dict:
        text_blob = f"{title} {description}"
        if self._looks_like_interview_scene(text_blob):
            text = (
                f"弗洛洛去看了《{title}》，听到对方把时间说得像一张没有出口的表。"
                "她没有争辩，确认这不是短期自由工作后，直接离开了。"
            )
            mood_hint = "冷静"
        else:
            text = (
                f"弗洛洛刷到《{title}》，很快看见里面不合适的长时间安排。"
                "她把页面关掉，没有把它放进自己的日程。"
            )
            mood_hint = "平静"
        if description:
            text += f" 原始邀请：{description}"
        refs = self._refs(item.get("refs"))
        tags = ["direct_impact", "work", "rejected_opportunity"]
        if kind not in tags:
            tags.append(kind)
        return {
            "title": f"拒绝不合适的工作：{title}",
            "text": self._text(text, 520),
            "money_delta": 0.0,
            "category": "work",
            "importance": self._float(item.get("importance"), 0.62, 0.0, 1.0),
            "mood_hint": mood_hint,
            "tags": tags,
            "refs": refs,
            "npc_id": refs.get("npc_id", ""),
            "goal_id": refs.get("goal_id", ""),
            "asset_id": refs.get("asset_id", ""),
        }

    def _normalize_memory_item(
        self, item: Any, fallback_title: str, fallback_tags: list[str]
    ) -> dict | None:
        if not isinstance(item, dict):
            return None
        title = self._text(item.get("title"), 90, fallback_title)
        text = self._text(item.get("text") or item.get("description"), 700)
        if not text:
            return None
        return {
            "title": title,
            "text": text,
            "tags": self._tags(item.get("tags"), fallback_tags),
            "refs": self._refs(item.get("refs")),
            "importance": self._float(item.get("importance"), 0.5, 0.0, 1.0),
        }

    def _normalize_direct_impact(self, item: Any) -> dict | None:
        if not isinstance(item, dict):
            return None
        title = self._text(item.get("title"), 90, "影响弗洛洛的事件")
        text = self._text(item.get("text") or item.get("description"), 520)
        money_delta = self._bounded_money_delta(
            item.get("money_delta"), item.get("category")
        )
        if not text and money_delta == 0:
            return None
        refs = self._refs(item.get("refs"))
        for key in ("npc_id", "goal_id", "asset_id", "location_id"):
            value = self._text(item.get(key), 80)
            if value:
                refs[key] = value
        return {
            "title": title,
            "text": text or title,
            "money_delta": money_delta,
            "category": self._text(item.get("category"), 60, "world_impact"),
            "importance": self._float(item.get("importance"), 0.55, 0.0, 1.0),
            "mood_hint": self._text(item.get("mood_hint"), 160),
            "tags": self._tags(item.get("tags"), ["direct_impact"]),
            "refs": refs,
            "npc_id": refs.get("npc_id", ""),
            "goal_id": refs.get("goal_id", ""),
            "asset_id": refs.get("asset_id", ""),
        }

    def _bounded_money_delta(self, value: Any, category: Any) -> float:
        amount = self._float(value, 0.0, -50_000.0, 50_000.0)
        if abs(amount) < 1:
            return 0.0
        cat = self._text(category, 60)
        if amount < 0:
            limit = {
                "instrument_repair": 12_000,
                "asset_damage": 12_000,
                "travel": 8_000,
                "lodging": 6_000,
                "concert_ticket": 5_000,
                "charity": 5_000,
            }.get(cat, 3_000)
            amount = max(amount, -float(limit))
        else:
            limit = {
                "sponsor": 20_000,
                "patron": 20_000,
                "performance": 12_000,
                "commission": 8_000,
                "teaching": 3_000,
                "work": 5_000,
            }.get(cat, 6_000)
            amount = min(amount, float(limit))
        return round(amount, 2)

    def _bounded_opportunity_cost(self, value: Any, kind: str) -> float:
        amount = self._float(value, 0.0, 0.0, 120_000.0)
        limit = {
            "charity": 8_000,
            "concert": 8_000,
            "concert_trip": 12_000,
            "comfort_meal": 2_000,
            "comfort_plan": 5_000,
            "daily": 3_000,
            "instrument": 120_000,
            "study": 60_000,
            "travel": 30_000,
        }.get(kind, 10_000)
        return round(min(amount, float(limit)), 2)

    def _bounded_opportunity_income(self, value: Any, kind: str) -> float:
        amount = self._float(value, 0.0, 0.0, 60_000.0)
        limit = {
            "commission": 8_000,
            "freelance": 6_000,
            "instrument_assist": 2_000,
            "performance": 12_000,
            "salon": 10_000,
            "study": 20_000,
            "teaching": 2_000,
            "work": 5_000,
        }.get(kind, 6_000)
        return round(min(amount, float(limit)), 2)

    def _contains_blocked_work(self, text: str) -> bool:
        return any(term in text for term in self.blocked_work_terms)

    def _looks_like_interview_scene(self, text: str) -> bool:
        interview_terms = (
            "面试",
            "试工",
            "入职",
            "负责人",
            "上司",
            "合同",
            "到场",
            "去了",
            "见面",
            "谈了",
        )
        return any(term in text for term in interview_terms)

    def _float(self, value: Any, default: float, low: float, high: float) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = default
        return max(low, min(high, number))

    def _text(self, value: Any, limit: int, default: str = "") -> str:
        if value is None:
            value = default
        text = str(value).replace("\r", "\n")
        text = "\n".join(part.strip() for part in text.splitlines() if part.strip())
        text = " ".join(text.split())
        if len(text) > limit:
            text = text[:limit].rstrip()
        return text

    def _tags(self, value: Any, fallback: list[str]) -> list[str]:
        raw = value if isinstance(value, list) else fallback
        tags = []
        for item in raw:
            tag = self._text(item, 40)
            if tag and tag not in tags:
                tags.append(tag)
            if len(tags) >= 8:
                break
        return tags or list(fallback)

    def _refs(self, value: Any) -> dict[str, str]:
        if not isinstance(value, dict):
            return {}
        refs = {}
        for key, item in value.items():
            k = self._text(key, 40)
            v = self._text(item, 100)
            if k and v:
                refs[k] = v
            if len(refs) >= 12:
                break
        return refs
