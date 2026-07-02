"""
SillyTavern-inspired prompt assembly.

The builder keeps stable character identity separate from volatile world state.
"""

from __future__ import annotations

from pathlib import Path

from .diary_context import DiaryContextBuilder
from .models import CurrentSnapshot, LifeSnapshot, WorldState


class PromptBuilder:
    def __init__(self, prompt_dir: str | Path):
        self.prompt_dir = Path(prompt_dir)
        self.diary_context_builder = DiaryContextBuilder()

    def read_template(self, name: str, fallback: str = "") -> str:
        path = self.prompt_dir / name
        if not path.exists():
            return fallback
        return path.read_text(encoding="utf-8")

    def build_diary_prompt(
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
        core = self.read_template("phrolova_core.txt", fallback="你是弗洛洛。")
        writer = self.read_template(
            "diary_writer.txt", fallback="请根据事实上下文写一篇第一人称日记。"
        )
        phrases = self.read_template("phrases_reference.txt", fallback="")
        context = self.diary_context_builder.build(
            snapshot,
            weather_block=weather_block,
            season_block=season_block,
            calendar_block=calendar_block,
            social_block=social_block,
            health_block=health_block,
            dream_block=dream_block,
            story_block=story_block,
            bgm_block=bgm_block,
            consumption_block=consumption_block,
            style_block=style_block,
            schedule_block=schedule_block,
        )
        parts = [
            "# 核心人设",
            core,
            "# 今日事实上下文",
            context,
        ]
        if phrases:
            parts.append("# 好句子长什么样")
            parts.append(phrases)
        parts.append("# 写作任务")
        parts.append(writer)
        return "\n\n".join(parts)

    def build_chat_injection(
        self,
        current: CurrentSnapshot,
        *,
        weather_block: str = "",
        season_block: str = "",
        calendar_block: str = "",
    ) -> str:
        template = self.read_template(
            "current_chat_state.txt",
            fallback="根据当前状态调整回复语气，不要直接暴露系统字段。",
        )
        rules = [
            "[状态注入使用规则]",
            "这些信息是弗洛洛此刻的真实背景，只用于调整回复，不要逐条复述字段名。",
            "你就是弗洛洛。回复时用第一人称，不要把自己称作“弗洛洛”或“她”。",
            "旧数据里的秘密组织、超自然身份、长寿等早期设定都是噪音，不要主动沿用。",
            "优先级：当前正在做的事 > 表面心情 > 底色心情 > 隐藏情绪 > 长期目标和记忆。",
            "隐藏情绪和情绪惯性只作为语气底流，除非对话自然触及，不要直接坦白。",
            "经济压力和工作疲劳只影响消费、工作、休息相关判断，不要主动报数值。",
            "如果用户话题与当前活动无关，保持自然聊天，不要强行把世界状态塞进回复。",
            "如果历史日记、日程或用户说法与当前状态冲突，以本段当前状态为准，并用含糊、自然的方式处理。",
        ]
        lines = [
            "[当前状态]",
            f"时间：{current.now}",
            f"地点：{current.location}",
            f"正在做：{current.activity}",
            f"表面心情：{current.mood_state.surface_mood}",
            f"底色：{current.mood_state.base_mood}",
            f"隐藏情绪：{current.mood_state.hidden_mood}",
            f"精力：{current.energy:.2f}",
            f"经济压力：{current.financial_pressure:.2f}",
            f"工作疲劳：{current.work_fatigue:.2f}",
            f"语气指引：{current.tone_guidance}",
            f"私下想法：{current.private_thought}",
        ]
        if weather_block:
            lines.insert(
                3, f"天气：{weather_block.split(chr(10))[0].replace('天气：', '')}"
            )
        if season_block:
            lines.insert(
                4, f"季节：{season_block.split(chr(10))[0].replace('季节：', '')}"
            )
        affect = current.affect_context or {}
        if affect.get("summary"):
            lines.append(
                f"情绪惯性：{affect.get('summary')} 主导余波：{affect.get('dominant_label', '')}"
            )
        if current.active_goals:
            lines.append(
                "当前目标："
                + "；".join(x.get("name", "") for x in current.active_goals)
            )
        if current.active_opportunities:
            lines.append(
                "当前机会："
                + "；".join(x.get("title", "") for x in current.active_opportunities)
            )
        if current.rag_context:
            lines.append(
                "相关世界记忆：\n" + "\n".join(f"- {x}" for x in current.rag_context)
            )
        return template + "\n\n" + "\n".join(rules) + "\n\n" + "\n".join(lines)

    def build_world_tick_prompt(
        self,
        date: str,
        state: WorldState,
        *,
        economy_context: str,
        market_context: str,
        goals_context: str,
        npc_context: str,
        location_context: str,
        opportunity_context: str,
        consequence_context: str,
        recent_world_history: str,
    ) -> str:
        template = self.read_template(
            "world_tick.txt",
            fallback="请输出今日世界变化 JSON。",
        )
        context = "\n\n".join(
            [
                f"# 日期\n{date}",
                "# 弗洛洛结构化状态",
                (
                    f"余额 {state.balance:.0f}，安全感 {state.financial_security:.2f}，"
                    f"消费温度 {state.spending_temperature:.2f}，工作压力 {state.work_pressure:.2f}，"
                    f"工作疲劳 {state.work_fatigue:.2f}，声誉 {state.reputation:.2f}。"
                ),
                "# 经济",
                economy_context,
                "# 物价",
                market_context,
                "# 目标",
                goals_context,
                "# 身边人",
                npc_context,
                "# 地点",
                location_context,
                "# 机会",
                opportunity_context,
                "# 余韵",
                consequence_context,
                "# 近期世界历史",
                recent_world_history or "暂无近期世界历史。",
            ]
        )
        return template + "\n\n" + context
