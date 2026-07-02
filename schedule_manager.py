"""
日程表管理模块 v1.0
从事件模板库生成具体日程，管理日程的CRUD，为日记生成提供日程上下文。
"""

import json
import os
import random
from datetime import datetime, timedelta
from typing import Optional

MODERN_TEMPLATE_TYPES = {"concert", "festival", "guest_conduct", "travel"}
FORBIDDEN_TEMPLATE_MARKERS = (
    "残星会",
    "残像",
    "彼岸空间",
    "右眼里的",
    "频率",
    "陨石",
    "乌洛波洛",
    "失亡彼岸",
    "神殿",
    "小镇最后一天",
)


class ScheduleEntry:
    """单个日程条目"""

    def __init__(
        self,
        event_id: str,
        name: str,
        event_type: str,
        start_date: str,
        daily_plans: list,
        notes: str = "",
        auto_generated: bool = False,
    ):
        self.event_id = event_id
        self.name = name
        self.event_type = event_type
        self.start_date = start_date
        self.days = len(daily_plans)
        self.daily_plans = daily_plans
        self.notes = notes
        self.auto_generated = auto_generated

    @property
    def end_date(self):
        start = datetime.strptime(self.start_date, "%Y-%m-%d")
        return (start + timedelta(days=self.days - 1)).strftime("%Y-%m-%d")

    def contains_date(self, date: str) -> bool:
        return self.start_date <= date <= self.end_date

    def get_plan_for_date(self, date: str) -> Optional[dict]:
        if not self.contains_date(date):
            return None
        day_index = (
            datetime.strptime(date, "%Y-%m-%d")
            - datetime.strptime(self.start_date, "%Y-%m-%d")
        ).days
        if 0 <= day_index < len(self.daily_plans):
            plan = self.daily_plans[day_index].copy()
            plan["day_number"] = day_index + 1
            plan["total_days"] = self.days
            plan["is_first_day"] = day_index == 0
            plan["is_last_day"] = day_index == self.days - 1
            plan["event_name"] = self.name
            plan["event_type"] = self.event_type
            plan["event_id"] = self.event_id
            return plan
        return None

    def to_dict(self):
        return {
            "event_id": self.event_id,
            "name": self.name,
            "event_type": self.event_type,
            "start_date": self.start_date,
            "days": self.days,
            "daily_plans": self.daily_plans,
            "notes": self.notes,
            "auto_generated": self.auto_generated,
        }

    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            event_id=data["event_id"],
            name=data["name"],
            event_type=data["event_type"],
            start_date=data["start_date"],
            daily_plans=data["daily_plans"],
            notes=data.get("notes", ""),
            auto_generated=data.get("auto_generated", False),
        )


