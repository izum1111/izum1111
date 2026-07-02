"""
Freelance work system.

Phrolova can earn money, but work should stay short, skilled, bounded, and
rejectable.  The system must not push her into long 996-style schedules.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from .models import Opportunity, WorldState
from .storage import JsonStore, stable_id, merge_templates
from ..plugin_settings import as_float, as_int, get_path


WORK_TEMPLATES = [
    {
        "id": "work_teaching_south_piano",
        "kind": "teaching",
        "title": "城南琴房加一节钢琴课",
        "income": 600,
        "fatigue": 0.16,
        "description": "学生考试临近，问能不能临时加课。自由度高，但会占掉一个下午。",
    },
    {
        "id": "work_conducting_east_hall",
        "kind": "conducting",
        "title": "城东小音乐厅临时替班指挥",
        "income": 3600,
        "fatigue": 0.34,
        "description": "只排一晚，第二天演出。报酬不错，但对精神集中度要求很高。",
    },
    {
        "id": "work_sheet_music_archive",
        "kind": "sheet_music",
        "title": "整理一批旧乐谱",
        "income": 1100,
        "fatigue": 0.2,
        "description": "不需要社交，只需要坐很久，把模糊的手写谱整理成电子版。",
    },
    {
        "id": "work_private_salon_short",
        "kind": "salon",
        "title": "私人沙龙短演出",
        "income": 4800,
        "fatigue": 0.28,
        "description": "观众很少，距离很近。钱不少，但她会不太喜欢那种被注视的感觉。",
    },
    {
        "id": "work_recording_booth_assist",
        "kind": "recording",
        "title": "录音棚协助",
        "income": 1800,
        "fatigue": 0.24,
        "description": "戴着监听耳机听同一段旋律很多遍，结束后耳朵会有点空。",
    },
    {
        "id": "work_lane_school_demo",
        "kind": "teaching",
        "title": "巷口小学短小提琴示范课",
        "income": 450,
        "fatigue": 0.1,
        "description": "给南溪巷孩子们上一节很短的示范课。钱不多，但轻，且很容易拒绝或改期。",
    },
    {
        "id": "work_village_children_music",
        "kind": "teaching",
        "title": "邻里孩子音乐启蒙小课",
        "income": 520,
        "fatigue": 0.12,
        "description": "几个孩子凑在晒谷坪长桌边听她讲节奏和旋律。热闹，但不算正式工作。",
    },
    {
        "id": "work_mall_theatre_opening",
        "kind": "performance",
        "title": "澄桥剧院商场开幕短演",
        "income": 2600,
        "fatigue": 0.22,
        "description": "商场与剧院联动的小型开幕演出，时间短，灯光亮，人来人往。",
    },
    {
        "id": "work_night_market_rescue_song",
        "kind": "performance",
        "title": "夜市酒吧救一首短合奏",
        "income": 900,
        "fatigue": 0.14,
        "description": "楼下酒吧临时缺一段小提琴伴奏。很短，也很吵，她可以因为不想下楼而直接拒绝。",
    },
    {
        "id": "work_luthier_sound_notes",
        "kind": "instrument_assist",
        "title": "帮段宏试记两把旧琴音色",
        "income": 800,
        "fatigue": 0.11,
        "description": "在旧琴坊试两把修好的旧琴，写下音色记录。更像帮忙，不会被绑定。",
    },
    {
        "id": "work_score_copy_short_review",
        "kind": "score",
        "title": "短页总谱校对",
        "income": 950,
        "fatigue": 0.15,
        "description": "只校对几页总谱，要求当天交。适合缺钱时接，不适合疲劳很高时硬做。",
    },
    {
        "id": "work_open_rehearsal_comment",
        "kind": "consulting",
        "title": "公开排练后一页短评",
        "income": 1600,
        "fatigue": 0.16,
        "description": "去听一场公开排练，只写一页专业短评。不承诺参与后续项目。",
    },
    {
        "id": "work_neighbor_wedding_one_song",
        "kind": "performance",
        "title": "邻居婚宴只拉一首曲子",
        "income": 700,
        "fatigue": 0.12,
        "description": "南溪巷熟人托她在婚宴上拉一首。人情味重，时间短，但她可以推掉。",
    },
    {
        "id": "work_theatre_children_workshop",
        "kind": "teaching",
        "title": "剧院儿童工作坊半小时示范",
        "income": 1400,
        "fatigue": 0.18,
        "description": "澄桥剧院商场的儿童工作坊，需要半小时示范和十分钟问答。",
    },
    {
        "id": "work_recording_single_phrase",
        "kind": "recording",
        "title": "录一段很短的弦乐句",
        "income": 1200,
        "fatigue": 0.13,
        "description": "只录一段弦乐句，录完就走。工作边界清楚，不需要长时间社交。",
    },
    {
        "id": "work_old_bookstall_score_catalog",
        "kind": "archive",
        "title": "旧书摊手写谱粗分类",
        "income": 650,
        "fatigue": 0.1,
        "description": "帮旧书摊把一小箱手写谱按乐器粗分。钱少，但安静，还可能看见有趣的谱。",
    },
    {
        "id": "work_school_choir_last_minute",
        "kind": "teaching",
        "title": "巷口小学合唱临时压节奏",
        "income": 520,
        "fatigue": 0.11,
        "description": "孩子们合唱总抢拍，江尽老师请她来压半小时节奏。很短，也很吵。",
    },
    {
        "id": "work_mall_stage_soundcheck",
        "kind": "performance",
        "title": "商场小舞台试音救场",
        "income": 880,
        "fatigue": 0.14,
        "description": "商场小舞台临时缺人试音，时间短，灯光刺眼。她可以只救这一场。",
    },
]


_MOJIBAKE_MARKERS = ("寮楁礇", "鍩庡", "涓€", "濂规", "鐞", "鏃х", "绉佷汉", "褰曢")


def _looks_corrupt(row: dict) -> bool:
    text = " ".join(str(row.get(key, "")) for key in ("title", "description", "kind"))
    return sum(1 for marker in _MOJIBAKE_MARKERS if marker in text) >= 2


class WorkManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("work")

    def fatigue_config(self) -> dict:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        fatigue = runtime.get("fatigue", {}) if isinstance(runtime, dict) else {}
        return {
            "rest_fatigue_threshold": as_float(
                get_path(fatigue, "rest_fatigue_threshold", 0.72), 0.72
            ),
            "rest_energy_threshold": as_float(
                get_path(fatigue, "rest_energy_threshold", 0.28), 0.28
            ),
            "rest_debt_threshold": as_float(
                get_path(fatigue, "rest_debt_threshold", 0.68), 0.68
            ),
            "max_work_streak": as_int(get_path(fatigue, "max_work_streak", 3), 3),
            "natural_recovery_quality": as_float(
                get_path(fatigue, "natural_recovery_quality", 0.08), 0.08
            ),
            "forced_recovery_quality": as_float(
                get_path(fatigue, "forced_recovery_quality", 0.26), 0.26
            ),
            "deep_recovery_quality": as_float(
                get_path(fatigue, "deep_recovery_quality", 0.34), 0.34
            ),
        }

    def ensure_defaults(self) -> None:
        default_templates = [self._normalize_template(item) for item in WORK_TEMPLATES]
        skip_sigs = {(item["kind"], item["title"]) for item in default_templates}
        merge_templates(
            self.store,
            ["work", "templates.json"],
            default_templates,
            self._normalize_template,
            _looks_corrupt,
            skip_sigs,
        )

        self.store.ensure_json(
            "work",
            "fatigue_state.json",
            default={
                "rest_debt": 0.0,
                "work_streak": 0,
                "last_work_date": "",
                "last_recovery_date": "",
                "rest_days": 0,
            },
        )
        self.store.ensure_json("work", "fatigue_history.json", default=[])
        self.store.ensure_json("work", "rest_log.json", default=[])

    def work_templates(self) -> list[dict]:
        self.ensure_defaults()
        rows = self.store.read_json("work", "templates.json", default=[])
        if not isinstance(rows, list):
            return [self._normalize_template(item) for item in WORK_TEMPLATES]
        templates = [
            self._normalize_template(row)
            for row in rows
            if isinstance(row, dict) and not _looks_corrupt(row)
        ]
        return templates or [self._normalize_template(item) for item in WORK_TEMPLATES]

    def work_probability(self, state: WorldState) -> float:
        money_need = max(0.0, 0.65 - state.financial_security)
        fatigue_penalty = state.work_fatigue * 0.45
        autonomy_penalty = max(0.0, state.autonomy_need - 0.75) * 0.22
        reputation_bonus = state.reputation * 0.18
        value = (
            0.12
            + money_need * 0.62
            + reputation_bonus
            - fatigue_penalty
            - autonomy_penalty
        )
        if self.should_rest(state):
            value -= 0.35
        return round(max(0.03, min(0.82, value)), 3)

    def choose_template(self, state: WorldState) -> dict:
        templates = self.work_templates()
        if self.should_rest(state) or state.work_fatigue > 0.65:
            templates.sort(
                key=lambda t: (
                    float(t.get("fatigue", 0.1) or 0.1),
                    -float(t.get("income", 0) or 0),
                )
            )
        elif state.financial_security < 0.35:
            templates.sort(
                key=lambda t: (
                    float(t.get("income", 0) or 0)
                    / max(0.1, float(t.get("fatigue", 0.1) or 0.1))
                ),
                reverse=True,
            )
        else:
            templates.sort(
                key=lambda t: (
                    t.get("kind") in ("teaching", "sheet_music", "instrument_assist"),
                    -float(t.get("fatigue", 0.1) or 0.1),
                ),
                reverse=True,
            )
        return templates[0]

    def generate_work_opportunity(self, date: str, state: WorldState) -> Opportunity:
        template = self.choose_template(state)
        title = str(template.get("title") or "临时自由工作")
        income = float(template.get("income", 0) or 0)
        fatigue = float(template.get("fatigue", 0.1) or 0.1)
        skills = self.store.read_json("music", "skills.json", default={})
        if skills:
            violin_skill = float(skills.get("violin_skill", 50))
            income *= 1.0 + max(0, (violin_skill - 50) / 50 * 1.0)
            if violin_skill >= 70 and random.random() < 0.3:
                title = "独奏会短演出"
                income = max(income, 5000)
                template["kind"] = "performance"
        return Opportunity(
            id=stable_id("work", date, title),
            title=title,
            kind=str(template.get("kind") or "freelance"),
            starts_at=date,
            expires_at=date,
            income=income,
            fatigue=fatigue,
            desire=max(0.15, 0.55 - state.work_fatigue * 0.4),
            pressure=self.work_probability(state),
            source="work_manager",
            description=str(template.get("description") or ""),
        )

    def generate_emergency_job(self, date: str, balance: float) -> Opportunity | None:
        """余额不足时生成紧急低疲劳工作（Task 2）。"""
        SAFETY_RESERVE = 60_000.0
        if balance >= SAFETY_RESERVE * 0.5:
            return None
        # 冷却检查
        recent = self._recent_emergency_jobs()
        if recent:
            return None
        templates = [
            ("线上录音频活", 800, "瑶瑶说线上有个录音频的活，按小时算，不用出门"),
            ("帮忙改几份试卷", 600, "江尽老师问能不能帮忙改几份试卷，可以在家做"),
            ("短录音配音", 1200, "陈理人转发了一个短录音的活，配音用，不累"),
            ("旧琴试音", 900, "旧琴坊段宏说有把琴需要试音，给点辛苦费"),
            ("代两节音乐课", 1500, "巷口小学问能不能代两节音乐课，课时费不高但近"),
        ]
        import random

        title, income, desc = random.choice(templates)
        opp = Opportunity(
            id=stable_id("emergency", date, title),
            title=title,
            kind="emergency",
            starts_at=date,
            expires_at=date,
            income=income,
            fatigue=0.05,
            desire=0.85,
            pressure=0.05,
            source="work_emergency",
            description=desc,
        )
        self.store.write_json(
            "work", "last_emergency_job.json", data={"date": date, "title": title}
        )
        return opp

    def _recent_emergency_jobs(self) -> list:
        from datetime import datetime, timedelta

        data = self.store.read_json("work", "last_emergency_job.json", default={})
        if not data:
            return []
        last = str(data.get("date", ""))
        if not last:
            return []
        try:
            gap = (datetime.now() - datetime.strptime(last, "%Y-%m-%d")).days
            if gap < 3:
                return [data]
        except:
            pass
        return []

    def apply_work_fatigue(
        self,
        state: WorldState,
        fatigue: float,
        date: str | None = None,
        source: str = "",
    ) -> WorldState:
        self.ensure_defaults()
        state.work_fatigue = round(max(0.0, min(1.0, state.work_fatigue + fatigue)), 3)
        state.energy = round(max(0.0, min(1.0, state.energy - fatigue * 0.7)), 3)
        if date:
            data = self.store.read_json("work", "fatigue_state.json", default={})
            last_work_date = data.get("last_work_date", "")
            if last_work_date == date:
                streak = int(data.get("work_streak", 0) or 0)
            elif self._is_next_day(last_work_date, date):
                streak = int(data.get("work_streak", 0) or 0) + 1
            else:
                streak = 1
            rest_debt = round(
                float(data.get("rest_debt", 0) or 0) + fatigue * (1.0 + streak * 0.12),
                3,
            )
            data.update(
                {
                    "rest_debt": min(1.5, rest_debt),
                    "work_streak": streak,
                    "last_work_date": date,
                }
            )
            self.store.write_json("work", "fatigue_state.json", data=data)
            self.store.append_unique_list_item(
                "work",
                "fatigue_history.json",
                item={
                    "id": stable_id(date, "work_fatigue", source, fatigue),
                    "date": date,
                    "source": source,
                    "fatigue_delta": round(fatigue, 3),
                    "work_fatigue": state.work_fatigue,
                    "energy": state.energy,
                    "work_streak": streak,
                    "rest_debt": data["rest_debt"],
                },
            )
            state.flags["work_streak"] = streak
            state.flags["rest_debt"] = data["rest_debt"]
            state.flags["last_work_date"] = date
            cfg = self.fatigue_config()
            if (
                state.work_fatigue >= cfg["rest_fatigue_threshold"]
                or data["rest_debt"] >= cfg["rest_debt_threshold"]
                or streak >= cfg["max_work_streak"]
            ):
                state.flags["rest_priority_until"] = self._add_days(date, 1)
                state.flags["rest_reason"] = "工作疲劳已经积累，需要留白。"
        return state

    def recover(self, state: WorldState, rest_quality: float = 0.15) -> WorldState:
        state.work_fatigue = round(max(0.0, state.work_fatigue - rest_quality), 3)
        state.energy = round(min(1.0, state.energy + rest_quality * 0.8), 3)
        return state

    def apply_daily_recovery(
        self, date: str, state: WorldState
    ) -> tuple[WorldState, dict]:
        self.ensure_defaults()
        data = self.store.read_json("work", "fatigue_state.json", default={})
        if data.get("last_recovery_date") == date:
            return state, {
                "date": date,
                "applied": False,
                "reason": "already_recovered",
            }

        rest_debt = float(data.get("rest_debt", 0) or 0)
        work_streak = int(data.get("work_streak", 0) or 0)
        forced_rest = self.should_rest(state, data)
        cfg = self.fatigue_config()
        rest_quality = cfg["natural_recovery_quality"]
        reason = "自然恢复"
        if forced_rest:
            rest_quality = cfg["forced_recovery_quality"]
            if state.work_fatigue >= min(
                0.98, cfg["rest_fatigue_threshold"] + 0.14
            ) or rest_debt >= max(1.0, cfg["rest_debt_threshold"] + 0.32):
                rest_quality = cfg["deep_recovery_quality"]
            reason = "疲劳或连续工作触发留白"

        before = {
            "work_fatigue": state.work_fatigue,
            "energy": state.energy,
            "rest_debt": rest_debt,
            "work_streak": work_streak,
        }
        state = self.recover(state, rest_quality)
        rest_debt = round(max(0.0, rest_debt - rest_quality * 1.25), 3)

        data["rest_debt"] = rest_debt
        data["last_recovery_date"] = date
        if forced_rest:
            data["rest_days"] = int(data.get("rest_days", 0) or 0) + 1
            data["work_streak"] = 0
            state.flags["work_streak"] = 0
            state.flags["rest_priority_until"] = date
            state.flags["rest_reason"] = reason
        elif self._date_lte(str(state.flags.get("rest_priority_until", "")), date):
            state.flags.pop("rest_priority_until", None)
            state.flags.pop("rest_reason", None)

        state.flags["rest_debt"] = rest_debt
        record = {
            "id": stable_id(
                date, "daily_recovery", before["work_fatigue"], rest_quality
            ),
            "date": date,
            "applied": True,
            "forced_rest": forced_rest,
            "reason": reason,
            "rest_quality": round(rest_quality, 3),
            "before": before,
            "after": {
                "work_fatigue": state.work_fatigue,
                "energy": state.energy,
                "rest_debt": rest_debt,
                "work_streak": data.get("work_streak", work_streak),
            },
        }
        self.store.write_json("work", "fatigue_state.json", data=data)
        self.store.append_unique_list_item("work", "rest_log.json", item=record)
        return state, record

    def should_rest(self, state: WorldState, fatigue_state: dict | None = None) -> bool:
        fatigue_state = fatigue_state or self.store.read_json(
            "work", "fatigue_state.json", default={}
        )
        cfg = self.fatigue_config()
        return (
            state.work_fatigue >= cfg["rest_fatigue_threshold"]
            or state.energy <= cfg["rest_energy_threshold"]
            or float(
                fatigue_state.get("rest_debt", state.flags.get("rest_debt", 0)) or 0
            )
            >= cfg["rest_debt_threshold"]
            or int(
                fatigue_state.get("work_streak", state.flags.get("work_streak", 0)) or 0
            )
            >= cfg["max_work_streak"]
        )

    def fatigue_context(self) -> dict:
        self.ensure_defaults()
        return self.store.read_json("work", "fatigue_state.json", default={})

    def _is_next_day(self, start: str, end: str) -> bool:
        if not start or not end:
            return False
        try:
            return (
                datetime.strptime(end, "%Y-%m-%d")
                - datetime.strptime(start, "%Y-%m-%d")
            ).days == 1
        except ValueError:
            return False

    def _date_lte(self, maybe_date: str, date: str) -> bool:
        if not maybe_date or not date:
            return False
        try:
            return datetime.strptime(maybe_date, "%Y-%m-%d") <= datetime.strptime(
                date, "%Y-%m-%d"
            )
        except ValueError:
            return False

    def _add_days(self, date: str, days: int) -> str:
        try:
            return (
                datetime.strptime(date, "%Y-%m-%d") + timedelta(days=days)
            ).strftime("%Y-%m-%d")
        except ValueError:
            return date

    def _normalize_template(self, row: dict) -> dict:
        item = dict(row)
        title = str(item.get("title") or "临时自由工作").strip()
        kind = str(item.get("kind") or "freelance").strip()
        item["id"] = str(
            item.get("id") or stable_id("work_template", kind, title, length=12)
        )
        item["kind"] = kind
        item["title"] = title
        try:
            item["income"] = float(item.get("income", 0) or 0)
        except (TypeError, ValueError):
            item["income"] = 0.0
        try:
            item["fatigue"] = float(item.get("fatigue", 0.1) or 0.1)
        except (TypeError, ValueError):
            item["fatigue"] = 0.1
        item["description"] = str(item.get("description") or "")
        return item
