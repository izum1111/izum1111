"""Build factual diary context from LifeSnapshot."""

from __future__ import annotations

from .models import LifeSnapshot


class DiaryContextBuilder:
    def build(
        self,
        snapshot: LifeSnapshot,
        *,
        weather_block: str = "",
        season_block: str = "",
        calendar_block: str = "",
        social_block: str = "",
        health_block: str = "",
        dream_block: str = "",
        story_block: str = "",
        bgm_block: str = "",
        consumption_block: str = "",
        style_block: str = "",
        schedule_block: str = "",
    ) -> str:
        parts = [
            f"# 日期\n{snapshot.date}",
            "# 当前世界状态",
            self._world_state(snapshot),
        ]
        if weather_block or season_block or calendar_block:
            env = []
            if weather_block:
                env.append(weather_block)
            if season_block:
                env.append(season_block)
            if calendar_block:
                env.append(calendar_block)
            parts.append("# 天气与季节")
            parts.append("\n".join(env))
        if social_block:
            parts.append("# 手机与城市")
            parts.append(social_block)
        if health_block:
            parts.append("# 身体状态")
            parts.append(health_block)
        if dream_block:
            parts.append("# 昨夜梦境")
            parts.append(dream_block)
        if story_block:
            parts.append("# 进行中的事件线")
            parts.append(story_block)
        if bgm_block:
            parts.append("# 今日练习曲目")
            parts.append(bgm_block)
        if consumption_block:
            parts.append("# 消费心理")
            parts.append(consumption_block)
        if style_block:
            parts.append("# 写作风格指引")
            parts.append(style_block)
        if schedule_block:
            parts.append("# 今日日程（优先于日常活动）")
            parts.append(schedule_block)
        parts.extend(
            [
                "# 今日日程时间线",
                self._timeline(snapshot),
                "# 情绪惯性",
                self._affect(snapshot),
                "# 经济状态",
                self._economy(snapshot),
                "# 目标/物品/机会",
                self._goals_and_opportunities(snapshot),
                "# 身边人影响",
                self._npcs(snapshot),
                "# 相关世界记忆",
                self._rag(snapshot),
                "# 今日写作素材",
                "\n".join(f"- {seed}" for seed in snapshot.diary_seeds[:12]),
            ]
        )
        return "\n\n".join(part for part in parts if part.strip())

    def _world_state(self, snapshot: LifeSnapshot) -> str:
        state = snapshot.world_state
        return (
            f"余额约 {state.balance:.0f} 元；安全感 {state.financial_security:.2f}，"
            f"消费温度 {state.spending_temperature:.2f}；工作疲劳 {state.work_fatigue:.2f}，"
            f"声誉 {state.reputation:.2f}。"
        )

    def _timeline(self, snapshot: LifeSnapshot) -> str:
        return "\n".join(
            f"- {block.start}-{block.end} @ {block.location}: {block.activity}（{block.mood_delta}）"
            for block in snapshot.timeline
        )

    def _affect(self, snapshot: LifeSnapshot) -> str:
        ctx = snapshot.affect_context or {}
        if not ctx:
            return "没有明显情绪惯性。"
        lines = [
            ctx.get("summary", "没有明显情绪惯性。"),
            f"主导余波：{ctx.get('dominant_label', '')}；隐藏情绪：{ctx.get('hidden_hint', '')}。",
        ]
        for anchor in (ctx.get("anchors") or [])[:4]:
            text = anchor.get("text", "") if isinstance(anchor, dict) else ""
            if text:
                lines.append(f"- {text}")
        return "\n".join(line for line in lines if line.strip())

    def _economy(self, snapshot: LifeSnapshot) -> str:
        ctx = snapshot.economy_context
        lines = [
            f"财富状态：{ctx.get('wealth_band')}；{ctx.get('spending_hint', '')}",
        ]
        for item in snapshot.money_changes[-8:]:
            lines.append(
                f"- {item.get('amount', 0):+.0f}: {item.get('description', '')}"
            )
        return "\n".join(lines)

    def _goals_and_opportunities(self, snapshot: LifeSnapshot) -> str:
        lines = []
        for goal in snapshot.goals_in_focus[:4]:
            lines.append(
                f"- 目标：{goal.get('name')}，约 {goal.get('price', 0):.0f} 元，状态 {goal.get('status')}。{goal.get('progress_note', '')}"
            )
        for opp in snapshot.opportunities[:4]:
            lines.append(
                f"- 机会：{opp.get('title')}，截止 {opp.get('expires_at')}，花费 {opp.get('cost', 0):.0f}/收入 {opp.get('income', 0):.0f}。"
            )
        return "\n".join(lines) if lines else "无特别目标或机会。"

    def _npcs(self, snapshot: LifeSnapshot) -> str:
        if not snapshot.npc_impacts:
            return "今天身边人没有明显推进。"
        lines = []
        for npc in snapshot.npc_impacts[:5]:
            base = f"- {npc.get('name')}（{npc.get('role')}）：{npc.get('current_state')} {npc.get('recent_story')}"
            dialogue_text = npc.get("dialogue", "")
            if dialogue_text:
                base += f" {npc.get('name')}说：{dialogue_text}"
            lines.append(base)
        return "\n".join(lines)

    def _rag(self, snapshot: LifeSnapshot) -> str:
        if not snapshot.rag_refs:
            return "无额外叙事记忆。"
        return "\n".join(f"- {text}" for text in snapshot.rag_refs[:6])
