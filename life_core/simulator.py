"""
Daily life simulator.

The simulator consumes structured world state and produces a LifeSnapshot.  It
does not call LLMs.  Diary generation should use the snapshot as factual input.
"""

from __future__ import annotations

import logging
import random

from .affect import AffectManager
from .assets import AssetManager
from .calendar_events import CalendarEventProvider
from .clock import LifeClock
from .consequences import ConsequenceManager
from .economy import EconomyManager
from .events import EventEngine
from .goals import GoalManager
from .locations import LocationManager
from .market import MarketManager
from .models import LifeSnapshot, MoodState, Opportunity, TimelineBlock, WorldState
from .music import MusicManager
from .npc import NPCManager
from .opportunities import OpportunityManager
from .planner import Planner
from .rag_store import RAGStore
from .seasons import SeasonManager
from .storage import JsonStore, stable_id
from .weather import WeatherManager
from .work import WorkManager
from ..plugin_settings import get_path


class DailySimulator:
    def __init__(
        self,
        store: JsonStore,
        economy: EconomyManager,
        market: MarketManager,
        goals: GoalManager,
        assets: AssetManager,
        npcs: NPCManager,
        opportunities: OpportunityManager,
        consequences: ConsequenceManager,
        affect: AffectManager,
        planner: Planner,
        event_engine: EventEngine,
        rag: RAGStore,
        work: WorkManager,
        seasons: SeasonManager | None = None,
        weather: WeatherManager | None = None,
        calendar: CalendarEventProvider | None = None,
        music: MusicManager | None = None,
        calendar_mgr: Any = None,
    ):
        self.store = store
        self.economy = economy
        self.market = market
        self.goals = goals
        self.assets = assets
        self.npcs = npcs
        self.opportunities = opportunities
        self.consequences = consequences
        self.affect = affect
        self.planner = planner
        self.event_engine = event_engine
        self.rag = rag
        self.work = work
        self.seasons = seasons or SeasonManager()
        self.weather = weather or WeatherManager()
        self.calendar = calendar or CalendarEventProvider()
        self.music = music or MusicManager(store)
        self.calendar_mgr = calendar_mgr
        self.clock = LifeClock()

    def _runtime_enabled(self, path: str, default: bool = True) -> bool:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        return bool(get_path(runtime, path, default))

    def _schedule_time(self, key: str, fallback: str) -> str:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        value = runtime.get("schedule", {}).get(key, fallback)
        if isinstance(value, str) and len(value) == 5 and ":" in value:
            return value
        return fallback

    def run(self, date: str | None = None, force: bool = False) -> LifeSnapshot:
        date = date or self.clock.today()
        existing = self.store.read_json("daily_snapshots", f"{date}.json", default=None)
        if existing and not force:
            snapshot = LifeSnapshot.from_dict(existing)
            if not snapshot.affect_context:
                snapshot.affect_context = self.affect.ensure_from_snapshot(snapshot)
                self.store.write_json(
                    "daily_snapshots", f"{date}.json", data=snapshot.to_dict()
                )
            return snapshot

        state = self.economy.load_state()
        rng = random.Random(stable_id("daily", date, state.balance, state.work_fatigue))
        self.economy.apply_daily_baseline(date)
        state = self.economy.load_state()
        state.flags["goal_pressure"] = self.goals.goal_pressure(state)
        self.economy.save_state(state)

        events = []
        if self._runtime_enabled("simulation.enable_daily_random_events", True):
            events = self.event_engine.roll_daily_events(date, state)
        state = self.economy.load_state()
        if self.work.should_rest(state):
            events.append(
                {
                    "id": stable_id(date, "rest_guard"),
                    "kind": "rest_guard",
                    "description": "疲劳保护触发：今天减少新增工作，保留恢复和自由时间。",
                }
            )

        decision = None
        accepted = None
        if self._runtime_enabled("simulation.enable_auto_opportunity_choice", True):
            decision = self._auto_decide_opportunity(date, state, rng)
        if decision:
            events.append(
                {
                    "id": decision.get("id"),
                    "kind": f"{decision.get('action')}_opportunity",
                    "description": decision.get("description", ""),
                    "opportunity_id": decision.get("opportunity", {}).get("id", ""),
                }
            )
            if decision.get("action") == "accepted":
                accepted = decision.get("opportunity")
            state = self.economy.load_state()

        economy_context = self.economy.context_for_prompt(date)
        focus_goals = [goal.to_dict() for goal in self.goals.focus_goals(state)]
        active_opps = [
            opp.to_dict() for opp in self.opportunities.ranked_for_state(state, date)
        ]
        npc_impacts = [
            npc.to_dict()
            for npc in self.npcs.related(
                ["work", "goal", "daily", "village", "city"], limit=5
            )
        ]
        money_changes = [x.to_dict() for x in self.economy.ledger_for_date(date)]
        timeline = self._build_timeline(date, state, accepted, rng)
        # NPC双向影响：扫描时间线中提到的NPC并记录互动
        _log = logging.getLogger(__name__)
        npcs_list = self.npcs.npcs()
        npc_name_to_id = {n.name: n.id for n in npcs_list if n.name}
        for block in timeline:
            text = f"{block.activity} {block.location}"
            for name, nid in npc_name_to_id.items():
                if name in text or nid in text:
                    try:
                        self.npcs._record_interaction(
                            nid, date, "mention", 0.005, 0.002
                        )
                    except Exception:
                        _log.debug(
                            f"Failed to record NPC interaction for {nid} on {date}"
                        )
        # Track NPC mentions for cross-narrative injection
        npc_mentions = []
        for name, nid in npc_name_to_id.items():
            for block in timeline:
                text = f"{block.activity} {block.location}"
                if name in text or nid in text:
                    if nid not in npc_mentions:
                        npc_mentions.append(nid)
        active_consequences = self.consequences.active(date)
        affect_context = self.affect.update_from_inputs(
            date=date,
            world_state=state,
            timeline=timeline,
            events=events,
            money_changes=money_changes,
            focus_goals=focus_goals,
            active_opps=active_opps,
            npc_impacts=npc_impacts,
            consequences=active_consequences,
        )
        try:
            music_affect = self.music.daily_affect_from_music(date)
            if music_affect:
                affect_context = affect_context or {}
                for k, v in music_affect.items():
                    affect_context[f"music_{k}"] = (
                        affect_context.get(f"music_{k}", 0) + v * 0.15
                    )
        except Exception:
            pass
        mood_state = self._derive_mood(
            state=state,
            timeline=timeline,
            date=date,
            events=events,
            money_changes=money_changes,
            focus_goals=focus_goals,
            active_opps=active_opps,
            npc_impacts=npc_impacts,
            affect_context=affect_context,
            active_consequences=active_consequences,
        )
        rag_context = self._rag_refs_for_snapshot(date, focus_goals, npc_impacts)

        snapshot = LifeSnapshot(
            date=date,
            world_state=state,
            timeline=timeline,
            mood_state=mood_state,
            affect_context=affect_context,
            economy_context=economy_context,
            events=events,
            money_changes=money_changes,
            goals_in_focus=focus_goals,
            npc_impacts=npc_impacts,
            opportunities=active_opps,
            diary_seeds=self._diary_seeds(date, state, timeline, events),
            rag_refs=rag_context,
            npc_mentions_today=npc_mentions,
        )
        self.store.write_json(
            "daily_snapshots", f"{date}.json", data=snapshot.to_dict()
        )
        state.last_daily_simulation = date
        self.economy.save_state(state)
        self.latest_snapshot = snapshot
        return snapshot

    def _auto_decide_opportunity(
        self, date: str, state: WorldState, rng: random.Random
    ) -> dict | None:
        ranked = self.opportunities.ranked_for_state(state, date, limit=3)
        if not ranked:
            return None
        top = ranked[0]

        accept_score = top.desire * 0.42 + top.pressure * 0.35
        if top.income and state.financial_security < 0.45:
            accept_score += 0.25
        if top.cost and state.spending_temperature > 0.6:
            accept_score += 0.18
        if state.work_fatigue > 0.75 and top.fatigue > 0.2:
            accept_score -= 0.32
        if self.work.should_rest(state) and top.income and top.fatigue > 0.08:
            accept_score -= 0.38
        if top.fatigue > 0.45:
            accept_score -= 0.35

        decline_score = 0.08
        if state.work_fatigue > 0.62 and top.fatigue > 0.16:
            decline_score += 0.32
        if self.work.should_rest(state) and top.fatigue > 0.08:
            decline_score += 0.34
        if top.cost and state.financial_security < 0.38 and top.desire < 0.75:
            decline_score += 0.26
        if top.desire < 0.32 and top.pressure < 0.35:
            decline_score += 0.22
        if top.fatigue > 0.45:
            decline_score += 0.35

        accept_probability = max(0.0, min(0.9, accept_score))
        decline_probability = max(0.0, min(0.75, decline_score))
        roll = rng.random()

        if roll < accept_probability:
            return self._accept_opportunity_choice(
                date, top, reason=self._accept_reason(top, state)
            )
        if roll > 1.0 - decline_probability:
            return self._decline_opportunity_choice(
                date, top, reason=self._decline_reason(top, state)
            )
        return self._defer_opportunity_choice(
            date, top, reason=self._defer_reason(top, state)
        )

    def _accept_opportunity_choice(
        self, date: str, opportunity: Opportunity, reason: str
    ) -> dict | None:
        accepted = self.opportunities.accept(
            date, opportunity.id, note=f"daily_simulator_auto_choice: {reason}"
        )
        if not accepted:
            return None

        ledger_entries = []
        if accepted.income:
            entry, created = self.economy.add_ledger_entry(
                date=date,
                entry_type="income",
                category=self._opportunity_income_category(accepted.kind),
                amount=accepted.income,
                source="accepted_opportunity",
                description=accepted.title,
                entry_id=f"{date}_{accepted.id}_income",
                metadata={"opportunity_id": accepted.id, "auto_choice": True},
            )
            if created:
                ledger_entries.append(entry.to_dict())
        if accepted.cost:
            entry, created = self.economy.add_ledger_entry(
                date=date,
                entry_type="expense",
                category=accepted.kind or "opportunity",
                amount=-accepted.cost,
                source="accepted_opportunity",
                description=accepted.title,
                entry_id=f"{date}_{accepted.id}_expense",
                metadata={"opportunity_id": accepted.id, "auto_choice": True},
            )
            if created:
                ledger_entries.append(entry.to_dict())

        repaired_asset = None
        if accepted.metadata.get("asset_id") and accepted.cost:
            repaired_asset = self.assets.repair(
                date=date,
                asset_id=accepted.metadata["asset_id"],
                amount=float(accepted.metadata.get("repair_condition_delta", 0.15)),
                cost=accepted.cost,
                reason=f"自动接受机会：{accepted.title}",
            )

        state = self.economy.load_state()
        if accepted.kind == "rest" or accepted.fatigue < 0:
            state = self.work.recover(state, abs(accepted.fatigue) or 0.12)
            self.economy.save_state(state)
        elif accepted.fatigue:
            state = self.work.apply_work_fatigue(
                state,
                accepted.fatigue,
                date=date,
                source=accepted.title,
            )
            self.economy.save_state(state)

        consequence_text = self._accepted_opportunity_consequence(accepted.to_dict())
        consequence = self.consequences.add(
            date=date,
            kind="accepted_opportunity",
            intensity=max(
                0.25,
                min(
                    0.75,
                    accepted.desire * 0.35
                    + accepted.pressure * 0.3
                    + accepted.fatigue * 0.4,
                ),
            ),
            text=consequence_text,
            days=2,
            tags=["opportunity", "auto_choice", accepted.kind],
        )
        memory = self.rag.add_entry(
            date=date,
            kind="opportunity_choice",
            title=f"接受机会：{accepted.title}",
            text=f"{accepted.description} 选择结果：接受。理由：{reason}",
            tags=["opportunity", "choice", "accepted", "auto_choice", accepted.kind],
            refs={"opportunity_id": accepted.id},
            importance=max(
                0.45, min(0.85, 0.5 + accepted.desire * 0.2 + accepted.pressure * 0.15)
            ),
        )
        # NPC双向影响：更新相关NPC状态
        npc_id = accepted.metadata.get("npc_id") or (
            accepted.metadata.get("refs") or {}
        ).get("npc_id")
        if npc_id:
            try:
                interaction_type = (
                    "work"
                    if accepted.kind in ("work", "teaching", "freelance")
                    else "social"
                    if accepted.kind in ("social", "food", "event", "rest")
                    else "goal"
                )
                self.npcs.update_npc_after_interaction(
                    npc_id, date, interaction_type, accepted.title
                )
            except Exception as e:
                import logging

                logging.getLogger(__name__).warning(
                    f"NPC interaction update failed: {e}"
                )
        decision = {
            "id": stable_id("opportunity_decision", date, accepted.id, "accepted"),
            "action": "accepted",
            "reason": reason,
            "description": f"弗洛洛主动接受了「{accepted.title}」。{reason}",
            "opportunity": accepted.to_dict(),
            "ledger_entries": ledger_entries,
            "consequence": consequence_text,
            "consequence_record": consequence.to_dict(),
            "rag_entry": memory.id,
            "repaired_asset": repaired_asset.to_dict() if repaired_asset else None,
        }
        self._append_opportunity_decision_history(date, decision)
        return decision

    def _decline_opportunity_choice(
        self, date: str, opportunity: Opportunity, reason: str
    ) -> dict | None:
        declined = self.opportunities.decline(
            date, opportunity.id, note=f"daily_simulator_auto_choice: {reason}"
        )
        if not declined:
            return None
        consequence_text = f"她把「{declined.title}」放下了。不是不能做，只是今天不想被它牵走。{reason}"
        consequence = self.consequences.add(
            date=date,
            kind="declined_opportunity",
            intensity=max(
                0.18, min(0.55, declined.pressure * 0.35 + declined.desire * 0.2)
            ),
            text=consequence_text,
            days=1,
            tags=["opportunity", "auto_choice", "declined", declined.kind],
        )
        memory = self.rag.add_entry(
            date=date,
            kind="opportunity_choice",
            title=f"放弃机会：{declined.title}",
            text=f"{declined.description} 选择结果：放弃。理由：{reason}",
            tags=["opportunity", "choice", "declined", "auto_choice", declined.kind],
            refs={"opportunity_id": declined.id},
            importance=max(0.35, min(0.75, 0.42 + declined.pressure * 0.2)),
        )
        decision = {
            "id": stable_id("opportunity_decision", date, declined.id, "declined"),
            "action": "declined",
            "reason": reason,
            "description": f"弗洛洛主动放弃了「{declined.title}」。{reason}",
            "opportunity": declined.to_dict(),
            "ledger_entries": [],
            "consequence": consequence_text,
            "consequence_record": consequence.to_dict(),
            "rag_entry": memory.id,
            "repaired_asset": None,
        }
        self._append_opportunity_decision_history(date, decision)
        return decision

    def _defer_opportunity_choice(
        self, date: str, opportunity: Opportunity, reason: str
    ) -> dict:
        consequence_text = f"她暂时没有决定「{opportunity.title}」。{reason}"
        consequence = self.consequences.add(
            date=date,
            kind="deferred_opportunity",
            intensity=max(
                0.12, min(0.42, opportunity.pressure * 0.25 + opportunity.desire * 0.18)
            ),
            text=consequence_text,
            days=1,
            tags=["opportunity", "auto_choice", "deferred", opportunity.kind],
        )
        memory = self.rag.add_entry(
            date=date,
            kind="opportunity_choice",
            title=f"暂时搁置机会：{opportunity.title}",
            text=f"{opportunity.description} 选择结果：暂时搁置。理由：{reason}",
            tags=["opportunity", "choice", "deferred", "auto_choice", opportunity.kind],
            refs={"opportunity_id": opportunity.id},
            importance=max(
                0.25,
                min(
                    0.62, 0.34 + opportunity.pressure * 0.18 + opportunity.desire * 0.12
                ),
            ),
            entry_id=stable_id("opportunity_deferred", date, opportunity.id),
        )
        decision = {
            "id": stable_id("opportunity_decision", date, opportunity.id, "deferred"),
            "action": "deferred",
            "reason": reason,
            "description": f"弗洛洛暂时搁置了「{opportunity.title}」。{reason}",
            "opportunity": opportunity.to_dict(),
            "ledger_entries": [],
            "consequence": consequence_text,
            "consequence_record": consequence.to_dict(),
            "rag_entry": memory.id,
            "repaired_asset": None,
        }
        self._append_opportunity_decision_history(date, decision)
        return decision

    def _append_opportunity_decision_history(self, date: str, decision: dict) -> None:
        history = self.store.read_json("world_history.json", default=[])
        if not isinstance(history, list):
            history = []
        row_id = decision.get("id") or stable_id(
            "opportunity_decision",
            date,
            decision.get("action", ""),
            decision.get("opportunity", {}).get("id", ""),
        )
        if any(isinstance(row, dict) and row.get("id") == row_id for row in history):
            return
        applied = {
            "opportunity_decisions": [
                {
                    "id": row_id,
                    "date": date,
                    "action": decision.get("action", ""),
                    "reason": decision.get("reason", ""),
                    "description": decision.get("description", ""),
                    "opportunity": decision.get("opportunity", {}),
                }
            ],
            "ledger_entries": decision.get("ledger_entries", []),
            "consequences": [decision.get("consequence_record")]
            if decision.get("consequence_record")
            else [],
            "rag_entries": [decision.get("rag_entry")]
            if decision.get("rag_entry")
            else [],
        }
        if decision.get("repaired_asset"):
            applied["asset_updates"] = [decision["repaired_asset"]]
        history.append(
            {
                "id": row_id,
                "date": date,
                "changes": {
                    "opportunity_decision": {
                        "action": decision.get("action", ""),
                        "reason": decision.get("reason", ""),
                        "opportunity_id": decision.get("opportunity", {}).get("id", ""),
                        "title": decision.get("opportunity", {}).get("title", ""),
                    },
                    "id": row_id,
                    "date": date,
                },
                "applied": applied,
            }
        )
        self.store.write_json("world_history.json", data=history[-365:])

    def _opportunity_income_category(self, kind: str) -> str:
        if kind in {
            "commission",
            "conducting",
            "freelance",
            "performance",
            "recording",
            "salon",
            "sheet_music",
            "teaching",
            "work",
        }:
            return "work"
        return kind or "opportunity"

    def _accept_reason(self, opportunity: Opportunity, state: WorldState) -> str:
        if opportunity.income and state.financial_security < 0.45:
            return "余额让她有点在意，这个安排短、能结束，也不会把她绑成长工。"
        if opportunity.cost and state.spending_temperature > 0.6:
            return "今天她允许自己把钱花在真正想要的生活上。"
        if opportunity.kind == "rest" or opportunity.fatigue < 0:
            return "她判断休息本身就是今天最有价值的安排。"
        if opportunity.pressure > 0.55:
            return "这件事对关系或后续安排有压力，她决定先接住一次。"
        return "她确实想去做，而且这件事还在她能自由退出的范围里。"

    def _decline_reason(self, opportunity: Opportunity, state: WorldState) -> str:
        if opportunity.fatigue > 0.45:
            return "它太像会吞掉一整天的工作，和她需要空闲时间思考的生活相冲突。"
        if self.work.should_rest(state) and opportunity.fatigue > 0.08:
            return "疲劳已经在提醒她停一下，今天不适合再往日程里塞工作。"
        if opportunity.cost and state.financial_security < 0.38:
            return "钱还没有松到可以轻松答应，她不想让后面的日程变重。"
        if opportunity.desire < 0.32 and opportunity.pressure < 0.35:
            return "她没有那么想要，也没有非做不可的理由。"
        return "她想把今天留给更自由的安排。"

    def _defer_reason(self, opportunity: Opportunity, state: WorldState) -> str:
        if opportunity.expires_at:
            return f"截止到 {opportunity.expires_at}，她还可以再想一晚。"
        if opportunity.cost and state.financial_security < 0.5:
            return "她想先看一眼后面的支出，再决定要不要花这笔钱。"
        if opportunity.income and state.work_fatigue > 0.5:
            return "钱有吸引力，但她还不想立刻答应新的工作。"
        return "它还没有强到必须马上回答，她把页面先留着。"

    def _accepted_opportunity_consequence(self, opportunity: dict) -> str:
        title = opportunity.get("title", "这个机会")
        income = float(opportunity.get("income", 0) or 0)
        cost = float(opportunity.get("cost", 0) or 0)
        fatigue = float(opportunity.get("fatigue", 0) or 0)
        if income and fatigue > 0.25:
            return f"她接下了「{title}」。钱会到账，但肩颈和耳朵大概会替她记住这件事。"
        if income:
            return f"她接下了「{title}」。这不是长工，只是一段可以完成、也可以结束的自由安排。"
        if cost:
            return (
                f"她安排了「{title}」。钱少了一些，但这件事确实让今天更像自己的生活。"
            )
        return f"她接受了「{title}」，把它放进了今天的生活里。"

    def _build_timeline(
        self, date: str, state: WorldState, accepted: dict | None, rng: random.Random
    ) -> list[TimelineBlock]:
        # 日程覆盖：有 schedule 的日子跳过日常琐事生成
        if self.calendar_mgr:
            try:
                active_sch = self.calendar_mgr.get_active_schedule(date)
                if active_sch:
                    return self._build_schedule_timeline(date, active_sch, state, rng)
            except Exception:
                pass

        band = self.economy.wealth_band(state.balance)
        home = "南溪巷大宅院"
        city_studio = "城里二十三楼小寝室"
        weather = self.weather.roll_weather(date)
        season = self.seasons.season_for_date(date)
        is_weekend = self.calendar.is_weekend(date)
        holiday = self.calendar.holiday_for_date(date)
        weather_affects_outdoor = self.weather.affects_outdoor(weather)
        goals = self.goals.focus_goals(state)
        fatigue = state.work_fatigue
        financial_secure = state.financial_security > 0.45

        blocks: list[TimelineBlock] = []

        # --- Waking block (always present) ---
        cfg_wake = self._schedule_time("wake", "08:20")
        wake_hour = int(cfg_wake[:2])
        wake_min = cfg_wake[3:]
        if is_weekend:
            wake_min_int = int(wake_min) + 25
            if wake_min_int >= 60:
                wake_hour += 1
                wake_min_int -= 60
            wake_time = f"{wake_hour:02d}:{wake_min_int:02d}"
        else:
            wake_time = cfg_wake
        wake_activity = "醒来后煮茶"
        if financial_secure and state.spending_temperature > 0.65:
            wake_activity = "醒来后刷了刷手机，看到一场演奏会信息，顺手看了车票"
        elif not financial_secure or state.financial_security < 0.35:
            wake_activity = "醒来后先看余额和未结算费用，沉默了一会儿才烧水"
        else:
            wake_activity = "醒来后烧水泡茶，翻了翻手机消息"

        if holiday:
            wake_activity += f"。想起今天是{holiday['name']}"
        elif is_weekend:
            wake_activity += "。周末不用赶什么，可以慢一点"

        wake_mood = "慵懒" if is_weekend else "清醒"
        blocks.append(
            TimelineBlock(
                wake_time,
                f"{int(wake_time[:2]) + 1}:{wake_time[3:]}",
                wake_activity,
                home,
                wake_mood,
            )
        )

        # --- Morning practice (most days) ---
        if not weather_affects_outdoor or rng.random() < 0.6:
            practice_music = self.music.daily_practice_segment(date)
            practice_location = rng.choice(["南溪巷大宅院", "城南琴房"])
            morning_start = self._schedule_time("morning_start", "09:00")
            morning_end = f"{int(morning_start[:2]) + 2}:{morning_start[3:]}"
            practice_location = rng.choice(["南溪巷大宅院", "城南琴房"])
            blocks.append(
                TimelineBlock(
                    morning_start,
                    morning_end,
                    practice_music,
                    practice_location,
                    "专注",
                )
            )
            self.music.add_practice_note(date)

        # --- Midday meal (always present) ---
        noon_meal = {
            "贫穷": "简单吃了碗面对付过去",
            "紧张": "煮了面，顺手记了一下今天还要花的钱",
            "谨慎": "普通午饭，没有加甜点",
            "正常": "好好做了顿饭，三菜一汤慢慢吃完",
            "宽裕": "午后去澄桥商场喝了热茶，逛了一圈没有特别想买的",
            "富有": "和泉约了餐厅，点菜时没有犹豫太久",
        }.get(band, "普通午饭")

        if is_weekend and band not in ("贫穷", "紧张"):
            noon_meal = "和邻居们一起在晒谷坪吃了顿随便的午饭"
        elif holiday and holiday["kind"] in ("holiday", "traditional"):
            noon_meal = f"因为是{holiday['name']}，午饭比平时多花了一点心思"
        else:
            food_choice = self._food_for_mood(date, state, rng)
            if food_choice:
                noon_meal = food_choice.get("desc", noon_meal)

        meal_location = (
            "南溪巷大宅院"
            if any(x in noon_meal for x in ["煮", "做", "自己", "下"])
            else "附近小店"
        )
        if "晒谷坪" in noon_meal:
            meal_location = "晒谷坪长桌"
        elif "林姨" in noon_meal:
            meal_location = "南溪巷"
        noon_time = self._schedule_time("noon", "12:00")
        noon_hour = int(noon_time[:2])
        noon_min = int(noon_time[3:]) + 50
        if noon_min >= 60:
            noon_hour += 1
            noon_min -= 60
        noon_end = f"{noon_hour}:{noon_min:02d}"
        blocks.append(
            TimelineBlock(noon_time, noon_end, noon_meal, meal_location, "生活感")
        )

        # --- Afternoon (variable length 1-3 blocks) ---
        afternoon_time = self._schedule_time("afternoon", "14:00")
        afternoon_blocks: list[TimelineBlock] = []
        is_rest_day = self.work.should_rest(state) or (
            accepted and accepted.get("kind") == "rest"
        )

        if is_rest_day:
            afternoon_blocks.append(
                TimelineBlock(
                    afternoon_time,
                    "15:30",
                    "没有给自己加工作，把下午留给休息",
                    home,
                    "放松",
                )
            )
            afternoon_blocks.append(
                TimelineBlock(
                    "15:30",
                    "17:00",
                    rng.choice(
                        [
                            "去荷塘边坐了一会儿",
                            "在院子里看书，看了一半打了瞌睡",
                            "慢慢整理旧谱，顺手擦了擦琴",
                            "沿着南溪巷走了一圈，和遇见的邻居说了几句话",
                        ]
                    ),
                    rng.choice(["小荷塘", home, "南溪巷"]),
                    "平静",
                )
            )
        elif accepted:
            title = accepted.get("title", "")
            work_loc = self._location_for_kind(accepted.get("kind", ""))
            if accepted.get("income"):
                afternoon_blocks.append(
                    TimelineBlock(
                        afternoon_time, "15:00", f"准备{title}", work_loc, "专注"
                    )
                )
                afternoon_blocks.append(
                    TimelineBlock(
                        "15:00",
                        "17:30",
                        f"完成{title}。{self._accepted_opportunity_consequence(accepted)}",
                        work_loc,
                        "专注",
                    )
                )
            else:
                afternoon_blocks.append(
                    TimelineBlock(afternoon_time, "16:30", title, work_loc, "微暖")
                )
        elif fatigue > 0.55:
            afternoon_blocks.append(
                TimelineBlock(
                    afternoon_time,
                    "17:00",
                    "疲劳感还没散，下午没有安排新的事，只做了些不用动脑的零碎活",
                    home,
                    "疲惫",
                )
            )
        else:
            bias = self.planner.planning_bias(state)
            work_bias = bias.get("work_weight", 0.3)
            if rng.random() < work_bias * 0.6:
                afternoon_blocks.append(
                    TimelineBlock(
                        afternoon_time,
                        "15:30",
                        "问了城南琴房今天是否还缺一节课，确认自己可以拒绝",
                        "城南琴房",
                        "专注",
                    )
                )
            elif state.spending_temperature > 0.6 and rng.random() < 0.4:
                afternoon_blocks.append(
                    TimelineBlock(
                        afternoon_time,
                        "15:30",
                        "去了段宏的旧琴坊，看了那把红木小提琴，但没有说要买",
                        "段宏的旧琴坊",
                        "渴望",
                    )
                )
            else:
                loc = rng.choice(["南溪小田地", "小荷塘", "后山小林"])
                act = rng.choice(
                    [
                        "沿着南溪巷走了一圈，和谢老头说了几句话",
                        "在荷塘边发了会儿呆，想起了什么又没想起来",
                        "去后山小林走了一趟，空气比巷子里凉",
                    ]
                )
                afternoon_blocks.append(
                    TimelineBlock(afternoon_time, "15:30", act, loc, "平静")
                )

            # Second afternoon block if not too tired
            if not self.work.should_rest(state) and rng.random() < 0.45:
                if goals:
                    afternoon_blocks.append(
                        TimelineBlock(
                            "16:00",
                            "17:00",
                            f"又想起{goals[0].name}的事，打开页面看了看又关掉",
                            home,
                            "犹豫",
                        )
                    )
                else:
                    afternoon_blocks.append(
                        TimelineBlock(
                            "16:00",
                            "17:00",
                            "翻了一会儿旧谱，练习了一段不太熟的曲子",
                            home,
                            "平静",
                        )
                    )

        blocks.extend(afternoon_blocks)

        # --- Late afternoon / dusk (if there's space) ---
        if rng.random() < 0.3:
            dusk = f"傍晚，{self.weather.activity_hint(date)}"
            blocks.append(TimelineBlock("17:30", "18:10", dusk, home, "平静"))

        # --- Evening (always present) ---
        evening_activity = "回到大宅院，翻了翻明天的日程，泡了杯茶"
        evening_location = home
        evening_mood = "余韵"
        if goals and not is_rest_day:
            evening_activity = "夜里又打开目标物的页面，看了几秒就关掉"
        if accepted and accepted.get("income"):
            evening_activity = "下课或演出后肩颈有点沉，但钱到账的声音很轻"
            evening_location = city_studio if rng.random() < 0.35 else home
            evening_mood = "满足"
        elif weather == "暴雨":
            evening_activity = "雨太大了，没有出门，在屋里听了一晚雨声"
        elif rng.random() < 0.25:
            evening_activity = "下班太晚，懒得赶回南溪巷，就在二十三楼小寝室过夜，看楼下夜市和酒吧街亮到很晚"
            evening_location = city_studio
            evening_mood = "怀念"
        elif rng.random() < 0.25:
            evening_activity = "晒谷坪长桌边有人喊她吃点东西，邻居们又开始拿她和泉打趣"
            evening_location = "晒谷坪长桌"
            evening_mood = "微暖"

        evening_start = self._schedule_time("evening", "18:30")
        night_time = self._schedule_time("night", "22:30")
        blocks.append(
            TimelineBlock(
                evening_start,
                night_time,
                evening_activity,
                evening_location,
                evening_mood,
            )
        )

        return blocks

    def _build_schedule_timeline(
        self, date: str, schedule: dict, state: WorldState, rng: random.Random
    ) -> list:
        """日程覆盖模式：只生成日程相关的时间线，不生成本地日常琐事。"""
        blocks = []
        loc = schedule.get("location_override") or "外地"
        name = schedule.get("name", "日程")
        desc = schedule.get("description", "日程中")
        mood = schedule.get("mood", "专注")
        phase = schedule.get("phase_label") or schedule.get("phase") or ""
        blocks.append(TimelineBlock("08:00", "12:00", desc, loc, mood))
        if phase:
            blocks.append(
                TimelineBlock("14:00", "18:00", f"继续「{name}」——{phase}", loc, "平静")
            )
        else:
            blocks.append(
                TimelineBlock("14:00", "18:00", f"继续「{name}」", loc, "平静")
            )
        blocks.append(
            TimelineBlock("20:00", "22:00", f"「{name}」的又一天结束了", loc, "平静")
        )
        return blocks

    def _food_for_mood(
        self, date: str, state: WorldState, rng: random.Random
    ) -> dict | None:
        """Pick a food template matching current weather and wealth band."""
        try:
            templates = self.store.read_json("food", "templates.json", default=[])
            if not templates:
                return None
            weather = self.weather.roll_weather(date)
            season = self.seasons.season_for_date(date)
            band = self.economy.wealth_band(state.balance) if state else "正常"
            candidates = [
                f
                for f in templates
                if (f.get("weather", []) == [] or weather in f.get("weather", []))
                and (f.get("season", "") == "" or f.get("season", "") == season)
            ]
            if band in ("贫穷", "紧张"):
                candidates = [f for f in candidates if f.get("cost", 100) <= 30]
            elif band in ("谨慎", "正常"):
                candidates = [f for f in candidates if f.get("cost", 100) <= 50]
            if not candidates:
                candidates = [f for f in templates]
            return rng.choice(candidates) if candidates else None
        except Exception:
            return None

    def _location_for_kind(self, kind: str) -> str:
        if kind == "teaching":
            return "城南琴房"
        if kind == "conducting":
            return "城东小音乐厅"
        if kind in {"performance", "salon"}:
            return "澄桥剧院商场"
        if kind in {"comfort_meal", "comfort_plan"}:
            return "澄桥剧院商场"
        if kind == "concert_trip":
            return "邻城演出路上"
        if kind == "instrument_assist":
            return "段宏的旧琴坊"
        return "南溪巷大宅院"

    def _derive_mood(
        self,
        state: WorldState,
        timeline: list[TimelineBlock],
        date: str,
        events: list[dict] | None = None,
        money_changes: list[dict] | None = None,
        focus_goals: list[dict] | None = None,
        active_opps: list[dict] | None = None,
        npc_impacts: list[dict] | None = None,
        affect_context: dict | None = None,
        active_consequences: list | None = None,
    ) -> MoodState:
        if active_consequences is None:
            consequence = self.consequences.dominant(date)
        else:
            consequence = (
                sorted(active_consequences, key=lambda x: x.intensity, reverse=True)[0]
                if active_consequences
                else None
            )
        band = self.economy.wealth_band(state.balance)
        events = events or []
        money_changes = money_changes or []
        focus_goals = focus_goals or []
        active_opps = active_opps or []
        npc_impacts = npc_impacts or []
        consequence_kind = consequence.kind if consequence else ""
        consequence_tags = set(consequence.tags if consequence else [])
        season_bias = self.seasons.mood_bias(date)
        weather = self.weather.roll_weather(date)
        weather_mood = self.weather.mood_hint(weather)

        has_rest_flag = (
            bool(state.flags.get("rest_priority_until")) or state.work_fatigue > 0.68
        )
        high_fatigue = state.work_fatigue > 0.55
        low_security = state.financial_security < 0.35
        high_spending = state.spending_temperature > 0.65
        has_goals = bool(focus_goals)
        goal_pressure_val = self.goals.goal_pressure(state)
        has_income_opps = any(
            float(opp.get("income", 0) or 0) > 0 for opp in active_opps
        )
        has_big_expense = any(
            float(item.get("amount", 0) or 0) < -500 for item in money_changes
        )
        has_quan = any(item.get("id") == "npc_quan" for item in npc_impacts)
        weather_extreme = weather in ("暴雨", "大风", "闷热")

        # Multiple factors combine to produce richer base mood
        factors = {
            "疲惫": has_rest_flag or high_fatigue,
            "紧绷": low_security or band in ("贫穷", "紧张"),
            "期待": has_income_opps and not high_fatigue,
            "满足": consequence_kind in ("comfort_meal", "expense")
            and state.financial_security > 0.55,
            "焦躁": weather_extreme or (high_spending and low_security),
            "失落": has_big_expense and not has_income_opps,
            "温暖": has_quan or consequence_kind == "friend_afterglow",
            "不安": goal_pressure_val > 0.5 and low_security,
            "怀念": consequence_kind in ("goal_lifecycle",) and season_bias == "低沉",
            # ── 大情绪（正常人情感反应，需要极端条件触发）──
            "兴奋": has_quan
            and consequence_kind == "performance_success"
            and state.energy > 0.5,
            "开心": (has_quan or consequence_kind == "friend_afterglow")
            and state.financial_security > 0.5
            and state.energy > 0.4
            and not high_fatigue,
            "悲伤": consequence_kind == "loss" and not has_income_opps,
            "愤怒": state.work_fatigue > 0.6
            and consequence_kind == "work_pressure"
            and bool(state.flags.get("rejected_recently")),
            "失望": not has_income_opps
            and has_goals
            and goal_pressure_val > 0.4
            and not low_security,
        }

        mood_rng = random.Random(
            stable_id(
                "mood",
                date,
                state.balance,
                state.work_fatigue,
                state.financial_security,
            )
        )

        # Collect all active mood candidates
        active_moods = [k for k, v in factors.items() if v]
        if not active_moods:
            active_moods = ["平静"]

        # Determine dominant base mood
        if has_rest_flag or high_fatigue:
            base = "疲惫"
        elif low_security and has_goals and not has_income_opps:
            base = "焦躁" if state.energy < 0.4 else "不安"
        elif band in ("宽裕", "富有") and consequence_kind not in (
            "student_pressure",
            "work",
        ):
            base = "满足" if has_quan else "微暖"
        elif has_income_opps and not high_fatigue and not low_security:
            base = "期待" if mood_rng.random() < 0.5 else "微暖"
        elif has_big_expense:
            base = "失落" if not has_income_opps else "平静"
        elif has_goals and goal_pressure_val > 0.35:
            base = "不安" if low_security else "平静"
        elif consequence_kind == "student_pressure":
            base = "疲惫" if state.work_fatigue > 0.35 else "紧绷"
        # ── 大情绪：正常人的情感反应 ──
        elif (
            consequence_kind == "performance_success"
            and has_quan
            and state.energy > 0.5
        ):
            base = "兴奋"
        elif (
            (has_quan or consequence_kind == "friend_afterglow")
            and state.financial_security > 0.5
            and state.energy > 0.4
            and not high_fatigue
        ):
            base = "开心"
        elif consequence_kind == "loss" and not has_income_opps:
            base = "悲伤"
        elif (
            state.work_fatigue > 0.6
            and consequence_kind == "work_pressure"
            and state.flags.get("rejected_recently")
        ):
            base = "愤怒"
        elif (
            not has_income_opps
            and has_goals
            and goal_pressure_val > 0.4
            and not low_security
        ):
            base = "失望"
        elif band in ("贫穷", "紧张"):
            base = "紧绷"
        elif weather_extreme and state.energy < 0.5:
            base = "焦躁"
        elif "温暖" in active_moods:
            base = "微暖"
        else:
            base = "平静"

        # Add mixed emotion: secondary mood that coexists
        mixed = ""
        mixed_candidates = [m for m in active_moods if m != base]
        if mixed_candidates and mood_rng.random() < 0.3:
            mixed = mood_rng.choice(mixed_candidates)

        surface = timeline[-1].mood_delta if timeline else base
        hidden = ""
        pressure = ""
        if state.flags.get("rest_priority_until") or state.work_fatigue > 0.7:
            hidden = "不想再被任何日程追着走"
            pressure = "疲劳"
        elif state.financial_security < 0.35:
            hidden = "对余额的精确计算"
            pressure = "金钱"
        elif state.work_fatigue > 0.55:
            hidden = "工作后的迟钝"
            pressure = "疲劳"
        elif consequence_kind == "student_pressure":
            hidden = "别人小心翼翼递过来的请求还没有完全落地"
            pressure = "人情"
        elif consequence_kind == "goal_lifecycle" or "goal" in consequence_tags:
            hidden = "那个目标物已经从想看看变成了需要认真计算"
            pressure = "目标"
        elif goal_pressure_val > 0.35:
            hidden = "想买又不肯承认的目标物"
            pressure = "目标"
        elif has_income_opps:
            hidden = "有几个能赚钱的短安排在等回答"
            pressure = "机会"
        elif has_big_expense:
            hidden = "一笔不小的支出还在账单里发亮"
            pressure = "金钱"
        elif weather_extreme and state.energy < 0.6:
            hidden = f"天气太{weather}了，只想安静待着"
            pressure = "天气"

        afterglow = consequence.text if consequence else ""
        affect_context = affect_context or {}
        affect_score = 0.0
        affect_dominant = affect_context.get("dominant", "")
        if affect_context:
            scores = (
                affect_context.get("scores", {})
                if isinstance(affect_context.get("scores"), dict)
                else {}
            )
            affect_score = (
                float(scores.get(affect_dominant, 0.0) or 0.0)
                if affect_dominant
                else 0.0
            )
            if affect_score >= 0.18:
                if not pressure or affect_score >= 0.45:
                    base = affect_context.get("base_mood_hint") or base
                    hidden = affect_context.get("hidden_hint") or hidden
                    pressure = affect_context.get("pressure_hint") or pressure
                if not afterglow:
                    afterglow = affect_context.get("summary", "")

        tone = "回复克制、准确。"
        if base == "疲惫":
            tone = "回复会慢半拍，句子短一点，但不失礼。"
        elif base == "紧绷":
            tone = "回复直接，少绕弯，像在省力。"
        elif base == "微暖":
            tone = "比平时松一点，可能主动多补一句。"
        elif base == "满足":
            tone = "今天过得还行，语气比平时轻一点。"
        elif base == "期待":
            tone = "语气里有一点向上的感觉，但不明显。"
        elif base == "焦躁":
            tone = "句子短，停顿比平时多，像是在忍什么。"
        elif base == "不安":
            tone = "语气有一点紧，但会把话说完。"
        elif base == "失落":
            tone = "比平时安静，话少，但不是冷淡。"
        elif base == "怀念":
            tone = "语气更软，可能提一点旧事，但不要沉迷过去。"
        elif base == "兴奋":
            tone = "比平时话多一点，可能会重复说同一件事，但不至于大喊大叫。"
        elif base == "开心":
            tone = "语气轻快，回复比平时长一点，可以自然地笑。"
        elif base == "悲伤":
            tone = "话很少，不需要解释为什么少。如果对方问，只说嗯没事。"
        elif base == "愤怒":
            tone = "句子短而硬，不会解释为什么生气，语气里没有柔软。"
        elif base == "失望":
            tone = "比平时安静，可以接话但不主动抛话题。"
        if pressure == "人情":
            tone += " 如果聊到帮忙或工作，会先确认边界。"
        elif pressure == "目标":
            tone += " 如果聊到花钱或乐器，会有一点犹豫。"
        elif pressure == "机会":
            tone += " 如果聊到安排，会自然提到还没决定。"
        elif pressure == "金钱":
            tone += " 如果聊到消费，会更谨慎。"
        elif pressure == "天气":
            tone += " 如果聊到出门，会想一想。"
        if affect_context.get("tone_note") and affect_score >= 0.18:
            note = affect_context["tone_note"]
            if note not in tone:
                tone += f" {note}"

        return MoodState(
            base_mood=base,
            surface_mood=surface,
            hidden_mood=hidden,
            dominant_pressure=pressure,
            afterglow=afterglow,
            energy=state.energy,
            tone_guidance=tone,
            private_thought=self._private_thought(
                state=state,
                consequence=consequence,
                focus_goals=focus_goals,
                active_opps=active_opps,
                npc_impacts=npc_impacts,
                money_changes=money_changes,
                affect_context=affect_context,
            ),
        )

    def _private_thought(
        self,
        state: WorldState,
        consequence=None,
        focus_goals: list[dict] | None = None,
        active_opps: list[dict] | None = None,
        npc_impacts: list[dict] | None = None,
        money_changes: list[dict] | None = None,
        affect_context: dict | None = None,
    ) -> str:
        focus_goals = focus_goals or []
        active_opps = active_opps or []
        npc_impacts = npc_impacts or []
        money_changes = money_changes or []
        consequence_kind = consequence.kind if consequence else ""
        consequence_text = consequence.text if consequence else ""
        high_fatigue = state.work_fatigue > 0.55
        low_security = state.financial_security < 0.35
        high_spending = state.spending_temperature > 0.65
        has_goals = bool(focus_goals)
        has_quan = any(item.get("id") == "npc_quan" for item in npc_impacts)

        # ----- Priority chain: most specific to most general -----
        if consequence_kind == "student_pressure":
            return "那句'如果麻烦就算了'还卡在消息里。不是麻烦，是要排得像样。"
        if consequence_kind == "goal_lifecycle" and focus_goals:
            return f"{focus_goals[0].get('name', '那个目标物')}不只是页面了。要算，但不能急。"
        if (
            consequence_kind in {"accepted_opportunity", "deferred_opportunity"}
            and active_opps
        ):
            return f"{active_opps[0].get('title', '那个安排')}还在等一个清楚的回答。"
        if any(float(item.get("amount", 0) or 0) < -500 for item in money_changes):
            return "钱已经花出去了。别反复后悔，后面几顿简单点就好。"
        if has_quan:
            return "泉发来的消息可以晚一点回，但不能一直晾着。"
        if consequence_text:
            return consequence_text[:80]
        if affect_context and affect_context.get("private_echo"):
            return str(affect_context["private_echo"])[:90]

        # ----- Expanded thought pool -----
        if low_security and high_fatigue:
            return "先睡吧。明天的事明天再算。"
        if low_security and has_goals:
            return "想买，但不能买。这两件事同时出现在脑子里的时候最好什么都不要做。"
        if low_security:
            return "先别买。不是不能买，是现在不该买。"
        if high_fatigue and has_goals:
            return "太累了，连想目标物的力气都没有。今晚先放着。"
        if high_fatigue:
            return "今天够本了。剩下的明天再说。"
        if has_goals and state.spending_temperature > 0.6:
            return f"{focus_goals[0].get('name', '那个目标物')}又在脑子里亮了一下。关掉。再打开。"
        if has_goals:
            return (
                f"{focus_goals[0].get('name', '那个目标物')}还在页面里。关掉。再打开。"
            )
        if high_spending:
            return "钱还算安全，所以今天可以让自己舒服一点。"
        if not high_fatigue and not low_security:
            return "今天没有什么必须想的事。这种感觉不常有。"
        return "今天没有必要把一切都解释清楚。"

    def _rag_refs_for_snapshot(
        self, date: str, goals: list[dict], npcs: list[dict]
    ) -> list[str]:
        tags = [
            "daily",
            "direct_impact",
            "work",
            "rejected_opportunity",
            "choice",
            "village",
            "city",
        ]
        refs = {}
        if goals:
            refs["goal_id"] = goals[0].get("id", "")
            tags.extend(["goal", "instrument"])
        if npcs:
            refs["npc_id"] = npcs[0].get("id", "")
            tags.append("npc")
        return self.rag.context_block(
            query=date, tags=tags, refs={k: v for k, v in refs.items() if v}, limit=5
        )

    def _diary_seeds(
        self,
        date: str,
        state: WorldState,
        timeline: list[TimelineBlock],
        events: list[dict],
    ) -> list[str]:
        seeds = [
            self.economy.human_summary(date),
            self.market.context_for_prompt(),
            self.goals.context_for_prompt(state),
            self.assets.context_for_prompt(),
            self.consequences.context_for_prompt(date),
        ]
        # Add music context
        music_block = self.music.context_block(date)
        if music_block:
            seeds.append(music_block)
        practice_note = self.music.daily_practice_segment(date)
        if practice_note:
            seeds.append(practice_note)
        # Add weather and season context
        seeds.append(
            f"天气：{self.weather.roll_weather(date)}。{self.weather.activity_hint(date)}"
        )
        seeds.append(self.seasons.sensory(date))
        # Add calendar context
        if self.calendar.is_weekend(date):
            seeds.append("今天是周末，节奏比平时慢。")
        holiday = self.calendar.holiday_for_date(date)
        if holiday:
            seeds.append(f"今日{holiday['name']}。")
        seeds.extend(block.activity for block in timeline)
        seeds.extend(
            event.get("description", "") for event in events if event.get("description")
        )
        return [seed for seed in seeds if seed]
