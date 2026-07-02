"""
Future planning layer.

This layer produces planning hints, opportunity creation, and conservative
calendar suggestions. It never binds Phrolova into long work blocks.
"""

from __future__ import annotations

from .clock import LifeClock
from .models import WorldState
from .opportunities import OpportunityManager
from .storage import JsonStore
from ..plugin_settings import as_float, get_path


class Planner:
    def __init__(self, store: JsonStore, opportunities: OpportunityManager):
        self.store = store
        self.opportunities = opportunities

    def _wealthy_balance(self) -> float:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        return as_float(get_path(runtime, "economy.wealthy_balance", 200_000), 200_000)

    def planning_bias(self, state: WorldState) -> dict:
        if state.financial_security < 0.25:
            if state.work_fatigue > 0.72 or state.flags.get("rest_priority_until"):
                return {
                    "mode": "rest_protected",
                    "work_weight": 0.08,
                    "travel_weight": 0.04,
                    "comfort_spend_weight": 0.06,
                    "note": "钱确实紧，但疲劳已经压过赚钱冲动。今天优先保留休息和恢复，不能用短工继续透支。",
                }
            return {
                "mode": "earn",
                "work_weight": 0.78,
                "travel_weight": 0.08,
                "comfort_spend_weight": 0.04,
                "note": "钱明显不稳，优先短期高价值工作，但不能连续透支。",
            }
        if state.financial_security < 0.5:
            if state.work_fatigue > 0.75 or state.flags.get("rest_priority_until"):
                return {
                    "mode": "rest_protected",
                    "work_weight": 0.08,
                    "travel_weight": 0.08,
                    "comfort_spend_weight": 0.1,
                    "note": "谨慎期叠加疲劳期。减少新增工作，只保留可拒绝的轻量安排。",
                }
            return {
                "mode": "stabilize",
                "work_weight": 0.52,
                "travel_weight": 0.12,
                "comfort_spend_weight": 0.14,
                "note": "谨慎接工作，减少非必要消费。",
            }
        if state.balance > self._wealthy_balance():
            return {
                "mode": "free",
                "work_weight": 0.12,
                "travel_weight": 0.48,
                "comfort_spend_weight": 0.52,
                "note": "钱给了她自由。更容易安排演出、旅行、餐厅、观演和城里小寝室过夜。",
            }
        return {
            "mode": "balanced",
            "work_weight": 0.28,
            "travel_weight": 0.24,
            "comfort_spend_weight": 0.28,
            "note": "普通节奏，工作、休息、南溪巷日常和城市活动都保留余地。",
        }

    def maybe_seed_opportunities(
        self,
        date: str,
        state: WorldState,
        asset_needs: list[dict] | None = None,
    ) -> list[dict]:
        bias = self.planning_bias(state)
        asset_needs = asset_needs or []
        created = self.create_maintenance_opportunities(date, state, asset_needs)

        if bias["mode"] == "free":
            opp = self.opportunities.create(
                date,
                title="邻城室内乐演出和短旅行",
                kind="concert_trip",
                days_valid=4,
                cost=1_200,
                fatigue=0.18,
                desire=0.72,
                source="planner",
                description="票还在，车程也不算远。富有时她更容易直接去听一场想听的演出。",
            )
            created.append(opp.to_dict())
            opp = self.opportunities.create(
                date,
                title="澄桥商场餐厅和剧院一晚",
                kind="comfort_plan",
                days_valid=3,
                cost=520,
                fatigue=0.08,
                desire=0.66,
                source="planner",
                description="几里地外就是餐厅、商场和剧院，城市并不遥远。",
            )
            created.append(opp.to_dict())
        elif bias["mode"] == "rest_protected":
            opp = self.opportunities.create(
                date,
                title="留白休息，不接新的短工",
                kind="rest",
                days_valid=1,
                fatigue=-0.12,
                desire=0.7,
                pressure=0.12,
                source="planner_rest_guard",
                description="疲劳已经积累。今天适合把下午空出来，练习、发呆、整理谱子或去荷塘边坐一会儿。",
            )
            created.append(opp.to_dict())
        elif bias["mode"] in ("earn", "stabilize"):
            opp = self.opportunities.create(
                date,
                title="城南琴房临时加课",
                kind="teaching",
                days_valid=1,
                income=600,
                fatigue=0.16,
                desire=0.28,
                pressure=bias["work_weight"],
                source="planner",
                description="不是长工，只是一节课。钱少时会更认真考虑。",
            )
            created.append(opp.to_dict())
        return created

    def create_maintenance_opportunities(
        self,
        date: str,
        state: WorldState,
        asset_needs: list[dict] | None = None,
    ) -> list[dict]:
        created = []
        asset_needs = asset_needs or []
        if asset_needs and state.financial_security > 0.32:
            need = asset_needs[0]
            cost = float(need.get("repair_cost_estimate", 0) or 0)
            if cost <= max(2_000, state.balance * 0.18):
                opp = self.opportunities.create(
                    date,
                    title=f"送修{need.get('name', '重要物品')}",
                    kind="instrument_repair",
                    days_valid=5,
                    cost=cost,
                    fatigue=0.08,
                    desire=min(0.85, 0.35 + float(need.get("urgency", 0.4)) * 0.5),
                    pressure=float(need.get("urgency", 0.4)),
                    source="planner_asset_maintenance",
                    description=(
                        f"{need.get('name', '物品')}状态 {need.get('condition', 0):.2f}，"
                        "继续拖着会让她练习时分心。"
                    ),
                    metadata={
                        "asset_id": need.get("asset_id", ""),
                        "repair_condition_delta": 0.18,
                    },
                )
                created.append(opp.to_dict())
        return created

    def future_calendar_plan(
        self, start_date: str, state: WorldState, days: int = 14
    ) -> list[dict]:
        bias = self.planning_bias(state)
        days = max(3, min(45, int(days)))
        plan = []
        for offset in range(days):
            date = LifeClock.add_days(start_date, offset)
            weekday = offset % 7
            if weekday in (1, 4) and bias["work_weight"] > 0.35:
                plan.append(
                    {
                        "date": date,
                        "name": "短时自由工作窗口",
                        "type": "v3_work_window",
                        "description": "只考虑临时授课、替班指挥、谱面整理这类可拒绝的短工作。",
                        "context": {
                            "source": "life_core_planner",
                            "mode": bias["mode"],
                        },
                    }
                )
            elif weekday == 5 and bias["travel_weight"] > 0.35:
                plan.append(
                    {
                        "date": date,
                        "name": "演出/邻城旅行候选",
                        "type": "v3_comfort_plan",
                        "description": "如果那天真的想去，可以看票和车程；不强制执行。",
                        "context": {
                            "source": "life_core_planner",
                            "mode": bias["mode"],
                        },
                    }
                )
            elif weekday == 6:
                plan.append(
                    {
                        "date": date,
                        "name": "留白休息",
                        "type": "v3_rest",
                        "description": "不安排固定工作，给练习、读谱、发呆、南溪巷散步和临时改变主意留空间。",
                        "context": {
                            "source": "life_core_planner",
                            "mode": bias["mode"],
                        },
                    }
                )
        return plan

    def context_for_prompt(self, state: WorldState) -> str:
        bias = self.planning_bias(state)
        return (
            f"未来日程倾向：{bias['mode']}。工作权重 {bias['work_weight']:.2f}，"
            f"旅行权重 {bias['travel_weight']:.2f}，舒适消费权重 {bias['comfort_spend_weight']:.2f}。{bias['note']}"
        )
