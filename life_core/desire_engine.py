"""Deterministic proactivity drives for Phrolova.

The engine turns existing world state into small, auditable actions.  It avoids
LLM calls and writes every executed drive to world/proactivity_log.json.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from .storage import JsonStore, stable_id


@dataclass
class Drive:
    name: str
    reason: str
    urgency: float
    action_type: str
    action_data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["urgency"] = round(float(self.urgency), 3)
        return data


class DesireEngine:
    """Translate affect, goals, fatigue, and skills into concrete actions."""

    def __init__(self, store: JsonStore):
        self.store = store
        self._last_drives: list[Drive] = []

    def evaluate(self, life_core, date: str | None = None) -> list[Drive]:
        date = date or datetime.now().strftime("%Y-%m-%d")
        life_core.ensure_defaults()
        state = life_core.economy.load_state()
        affect = (
            life_core.affect.current(date) if getattr(life_core, "affect", None) else {}
        )
        goals = (
            life_core.goals.focus_goals(state, limit=4)
            if getattr(life_core, "goals", None)
            else []
        )
        skills = life_core.music.skills() if getattr(life_core, "music", None) else {}

        drives: list[Drive] = []
        drives.extend(self._check_skill_drives(skills, date))
        drives.extend(self._check_goal_drives(goals, state, date))
        drives.extend(self._check_affect_drives(affect, state, date))
        drives.extend(self._check_fatigue_drives(state))

        drives.sort(key=lambda item: item.urgency, reverse=True)
        self._last_drives = drives
        return drives

    def execute(
        self, drive: Drive, life_core, date: str | None = None
    ) -> dict[str, Any]:
        date = date or datetime.now().strftime("%Y-%m-%d")
        result: dict[str, Any] = {"ok": False, "reason": "unsupported_action"}
        try:
            if drive.action_type == "practice":
                result = self._execute_practice(drive, life_core, date)
            elif drive.action_type == "opportunity_inject":
                result = self._execute_opportunity_inject(drive, life_core, date)
            elif drive.action_type == "rest_trigger":
                result = self._execute_rest(drive, life_core, date)
            elif drive.action_type == "trigger_event":
                result = self._execute_trigger_event(drive, life_core, date)
            elif drive.action_type == "goal_advance":
                result = self._execute_goal_advance(drive, life_core, date)
            elif drive.action_type == "diary_seed":
                result = self._execute_diary_seed(drive, date)
        except Exception as exc:
            result = {"ok": False, "error": str(exc) or exc.__class__.__name__}
        self._append_log(date, drive, result)
        return result

    def last_drives(self) -> list[dict[str, Any]]:
        return [drive.to_dict() for drive in self._last_drives]

    def recent_log(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.store.read_json("proactivity_log.json", default=[])
        if not isinstance(rows, list):
            return []
        return rows[-limit:][::-1]

    def _check_skill_drives(self, skills: dict[str, Any], date: str) -> list[Drive]:
        drives: list[Drive] = []
        violin = float(skills.get("violin_skill", 62) or 62)
        practice_log = self.store.read_json("music", "practice_log.json", default=[])
        last_practice = ""
        if isinstance(practice_log, list) and practice_log:
            last_practice = str((practice_log[-1] or {}).get("date", ""))
        idle_days = self._days_between(last_practice, date) if last_practice else 99
        if violin < 55 or idle_days > 3:
            urgency = 0.52 + max(0, 55 - violin) * 0.01 + min(0.22, idle_days * 0.03)
            drives.append(
                Drive(
                    name="practice",
                    reason=f"小提琴技能 {violin:g}，距离上次练习 {idle_days} 天",
                    urgency=min(0.95, urgency),
                    action_type="practice",
                    action_data={"skill": "violin_skill", "delta": 0.5},
                )
            )
        for name, initial in {
            "violin_skill": 62,
            "conducting_skill": 55,
            "teaching_skill": 48,
        }.items():
            current = float(skills.get(name, initial) or initial)
            if current < initial * 0.8:
                drives.append(
                    Drive(
                        name="skill_decay",
                        reason=f"{name} 低于初始值 80%",
                        urgency=0.45,
                        action_type="diary_seed",
                        action_data={"text": f"最近没怎么练{name}，手感有点生。"},
                    )
                )
        return drives

    def _check_goal_drives(self, goals: list[Any], state, date: str) -> list[Drive]:
        drives: list[Drive] = []
        safety = self._safety_reserve()
        for goal in goals:
            status = str(getattr(goal, "status", ""))
            price = float(getattr(goal, "price", 0) or 0)
            progress = state.balance / max(1.0, price) if price else 0.0
            if status in {"saving", "reserved"} and (
                progress > 0.7 or state.balance < safety * 0.5
            ):
                drives.append(
                    Drive(
                        name="earn_money",
                        reason=f"目标「{getattr(goal, 'name', '')}」接近可推进，需要更主动找短工",
                        urgency=min(0.9, 0.5 + progress * 0.25),
                        action_type="opportunity_inject",
                        action_data={"kind": "work", "source": "goal_pressure"},
                    )
                )
            if (
                status == "watching"
                and self._days_between(str(getattr(goal, "created_at", "")), date) > 14
            ):
                drives.append(
                    Drive(
                        name="goal_pressure",
                        reason=f"目标「{getattr(goal, 'name', '')}」已观望超过 14 天",
                        urgency=0.42,
                        action_type="goal_advance",
                        action_data={
                            "goal_id": getattr(goal, "id", ""),
                            "status": "considering",
                        },
                    )
                )
        return drives

    def _check_affect_drives(
        self, affect: dict[str, Any], state, date: str
    ) -> list[Drive]:
        scores = affect.get("scores", {}) if isinstance(affect, dict) else {}
        drives: list[Drive] = []
        longing = float(scores.get("longing", 0) or 0)
        quiet_need = float(scores.get("quiet_need", 0) or 0)
        social_load = float(scores.get("social_load", 0) or 0)
        if longing > 0.7 and state.balance > self._safety_reserve():
            drives.append(
                Drive(
                    name="visit_luthier",
                    reason="longing 很高，且余额足够安全，可以去旧琴坊看一眼",
                    urgency=min(0.92, longing),
                    action_type="trigger_event",
                    action_data={"text": "旧琴 琴坊 买琴"},
                )
            )
        if quiet_need > 0.7 or state.work_fatigue > 0.65:
            drives.append(
                Drive(
                    name="decline_social",
                    reason="安静需求或疲劳过高，需要减少社交型机会",
                    urgency=max(quiet_need, state.work_fatigue),
                    action_type="opportunity_inject",
                    action_data={"kind": "rest", "source": "quiet_need"},
                )
            )
        if social_load < 0.2 and state.energy > 0.5:
            drives.append(
                Drive(
                    name="seek_social",
                    reason="社交负担低且精力足，可以生成轻量邀约",
                    urgency=0.36 + state.energy * 0.25,
                    action_type="trigger_event",
                    action_data={"text": "吃饭 出去"},
                )
            )
        return drives

    def _check_fatigue_drives(self, state) -> list[Drive]:
        if state.work_fatigue > 0.72 or state.energy < 0.28:
            return [
                Drive(
                    name="rest",
                    reason="疲劳或能量触发强制休息",
                    urgency=max(state.work_fatigue, 1 - state.energy),
                    action_type="rest_trigger",
                    action_data={"quality": 0.26},
                )
            ]
        return []

    def _execute_practice(self, drive: Drive, life_core, date: str) -> dict[str, Any]:
        note = life_core.music.add_practice_note(
            date, "主动补了一段练琴，把手感找回来。"
        )
        value = life_core.music.update_skill(
            str(drive.action_data.get("skill") or "violin_skill"),
            float(drive.action_data.get("delta", 0.5) or 0.5),
        )
        current = self.store.read_json("current_snapshot.json", default={})
        if isinstance(current, dict) and current.get("date") == date:
            timeline = current.setdefault("timeline", [])
            if isinstance(timeline, list):
                timeline.append(
                    {
                        "start": "16:30",
                        "end": "17:10",
                        "activity": "主动练琴",
                        "location": current.get("location", "南溪巷大宅院"),
                        "mood_hint": "专注",
                        "description": note,
                    }
                )
                self.store.write_json("current_snapshot.json", data=current)
        return {"ok": True, "note": note, "skill_value": value}

    def _execute_opportunity_inject(
        self, drive: Drive, life_core, date: str
    ) -> dict[str, Any]:
        kind = str(drive.action_data.get("kind") or "")
        state = life_core.economy.load_state()
        if kind == "work":
            opp = life_core.work.generate_work_opportunity(date, state)
            created = life_core.opportunities.add(opp)
            return {"ok": True, "created": created, "opportunity": opp.to_dict()}
        if kind == "rest":
            opp = life_core.opportunities.create(
                date=date,
                title="留白休息半天",
                kind="rest",
                days_valid=1,
                fatigue=-0.18,
                desire=0.82,
                pressure=0.08,
                source="desire_engine",
                description="把一个下午留出来，不接新活，不解释。",
            )
            return {"ok": True, "opportunity": opp.to_dict()}
        return {"ok": False, "reason": "unknown_opportunity_kind", "kind": kind}

    def _execute_rest(self, drive: Drive, life_core, date: str) -> dict[str, Any]:
        state = life_core.economy.load_state()
        before = {"work_fatigue": state.work_fatigue, "energy": state.energy}
        state = life_core.work.recover(
            state, float(drive.action_data.get("quality", 0.26) or 0.26)
        )
        state.flags["rest_priority_until"] = date
        state.flags["rest_reason"] = drive.reason
        life_core.economy.save_state(state)
        after = {"work_fatigue": state.work_fatigue, "energy": state.energy}
        return {"ok": True, "before": before, "after": after}

    def _execute_trigger_event(
        self, drive: Drive, life_core, date: str
    ) -> dict[str, Any]:
        interaction = getattr(life_core, "user_interaction", None)
        if not interaction or not hasattr(interaction, "trigger_event"):
            return {"ok": False, "reason": "user_interaction_not_available"}
        result = interaction.trigger_event(
            str(drive.action_data.get("text") or ""), date
        )
        return result or {"ok": False, "reason": "no_trigger_matched"}

    def _execute_goal_advance(
        self, drive: Drive, life_core, date: str
    ) -> dict[str, Any]:
        goal_id = str(drive.action_data.get("goal_id") or "")
        status = str(drive.action_data.get("status") or "considering")
        if not goal_id:
            return {"ok": False, "reason": "missing_goal_id"}
        ok = life_core.goals.update_status(goal_id, status, date, note=drive.reason)
        return {"ok": bool(ok), "goal_id": goal_id, "status": status}

    def _execute_diary_seed(self, drive: Drive, date: str) -> dict[str, Any]:
        rows = self.store.read_json("proactivity_diary_seeds.json", default=[])
        if not isinstance(rows, list):
            rows = []
        row = {
            "id": stable_id("pro_seed", date, drive.name, drive.reason),
            "date": date,
            "text": str(drive.action_data.get("text") or drive.reason),
            "source": drive.name,
        }
        if not any(isinstance(x, dict) and x.get("id") == row["id"] for x in rows):
            rows.append(row)
            self.store.write_json("proactivity_diary_seeds.json", data=rows[-120:])
        return {"ok": True, "seed": row}

    def _append_log(self, date: str, drive: Drive, result: dict[str, Any]) -> None:
        rows = self.store.read_json("proactivity_log.json", default=[])
        if not isinstance(rows, list):
            rows = []
        rows.append(
            {
                "id": stable_id(
                    "proactivity", date, drive.name, drive.reason, len(rows)
                ),
                "date": date,
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "drive": drive.to_dict(),
                "result": result,
            }
        )
        self.store.write_json("proactivity_log.json", data=rows[-240:])

    def _safety_reserve(self) -> float:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        economy = runtime.get("economy", {}) if isinstance(runtime, dict) else {}
        try:
            return float(economy.get("safety_reserve", 60000) or 60000)
        except (TypeError, ValueError):
            return 60000.0

    def _days_between(self, start: str, end: str) -> int:
        try:
            return max(
                0,
                (
                    datetime.strptime(end, "%Y-%m-%d")
                    - datetime.strptime(start, "%Y-%m-%d")
                ).days,
            )
        except Exception:
            return 0