class ScheduleManager:
    """日程表管理器"""

    def __init__(self, data_dir: str, calendar_manager=None):
        self.data_dir = data_dir
        self.schedule_dir = os.path.join(data_dir, "schedule")
        self.template_path = os.path.join(data_dir, "schedule_templates.json")
        self.calendar_manager = calendar_manager
        os.makedirs(self.schedule_dir, exist_ok=True)
        self.schedules: list[ScheduleEntry] = []
        self.templates: list[dict] = []
        self._load_templates()
        self._load_schedules()

    # ==================== CRUD ====================

    def add_schedule(
        self,
        name: str,
        event_type: str,
        start_date: str,
        daily_plans: list,
        notes: str = "",
        auto_generated: bool = False,
    ) -> ScheduleEntry:
        ts = datetime.now().strftime("%Y%m%d%H%M%S")
        rand = random.randint(100, 999)
        event_id = f"evt_{ts}_{rand}"
        entry = ScheduleEntry(
            event_id=event_id,
            name=name,
            event_type=event_type,
            start_date=start_date,
            daily_plans=daily_plans,
            notes=notes,
            auto_generated=auto_generated,
        )
        self.schedules.append(entry)
        self._save_entry(entry)
        # 自动同步到 Calendar 总登记台
        if self.calendar_manager:
            self.calendar_manager.register_schedule_dates(entry)
        return entry

    def get_schedule(self, event_id: str) -> Optional[ScheduleEntry]:
        for s in self.schedules:
            if s.event_id == event_id:
                return s
        return None

    def delete_schedule(self, event_id: str) -> bool:
        entry = self.get_schedule(event_id)
        if not entry:
            return False
        # 先从 Calendar 清除
        if self.calendar_manager:
            self.calendar_manager.unregister_schedule_dates(event_id)
        fp = os.path.join(self.schedule_dir, f"{event_id}.json")
        if os.path.exists(fp):
            os.remove(fp)
        self.schedules = [s for s in self.schedules if s.event_id != event_id]
        return True

    def update_schedule(self, event_id: str, **kwargs) -> bool:
        entry = self.get_schedule(event_id)
        if not entry:
            return False
        daily_plans_changed = "daily_plans" in kwargs
        for key, value in kwargs.items():
            if hasattr(entry, key) and key != "event_id":
                setattr(entry, key, value)
        self._save_entry(entry)
        # 每天计划变了需要重新同步 Calendar
        if daily_plans_changed and self.calendar_manager:
            self.calendar_manager.unregister_schedule_dates(event_id)
            self.calendar_manager.register_schedule_dates(entry)
        return True

    def get_active_on_date(self, date: str) -> Optional[ScheduleEntry]:
        """获取指定日期正在进行的日程"""
        for s in self.schedules:
            if s.contains_date(date):
                return s
        return None

    def get_schedules_in_range(
        self, date_from: str = None, date_to: str = None
    ) -> list:
        result = self.schedules
        if date_from:
            result = [s for s in result if s.end_date >= date_from]
        if date_to:
            result = [s for s in result if s.start_date <= date_to]
        result.sort(key=lambda x: x.start_date)
        return result

    def get_all_schedules(self) -> list:
        self.schedules.sort(key=lambda x: x.start_date, reverse=True)
        return self.schedules

    # ==================== 自动从模板生成 ====================

    def auto_generate(
        self, year: int = None, month: int = None, count: int = 3
    ) -> list:
        """为指定月份从模板库随机生成日程"""
        now = datetime.now()
        if year is None:
            year = now.year
        if month is None:
            month = now.month

        if not self.templates:
            return []

        days_in_month = {
            1: 31,
            2: 28,
            3: 31,
            4: 30,
            5: 31,
            6: 30,
            7: 31,
            8: 31,
            9: 30,
            10: 31,
            11: 30,
            12: 31,
        }.get(month, 30)
        if month == 2 and year % 4 == 0:
            days_in_month = 29

        generated = []
        used_dates = set()

        for _ in range(count):
            template = random.choice(self.templates)
            duration = random.randint(template["min_days"], template["max_days"])

            # Avoid overlapping with existing schedules
            max_attempts = 20
            start_day = None
            for _ in range(max_attempts):
                candidate = random.randint(1, max(1, days_in_month - duration + 1))
                date_range = set()
                for d in range(duration):
                    dt = datetime(year, month, candidate) + timedelta(days=d)
                    date_range.add(dt.strftime("%Y-%m-%d"))
                if not date_range & used_dates:
                    start_day = candidate
                    used_dates |= date_range
                    break

            if start_day is None:
                continue

            start_date = f"{year}-{month:02d}-{start_day:02d}"
            daily_plans = self._assemble_plans(template, duration)

            # Pick a random name from the name pool
            name = random.choice(template.get("name_pool", [template["id"]]))

            entry = self.add_schedule(
                name=name,
                event_type=template["type"],
                start_date=start_date,
                daily_plans=daily_plans,
                notes=template.get("notes", ""),
                auto_generated=True,
            )
            generated.append(entry)

        return generated

    def _assemble_plans(self, template: dict, duration: int) -> list:
        """根据模板的阶段定义组装每天的计划"""
        phases = template["phases"]
        plans = []

        # Determine how many days each phase gets
        phase_allocation = self._allocate_phases(phases, duration)

        day_idx = 0
        for phase_key, phase_days in phase_allocation:
            phase = phases[phase_key]
            for d in range(phase_days):
                plan = {
                    "day": day_idx + 1,
                    "phase": phase_key,
                    "phase_label": phase.get("label", phase_key),
                    "description": random.choice(phase.get("descriptions", ["..."])),
                    "mood": random.choice(phase.get("moods", ["平静"])),
                    "encounter_hint": random.choice(phase.get("encounters", [None])),
                    "thought_hint": random.choice(phase.get("thoughts", [None])),
                }
                plans.append(plan)
                day_idx += 1

        return plans

    def _allocate_phases(self, phases: dict, total_days: int) -> list:
        """分配每个阶段的天数"""
        allocation = []
        phase_keys = list(phases.keys())

        # Calculate fixed days
        fixed_days = 0
        dynamic_phases = []
        for key in phase_keys:
            phase = phases[key]
            w = phase.get("weight", 1)
            if isinstance(w, int):
                fixed_days += w
                allocation.append((key, w))
            else:
                dynamic_phases.append(key)

        # Remaining days go to dynamic phases
        remaining = max(0, total_days - fixed_days)
        if dynamic_phases:
            per_phase = remaining // len(dynamic_phases)
            extra = remaining % len(dynamic_phases)
            for i, key in enumerate(dynamic_phases):
                days_for_phase = per_phase + (1 if i < extra else 0)
                allocation.append((key, max(1, days_for_phase)))

        # If total allocated exceeds total_days, trim from the end
        current_total = sum(d for _, d in allocation)
        while current_total > total_days and allocation:
            key, days = allocation[-1]
            if days > 1:
                allocation[-1] = (key, days - 1)
                current_total -= 1
            else:
                # Remove the phase entirely if it's a dynamic one
                if key in dynamic_phases:
                    allocation.pop()
                    current_total -= 1
                else:
                    break

        # Ensure we have exactly total_days
        current_total = sum(d for _, d in allocation)
        if current_total < total_days and allocation:
            # Add extra day to the last phase
            key, days = allocation[-1]
            allocation[-1] = (key, days + (total_days - current_total))

        return allocation

    # ==================== 日程上下文（给日记用）====================

    def get_schedule_context_for_date(self, date: str) -> Optional[dict]:
        """获取指定日期的日程上下文，供日记生成器使用"""
        entry = self.get_active_on_date(date)
        if not entry:
            return None

        plan = entry.get_plan_for_date(date)
        if not plan:
            return None

        # Build context string for diary generation
        context = {
            "has_schedule": True,
            "event_name": plan["event_name"],
            "event_type": plan["event_type"],
            "phase": plan["phase"],
            "phase_label": plan["phase_label"],
            "day_number": plan["day_number"],
            "total_days": plan["total_days"],
            "is_first_day": plan["is_first_day"],
            "is_last_day": plan["is_last_day"],
            "description": plan["description"],
            "mood": plan["mood"],
            "encounter_hint": plan.get("encounter_hint"),
            "thought_hint": plan.get("thought_hint"),
        }

        # Add narrative context based on position in event
        if plan["is_first_day"]:
            context["narrative_position"] = "这是事件的第一天，重点写准备、期待、或紧张"
        elif plan["is_last_day"]:
            context["narrative_position"] = "这是事件的最后一天，重点写收尾、反思、告别"
        else:
            if plan["day_number"] == 2:
                context["narrative_position"] = "事件刚开始不久，重点写适应、投入、发现"
            elif plan["day_number"] == plan["total_days"] - 1:
                context["narrative_position"] = "接近尾声，重点写回顾、留恋、总结"
            else:
                context["narrative_position"] = (
                    "事件进行中，重点写日常细节、重复中的变化"
                )

        return context

    # ==================== 模板管理 ====================

    def list_templates(self) -> list:
        """列出所有可用的事件模板"""
        return [
            {
                "id": t["id"],
                "type": t["type"],
                "names": t.get("name_pool", []),
                "days_range": f"{t['min_days']}-{t['max_days']}",
                "phases": list(t["phases"].keys()),
            }
            for t in self.templates
        ]

    def get_template(self, template_id: str) -> Optional[dict]:
        for t in self.templates:
            if t["id"] == template_id:
                return t
        return None

    def _load_templates(self):
        if os.path.exists(self.template_path):
            try:
                with open(self.template_path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                    self.templates = [
                        template
                        for template in data.get("templates", [])
                        if self._template_allowed(template)
                    ]
            except (json.JSONDecodeError, IOError):
                self.templates = []

    def _template_allowed(self, template: dict) -> bool:
        if template.get("type") not in MODERN_TEMPLATE_TYPES:
            return False
        text = json.dumps(template, ensure_ascii=False)
        return not any(marker in text for marker in FORBIDDEN_TEMPLATE_MARKERS)

    # ==================== 持久化 ====================

    def _save_entry(self, entry: ScheduleEntry):
        fp = os.path.join(self.schedule_dir, f"{entry.event_id}.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(entry.to_dict(), f, ensure_ascii=False, indent=2)

    def _load_schedules(self):
        if not os.path.exists(self.schedule_dir):
            return
        for fn in os.listdir(self.schedule_dir):
            if fn.endswith(".json"):
                fp = os.path.join(self.schedule_dir, fn)
                try:
                    with open(fp, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        self.schedules.append(ScheduleEntry.from_dict(data))
                except (json.JSONDecodeError, IOError, KeyError):
                    pass
