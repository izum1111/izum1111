"""Cross-day affect memory for the life simulation.

The affect manager is not a mood input box.  It derives emotional inertia from
world facts and keeps a small decaying state, so recent days can color current
chat and diary generation without resetting every midnight.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .clock import LifeClock
from .models import Consequence, LifeSnapshot, TimelineBlock, WorldState
from .storage import JsonStore, stable_id


AFFECT_KEYS = (
    "tension",
    "fatigue",
    "money_worry",
    "longing",
    "warmth",
    "social_load",
    "quiet_need",
    "focus",
)


class AffectManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("affect")

    def ensure_defaults(self) -> None:
        self.store.ensure_json("affect", "state.json", default=self._empty_state())
        self.store.ensure_json("affect", "history.json", default=[])

    def _empty_state(self) -> dict[str, Any]:
        return {
            "last_updated": "",
            "scores": {key: 0.0 for key in AFFECT_KEYS},
            "anchors": [],
            "summary": "没有明显情绪惯性。",
        }

    def current(self, date: str | None = None) -> dict[str, Any]:
        self.ensure_defaults()
        date = date or LifeClock().today()
        state = self.store.read_json(
            "affect", "state.json", default=self._empty_state()
        )
        if not isinstance(state, dict):
            state = self._empty_state()
        scores = self._decayed_scores(
            self._scores(state.get("scores")),
            self._gap_days(state.get("last_updated", ""), date),
        )
        anchors = self._active_anchors(state.get("anchors", []), date)
        return self._interpret(date=date, scores=scores, anchors=anchors)

    def has_record(self, date: str) -> bool:
        history = self.store.read_json("affect", "history.json", default=[])
        return any(isinstance(row, dict) and row.get("date") == date for row in history)

    def ensure_from_snapshot(self, snapshot: LifeSnapshot) -> dict[str, Any]:
        if snapshot.affect_context:
            return snapshot.affect_context
        if self.has_record(snapshot.date):
            return self.current(snapshot.date)
        return self.update_from_inputs(
            date=snapshot.date,
            world_state=snapshot.world_state,
            timeline=snapshot.timeline,
            events=snapshot.events,
            money_changes=snapshot.money_changes,
            focus_goals=snapshot.goals_in_focus,
            active_opps=snapshot.opportunities,
            npc_impacts=snapshot.npc_impacts,
            consequences=[],
        )

    def update_from_inputs(
        self,
        date: str,
        world_state: WorldState,
        timeline: list[TimelineBlock],
        events: list[dict] | None = None,
        money_changes: list[dict] | None = None,
        focus_goals: list[dict] | None = None,
        active_opps: list[dict] | None = None,
        npc_impacts: list[dict] | None = None,
        consequences: list[Consequence] | list[dict] | None = None,
    ) -> dict[str, Any]:
        self.ensure_defaults()
        state = self.store.read_json(
            "affect", "state.json", default=self._empty_state()
        )
        if not isinstance(state, dict):
            state = self._empty_state()
        last_updated = state.get("last_updated", "")
        chronological = not last_updated or last_updated <= date
        if chronological:
            scores = self._decayed_scores(
                self._scores(state.get("scores")),
                self._gap_days(last_updated, date),
            )
            anchors = self._active_anchors(state.get("anchors", []), date)
        else:
            scores = {key: 0.0 for key in AFFECT_KEYS}
            anchors = []

        events = events or []
        money_changes = money_changes or []
        focus_goals = focus_goals or []
        active_opps = active_opps or []
        npc_impacts = npc_impacts or []
        consequences = consequences or []

        self._apply_world_pressure(scores, world_state)
        self._apply_timeline(scores, timeline)
        self._apply_events(scores, anchors, date, events)
        self._apply_money(scores, anchors, date, money_changes)
        self._apply_goals(scores, anchors, date, world_state, focus_goals)
        self._apply_opportunities(scores, anchors, date, active_opps)
        self._apply_npcs(scores, anchors, date, npc_impacts)
        self._apply_consequences(scores, anchors, date, consequences)

        anchors = self._dedupe_anchors(anchors)[-12:]
        context = self._interpret(date=date, scores=scores, anchors=anchors)
        next_state = {
            "last_updated": date,
            "scores": context["scores"],
            "anchors": anchors,
            "summary": context["summary"],
        }
        if chronological:
            self.store.write_json("affect", "state.json", data=next_state)
        self.store.upsert_list_item(
            "affect",
            "history.json",
            item={
                "id": stable_id("affect", date),
                "date": date,
                "scores": context["scores"],
                "dominant": context["dominant"],
                "summary": context["summary"],
                "anchors": anchors[:6],
            },
        )
        return context

    def context_for_prompt(self, date: str | None = None) -> str:
        context = self.current(date)
        lines = [context["summary"]]
        for anchor in context.get("anchors", [])[:4]:
            lines.append(f"- {anchor.get('text', '')}")
        return "\n".join(line for line in lines if line)

    def _scores(self, data: Any) -> dict[str, float]:
        raw = data if isinstance(data, dict) else {}
        return {key: self._clamp(raw.get(key, 0.0)) for key in AFFECT_KEYS}

    def _gap_days(self, last: str, date: str) -> int:
        if not last:
            return 0
        try:
            left = datetime.strptime(last, "%Y-%m-%d")
            right = datetime.strptime(date, "%Y-%m-%d")
            return max(0, min(14, (right - left).days))
        except ValueError:
            return 0

    def _decayed_scores(self, scores: dict[str, float], days: int) -> dict[str, float]:
        if days <= 0:
            return dict(scores)
        factor = 0.82**days
        return {key: self._clamp(value * factor) for key, value in scores.items()}

    def _active_anchors(self, anchors: Any, date: str) -> list[dict]:
        rows = anchors if isinstance(anchors, list) else []
        keep = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            expires_at = row.get("expires_at", "")
            if expires_at and expires_at < date:
                continue
            keep.append(row)
        return keep

    def _apply_world_pressure(
        self, scores: dict[str, float], state: WorldState
    ) -> None:
        self._bump(scores, "fatigue", state.work_fatigue * 0.22)
        self._bump(scores, "tension", max(0.0, state.work_fatigue - 0.42) * 0.34)
        self._bump(scores, "focus", state.work_pressure * 0.16)
        if state.financial_security < 0.55:
            self._bump(scores, "money_worry", (0.55 - state.financial_security) * 0.75)
            self._bump(scores, "tension", (0.55 - state.financial_security) * 0.28)
        if state.spending_temperature > 0.6:
            self._bump(scores, "longing", (state.spending_temperature - 0.6) * 0.35)
        if state.flags.get("rest_priority_until"):
            self._bump(scores, "quiet_need", 0.32)
            self._bump(scores, "fatigue", 0.2)

    def _apply_timeline(
        self, scores: dict[str, float], timeline: list[TimelineBlock]
    ) -> None:
        for block in timeline:
            text = f"{block.activity} {block.location} {block.mood_delta}"
            if any(word in text for word in ("紧张", "赶", "排练", "工作", "授课")):
                self._bump(scores, "tension", 0.035)
                self._bump(scores, "focus", 0.035)
            if any(word in text for word in ("疲", "太晚", "过夜", "休息")):
                self._bump(scores, "fatigue", 0.045)
            if any(word in text for word in ("独处", "留白", "散步", "窗台", "小寝室")):
                self._bump(scores, "quiet_need", 0.026)
            if any(word in text for word in ("微暖", "饭", "便利店", "泉")):
                self._bump(scores, "warmth", 0.028)
            if any(word in text for word in ("旧琴坊", "小提琴", "旧谱", "总谱")):
                self._bump(scores, "longing", 0.036)

    def _apply_events(
        self,
        scores: dict[str, float],
        anchors: list[dict],
        date: str,
        events: list[dict],
    ) -> None:
        for event in events:
            text = event.get("description", "") or event.get("title", "")
            if not text:
                continue
            if any(word in text for word in ("考试", "请求", "麻烦", "学生")):
                self._bump(scores, "social_load", 0.08)
                self._bump(scores, "tension", 0.05)
                self._add_anchor(anchors, date, "人情", text, 0.36, days=3)
            if "泉" in text:
                self._bump(scores, "warmth", 0.14)
                self._add_anchor(anchors, date, "泉", text, 0.5, days=4)
            if any(word in text for word in ("买", "票", "支出", "账单")):
                self._bump(scores, "money_worry", 0.05)
            if any(word in text for word in ("琴", "旧谱", "总谱")):
                self._bump(scores, "longing", 0.06)

    def _apply_money(
        self,
        scores: dict[str, float],
        anchors: list[dict],
        date: str,
        money_changes: list[dict],
    ) -> None:
        for item in money_changes:
            amount = float(item.get("amount", 0) or 0)
            desc = item.get("description", "")
            if amount < -500:
                weight = min(0.38, abs(amount) / 7000)
                self._bump(scores, "money_worry", weight)
                self._bump(scores, "tension", weight * 0.45)
                self._add_anchor(
                    anchors, date, "支出", f"{desc}：{amount:.0f} 元", weight, days=4
                )
            elif amount > 500:
                weight = min(0.22, amount / 9000)
                self._bump(scores, "warmth", weight)
                scores["money_worry"] = self._clamp(
                    scores["money_worry"] - weight * 0.55
                )
                self._add_anchor(
                    anchors, date, "收入", f"{desc}：+{amount:.0f} 元", weight, days=3
                )

    def _apply_goals(
        self,
        scores: dict[str, float],
        anchors: list[dict],
        date: str,
        state: WorldState,
        goals: list[dict],
    ) -> None:
        for goal in goals[:3]:
            desire = float(goal.get("desire", 0.0) or 0.0)
            resistance = float(goal.get("rational_resistance", 0.0) or 0.0)
            price = float(goal.get("price", 0.0) or 0.0)
            self._bump(scores, "longing", desire * 0.12)
            self._bump(scores, "tension", resistance * 0.07)
            if price > state.balance * 0.18:
                self._bump(
                    scores,
                    "money_worry",
                    min(0.18, price / max(state.balance, 1) * 0.22),
                )
            text = f"{goal.get('name', '某个目标')}还在心里占着位置。{goal.get('progress_note', '')}".strip()
            self._add_anchor(
                anchors, date, "目标", text, max(desire, resistance) * 0.46, days=5
            )

    def _apply_opportunities(
        self, scores: dict[str, float], anchors: list[dict], date: str, opps: list[dict]
    ) -> None:
        for opp in opps[:3]:
            pressure = float(opp.get("pressure", 0.0) or 0.0)
            fatigue = float(opp.get("fatigue", 0.0) or 0.0)
            income = float(opp.get("income", 0.0) or 0.0)
            self._bump(scores, "tension", pressure * 0.08 + fatigue * 0.12)
            self._bump(scores, "social_load", pressure * 0.07)
            if income > 0:
                self._bump(scores, "focus", min(0.12, income / 9000))
            self._add_anchor(
                anchors,
                date,
                "机会",
                f"{opp.get('title', '某个安排')}还在等回复。",
                max(pressure, fatigue, min(1.0, income / 6000)) * 0.34,
                days=3,
            )

    def _apply_npcs(
        self, scores: dict[str, float], anchors: list[dict], date: str, npcs: list[dict]
    ) -> None:
        for npc in npcs[:5]:
            relation = float(npc.get("relationship", 0.0) or 0.0)
            trust = float(npc.get("trust", 0.0) or 0.0)
            pressure = float(npc.get("pressure", 0.0) or 0.0)
            npc_id = npc.get("id", "")
            if relation + trust > 1.2:
                self._bump(scores, "warmth", 0.035)
            if pressure > 0.2:
                self._bump(scores, "social_load", pressure * 0.09)
            if npc_id == "npc_quan":
                self._bump(scores, "warmth", 0.16)
                self._bump(scores, "quiet_need", 0.03)
                self._add_anchor(
                    anchors,
                    date,
                    "泉",
                    npc.get("recent_story") or "泉在今天的关系网里有一点存在感。",
                    0.62,
                    days=4,
                )

    def _apply_consequences(
        self,
        scores: dict[str, float],
        anchors: list[dict],
        date: str,
        consequences: list[Consequence] | list[dict],
    ) -> None:
        for item in consequences[:5]:
            row = item.to_dict() if hasattr(item, "to_dict") else dict(item)
            intensity = float(row.get("intensity", 0.0) or 0.0)
            kind = row.get("kind", "")
            tags = set(row.get("tags", []) or [])
            text = row.get("text", "")
            if kind == "expense" or "money" in tags:
                self._bump(scores, "money_worry", intensity * 0.18)
            if kind == "student_pressure" or "work" in tags or "student" in tags:
                self._bump(scores, "social_load", intensity * 0.2)
                self._bump(scores, "tension", intensity * 0.16)
            if kind == "goal_lifecycle" or "goal" in tags:
                self._bump(scores, "longing", intensity * 0.24)
                self._bump(scores, "tension", intensity * 0.09)
            if kind in {"comfort_meal", "comfort_plan"}:
                self._bump(scores, "warmth", intensity * 0.24)
            if text:
                self._add_anchor(anchors, date, kind or "余韵", text, intensity, days=4)

    def _interpret(
        self, date: str, scores: dict[str, float], anchors: list[dict]
    ) -> dict[str, Any]:
        scores = {key: self._clamp(value) for key, value in scores.items()}
        dominant = max(AFFECT_KEYS, key=lambda key: scores.get(key, 0.0))
        value = scores.get(dominant, 0.0)
        anchor = max(
            anchors, key=lambda row: float(row.get("weight", 0) or 0), default={}
        )

        labels = {
            "tension": "紧绷",
            "fatigue": "疲惫",
            "money_worry": "金钱",
            "longing": "惦记",
            "warmth": "微暖",
            "social_load": "人情",
            "quiet_need": "想安静",
            "focus": "专注",
        }
        dominant_label = labels.get(dominant, "平静")
        if value < 0.18:
            summary = "没有明显情绪惯性。"
            base_hint = "平静"
            hidden = ""
            pressure = ""
            tone = ""
            private = ""
        elif dominant == "fatigue":
            summary = "最近几天的身体和排练疲劳还没完全散。"
            base_hint = "疲惫"
            hidden = "身体比脑子先要求停下来"
            pressure = "疲劳"
            tone = "句子可以更短，反应慢半拍。"
            private = "今天别把自己排满。"
        elif dominant == "money_worry":
            summary = "最近的账单和消费决定还在影响安全感。"
            base_hint = "紧绷"
            hidden = "对余额的精确计算"
            pressure = "金钱"
            tone = "聊到消费会更谨慎。"
            private = "先算清楚，再说想不想。"
        elif dominant == "longing":
            summary = "有个想要的东西或声音还在心里反复出现。"
            base_hint = "平静"
            hidden = "喜欢和克制同时存在"
            pressure = "目标"
            tone = "聊到乐器、演出和购买时会多停一拍。"
            private = "喜欢不是立刻拥有。先记住它。"
        elif dominant == "social_load":
            summary = "最近有人把期待或请求递过来，还没有完全落地。"
            base_hint = "平静"
            hidden = "人情压力在心里占了一点位置"
            pressure = "人情"
            tone = "聊到帮忙或安排时先确认边界。"
            private = "不是不想帮，是要排得像样。"
        elif dominant == "warmth":
            summary = "最近有一点细小的暖意留下来了。"
            base_hint = "微暖"
            hidden = "被记住的感觉还在"
            pressure = ""
            tone = "比平时松一点，可以多补一句。"
            private = "有些话不用立刻说完，也算到了。"
        elif dominant == "quiet_need":
            summary = "最近更需要安静和自主，不太想被噪音推着走。"
            base_hint = "平静"
            hidden = "想把自己的节奏拿回来"
            pressure = "自主"
            tone = "回复克制，少解释，多留白。"
            private = "先听清自己的拍子。"
        else:
            summary = "最近的注意力还停在要处理的事情上。"
            base_hint = "平静"
            hidden = "脑子里还排着几件待处理的事"
            pressure = "安排"
            tone = "回复会偏实际，先处理下一步。"
            private = "先把下一件事落到纸上。"

        if anchor.get("text") and value >= 0.18:
            private = anchor["text"][:90]
        return {
            "date": date,
            "scores": scores,
            "dominant": dominant,
            "dominant_label": dominant_label,
            "summary": summary,
            "base_mood_hint": base_hint,
            "hidden_hint": hidden,
            "pressure_hint": pressure,
            "tone_note": tone,
            "private_echo": private,
            "anchors": anchors,
        }

    def _add_anchor(
        self,
        anchors: list[dict],
        date: str,
        kind: str,
        text: str,
        weight: float,
        days: int,
    ) -> None:
        text = " ".join(str(text).split())
        if not text:
            return
        anchors.append(
            {
                "id": stable_id("affect_anchor", date, kind, text),
                "date": date,
                "kind": kind,
                "text": text[:140],
                "weight": self._clamp(weight),
                "expires_at": LifeClock.add_days(date, days),
            }
        )

    def _dedupe_anchors(self, anchors: list[dict]) -> list[dict]:
        seen = set()
        result = []
        for row in sorted(
            anchors, key=lambda x: (x.get("date", ""), float(x.get("weight", 0) or 0))
        ):
            item_id = row.get("id")
            if item_id in seen:
                continue
            seen.add(item_id)
            result.append(row)
        return result

    def _bump(self, scores: dict[str, float], key: str, amount: float) -> None:
        scores[key] = self._clamp(scores.get(key, 0.0) + max(0.0, amount))

    def _clamp(self, value: Any) -> float:
        try:
            num = float(value)
        except (TypeError, ValueError):
            num = 0.0
        return max(0.0, min(1.0, num))
