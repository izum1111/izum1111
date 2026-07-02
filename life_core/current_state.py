"""
Realtime state inference.

The system derives where Phrolova is, what she is doing, and what mood is on
top of the daily simulation whenever an interaction needs current state.
"""

from __future__ import annotations

from .affect import AffectManager
from .clock import LifeClock
from .consequences import ConsequenceManager
from .economy import EconomyManager
from .goals import GoalManager
from .models import CurrentSnapshot, LifeSnapshot, MoodState, TimelineBlock
from .opportunities import OpportunityManager
from .rag_store import RAGStore
from .storage import JsonStore


class CurrentStateEngine:
    def __init__(
        self,
        store: JsonStore,
        economy: EconomyManager,
        goals: GoalManager,
        opportunities: OpportunityManager,
        consequences: ConsequenceManager,
        affect: AffectManager,
        rag: RAGStore,
        clock: LifeClock | None = None,
    ):
        self.store = store
        self.economy = economy
        self.goals = goals
        self.opportunities = opportunities
        self.consequences = consequences
        self.affect = affect
        self.rag = rag
        self.clock = clock or LifeClock()

    def get(
        self, date: str | None = None, time_str: str | None = None
    ) -> CurrentSnapshot:
        date = date or self.clock.today()
        time_str = time_str or self.clock.current_time_str()
        snapshot_data = self.store.read_json(
            "daily_snapshots", f"{date}.json", default=None
        )
        if snapshot_data:
            life = LifeSnapshot.from_dict(snapshot_data)
            block = self._block_for_time(life.timeline, time_str)
            mood = self._adjust_mood(life.mood_state, block)
        else:
            block = TimelineBlock(
                time_str,
                time_str,
                "没有明确日程，正在让时间自己过去",
                "南溪巷大宅院",
                "平静",
            )
            mood = MoodState()

        state = self.economy.load_state()
        active_goals = [
            goal.to_dict() for goal in self.goals.focus_goals(state, limit=2)
        ]
        active_opps = [
            opp.to_dict()
            for opp in self.opportunities.ranked_for_state(state, date, limit=2)
        ]
        consequences = [x.to_dict() for x in self.consequences.active(date)[:3]]
        affect_context = self.affect.current(date)
        mood = self._apply_live_pressure(
            mood, state, active_goals, active_opps, consequences, affect_context
        )
        rag_context = self.rag.context_block(
            query=f"{block.activity} {block.location}",
            tags=["npc", "goal", "rumor", "item", "village", "city"],
            limit=4,
        )
        current = CurrentSnapshot(
            now=f"{date} {time_str}",
            date=date,
            location=block.location,
            activity=block.activity,
            public_status=self._public_status(block, mood),
            mood_state=mood,
            energy=state.energy,
            financial_pressure=max(0.0, 1.0 - state.financial_security),
            work_fatigue=state.work_fatigue,
            tone_guidance=mood.tone_guidance,
            private_thought=mood.private_thought,
            affect_context=affect_context,
            active_goals=active_goals,
            active_opportunities=active_opps,
            recent_consequences=consequences,
            rag_context=rag_context,
        )
        self.store.write_json("current_snapshot.json", data=current.to_dict())
        return current

    def _block_for_time(
        self, timeline: list[TimelineBlock], time_str: str
    ) -> TimelineBlock:
        cur = LifeClock.time_to_minutes(time_str)
        if not timeline:
            return TimelineBlock(
                time_str, time_str, "没有明确日程", "南溪巷大宅院", "平静"
            )
        for block in timeline:
            start = LifeClock.time_to_minutes(block.start)
            end = LifeClock.time_to_minutes(block.end)
            if start <= cur <= end:
                return block
        before = [b for b in timeline if LifeClock.time_to_minutes(b.end) < cur]
        return before[-1] if before else timeline[0]

    def _adjust_mood(self, mood: MoodState, block: TimelineBlock) -> MoodState:
        current = MoodState.from_dict(mood.to_dict())
        if block.mood_delta:
            current.surface_mood = block.mood_delta
        if block.energy_delta < -0.1:
            current.energy = max(0.0, current.energy + block.energy_delta)
        return current

    def _apply_live_pressure(
        self,
        mood: MoodState,
        state,
        active_goals: list[dict],
        active_opps: list[dict],
        consequences: list[dict],
        affect_context: dict | None = None,
    ) -> MoodState:
        current = MoodState.from_dict(mood.to_dict())
        dominant = consequences[0] if consequences else {}
        kind = dominant.get("kind", "")
        tags = set(dominant.get("tags", []) or [])

        affect_context = affect_context or {}

        if state.work_fatigue > 0.68 or state.flags.get("rest_priority_until"):
            current.base_mood = "疲惫"
            current.hidden_mood = "不想再被任何日程追着走"
            current.dominant_pressure = "疲劳"
            current.tone_guidance = "回复会慢半拍，句子短一点，但不失礼。"
            current.private_thought = "先把今天过完，不要再往里面塞新的工作。"
            return current

        if state.financial_security < 0.35:
            current.base_mood = "紧绷"
            current.hidden_mood = "对余额的精确计算"
            current.dominant_pressure = "金钱"
            current.tone_guidance = (
                "回复直接，少绕弯，像在省力。如果聊到消费，会更谨慎。"
            )
            current.private_thought = "先别买。不是不能买，是现在不该买。"
            return current

        if kind == "student_pressure":
            current.hidden_mood = "别人小心翼翼递过来的请求还没有完全落地"
            current.dominant_pressure = "人情"
            current.afterglow = dominant.get("text", current.afterglow)
            current.tone_guidance = (
                current.tone_guidance + " 如果聊到帮忙或工作，会先确认边界。"
            )
            current.private_thought = (
                "那句“如果麻烦就算了”还卡在消息里。不是麻烦，是要排得像样。"
            )
        elif kind == "goal_lifecycle" or "goal" in tags:
            current.hidden_mood = "那个目标物已经从想看看变成了需要认真计算"
            current.dominant_pressure = "目标"
            current.afterglow = dominant.get("text", current.afterglow)
            current.tone_guidance = (
                current.tone_guidance + " 如果聊到花钱或乐器，会有一点犹豫。"
            )
            if active_goals:
                current.private_thought = f"{active_goals[0].get('name', '那个目标物')}不只是页面了。要算，但不能急。"
        elif active_opps:
            current.hidden_mood = "有几个能赚钱或改变日程的短安排在等回答"
            current.dominant_pressure = "机会"
            current.tone_guidance = (
                current.tone_guidance + " 如果聊到安排，会自然提到还没决定。"
            )
            current.private_thought = (
                f"{active_opps[0].get('title', '那个安排')}还在等一个清楚的回答。"
            )

        current = self._apply_affect_context(current, affect_context)
        return current

    def _apply_affect_context(self, mood: MoodState, affect_context: dict) -> MoodState:
        if not affect_context:
            return mood
        scores = (
            affect_context.get("scores", {})
            if isinstance(affect_context.get("scores"), dict)
            else {}
        )
        dominant = affect_context.get("dominant", "")
        strength = float(scores.get(dominant, 0.0) or 0.0) if dominant else 0.0
        if strength < 0.18:
            return mood

        current = MoodState.from_dict(mood.to_dict())
        if not current.dominant_pressure or strength >= 0.45:
            current.base_mood = (
                affect_context.get("base_mood_hint") or current.base_mood
            )
            current.hidden_mood = (
                affect_context.get("hidden_hint") or current.hidden_mood
            )
            current.dominant_pressure = (
                affect_context.get("pressure_hint") or current.dominant_pressure
            )
        if not current.afterglow:
            current.afterglow = affect_context.get("summary", current.afterglow)
        note = affect_context.get("tone_note", "")
        if note and note not in current.tone_guidance:
            current.tone_guidance = f"{current.tone_guidance} {note}".strip()
        if not current.private_thought and affect_context.get("private_echo"):
            current.private_thought = str(affect_context["private_echo"])[:90]
        return current

    def compose_mood(self, current: CurrentSnapshot) -> str:
        """把已推导的心情字段编织成一句人话，不含时间/活动/能量等独立维度。"""
        m = current.mood_state
        parts = [m.base_mood]
        if m.surface_mood and m.surface_mood != m.base_mood:
            parts.append(f"此刻{m.surface_mood}")
        if m.hidden_mood:
            parts.append(f"底下{m.hidden_mood}")
        if m.afterglow:
            parts.append(m.afterglow)
        return "，".join(parts) + "。"

    def _public_status(self, block: TimelineBlock, mood: MoodState) -> str:
        if (
            "课" in block.activity
            or "琴房" in block.location
            or "小学" in block.location
        ):
            return "弗洛洛 | 授课中"
        if (
            "音乐厅" in block.location
            or "演出" in block.activity
            or "剧院" in block.location
        ):
            return "弗洛洛 | 演出相关"
        if (
            mood.base_mood == "疲惫"
            or "休息" in block.activity
            or "留白" in block.activity
        ):
            return "弗洛洛 | 休整中"
        if "旧琴坊" in block.location:
            return "弗洛洛 | 看琴"
        if "小寝室" in block.location:
            return "弗洛洛 | 城里过夜"
        if (
            "荷塘" in block.location
            or "田地" in block.location
            or "后山" in block.location
        ):
            return "弗洛洛 | 散步"
        return "弗洛洛"
