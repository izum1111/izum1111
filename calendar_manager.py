"""
日程表管理 v2.0
1. 空日程表 2026-06-01 → 2027-06-01
2. 从事件库随机抽模板生成多日事件
3. 事件按 phase ratio 分配到具体日期
4. 可视化查看
"""

import json, os, random, math
from datetime import datetime, timedelta

EVENT_SOURCES = (
    "久别重逢",
    "返回旧港",
    "旅店借住",
    "小演出",
    "看乐谱",
    "旧友赠礼",
    "路过偶遇",
)
MODERN_EVENT_TYPES = {
    "演出",
    "巡演",
    "长途旅行",
    "驻留创作",
    "教学",
    "静养",
    "整理",
    "节庆",
    "零散事件",
}
FORBIDDEN_EVENT_MARKERS = (
    "残星会",
    "残像",
    "彼岸空间",
    "右眼里的",
    "频率神殿",
    "频率异常",
    "陨石",
    "乌洛波洛",
    "失亡彼岸",
    "神殿台阶",
)


class CalendarManager:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.calendar_path = os.path.join(data_dir, "calendar.json")
        self.library_path = os.path.join(data_dir, "event_library.json")
        self._init_calendar()

    # ==================== 日历 CRUD ====================

    def _init_calendar(self):
        if os.path.exists(self.calendar_path):
            return
        data = {"start": "2026-06-01", "end": "2027-06-01", "dates": {}}
        os.makedirs(self.data_dir, exist_ok=True)
        self._save(data)

    def _load(self) -> dict:
        with open(self.calendar_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _save(self, data: dict):
        with open(self.calendar_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def in_range(self, date: str) -> bool:
        data = self._load()
        return data["start"] <= date <= data["end"]

    def add_event(
        self,
        date: str,
        name: str,
        description: str = "",
        event_type: str = "custom",
        context: dict = None,
    ) -> bool:
        if not self.in_range(date):
            return False
        data = self._load()
        data["dates"].setdefault(date, [])
        ev = {
            "name": name,
            "type": event_type,
            "description": description,
            "added_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        if context:
            ev["context"] = context
        data["dates"][date].append(ev)
        self._save(data)
        return True

    def remove_event(self, date: str, index: int) -> bool:
        data = self._load()
        if date not in data["dates"] or index < 0 or index >= len(data["dates"][date]):
            return False
        data["dates"][date].pop(index)
        if not data["dates"][date]:
            del data["dates"][date]
        self._save(data)
        return True

    def get_events(self, date: str) -> list:
        data = self._load()
        return data.get("dates", {}).get(date, [])

    # ==================== 事件库随机生成 ====================

    def _load_library(self) -> list:
        with open(self.library_path, "r", encoding="utf-8") as f:
            templates = json.load(f)["templates"]
        return [template for template in templates if self._template_allowed(template)]

    def _template_allowed(self, template: dict) -> bool:
        if template.get("type") not in MODERN_EVENT_TYPES:
            return False
        text = json.dumps(template, ensure_ascii=False)
        return not any(marker in text for marker in FORBIDDEN_EVENT_MARKERS)

    def list_templates(self) -> list:
        """列出库中所有事件模板"""
        templates = self._load_library()
        result = []
        for t in templates:
            result.append(
                {
                    "id": t["id"],
                    "type": t["type"],
                    "days": f"{t['min_days']}-{t['max_days']}天",
                    "phases": list(t["phases"].keys()),
                    "name_pool": t["name_pool"][:3],
                }
            )
        return result

    def generate_event(
        self, start_date: str, days: int = None, event_type: str = None
    ) -> str | None:
        """
        从事件库随机选模板 + 生成每日详情写入日历。
        days: 指定天数。不指定则从模板 min-max 范围随机。
        event_type: 指定类型（如 "巡演"）。不指定则随机。
        返回生成的日程简述。
        """
        templates = self._load_library()

        # 过滤
        candidates = templates
        if event_type:
            candidates = [t for t in candidates if t["type"] == event_type]
        if not candidates:
            candidates = templates
        if days:
            candidates = [
                t for t in candidates if t["min_days"] <= days <= t["max_days"]
            ]
        if not candidates:
            # 找最近天数匹配
            candidates = sorted(
                templates,
                key=lambda t: abs((t["min_days"] + t["max_days"]) / 2 - (days or 3)),
            )
            candidates = candidates[:3]
        template = random.choice(candidates)

        # 确定实际天数
        if days:
            actual_days = days
        else:
            actual_days = random.randint(template["min_days"], template["max_days"])

        # 选事件名
        name = random.choice(template["name_pool"])

        # 分配各 phase 的天数
        phases = template["phases"]
        total_ratio = sum(p["ratio"] for p in phases.values())
        allocations = {}
        remaining = actual_days
        phase_names = list(phases.keys())

        for i, pkey in enumerate(phase_names):
            if i == len(phase_names) - 1:
                allocations[pkey] = remaining
            else:
                alloc = max(1, round(phases[pkey]["ratio"] / total_ratio * actual_days))
                alloc = min(alloc, remaining - (len(phase_names) - i - 1))
                allocations[pkey] = alloc
                remaining -= alloc

        # 生成每日详情并写入日历
        current_date = datetime.strptime(start_date, "%Y-%m-%d")
        results = []

        for pkey in phase_names:
            phase = phases[pkey]
            days_for_phase = allocations.get(pkey, 1)
            descs = phase.get("descriptions", [])
            moods = phase.get("moods", [])
            encounters = phase.get("encounters", [])
            thoughts = phase.get("thoughts", [])

            for d in range(days_for_phase):
                date_str = current_date.strftime("%Y-%m-%d")
                if not self.in_range(date_str):
                    current_date += timedelta(days=1)
                    continue

                desc = random.choice(descs) if descs else ""
                mood_str = random.choice(moods) if moods else ""
                encounter_str = ""
                if encounters and random.random() < 0.5:
                    encounter_str = random.choice(encounters)
                thought_str = ""
                if thoughts and random.random() < 0.3:
                    thought_str = random.choice(thoughts)

                day_label = f"第{d + 1}天" if days_for_phase > 1 else ""
                full_desc = f"{name} — {phase['label']} {day_label}".strip()

                # Add as extra context hints for diary generator
                short_desc = f"第{d + 1}天" if days_for_phase > 1 else ""
                if encounter_str:
                    short_desc += f" | 可能偶遇: {encounter_str[:40]}"
                short_desc = short_desc.strip("| ")

                context = {
                    "mood": mood_str if mood_str else desc,
                }
                if encounter_str:
                    context["encounter_hint"] = encounter_str
                if thought_str:
                    context["thought_hint"] = thought_str

                self.add_event(
                    date_str,
                    f"{name} — {phase['label']} {day_label}".strip(),
                    short_desc,
                    template["type"],
                    context=context,
                )

                results.append(f"{date_str}: {full_desc}")
                current_date += timedelta(days=1)

        return "\n".join(results)

    # ==================== 可视化 ====================

    def view_month(self, year: int, month: int) -> str:
        from calendar import monthrange

        data = self._load()
        days_in_month = monthrange(year, month)[1]
        lines = [f"\n{year}年{month}月", "一  二  三  四  五  六  日"]
        line = ""
        first_wd = monthrange(year, month)[0] + 0
        for _ in range(first_wd):
            line += "    "
        for day in range(1, days_in_month + 1):
            ds = f"{year}-{month:02d}-{day:02d}"
            ev = data.get("dates", {}).get(ds, [])
            if ev:
                line += f"[{len(ev)}]{' ' * (2 - len(str(len(ev))))}"
            else:
                line += f" {day} "
            if (first_wd + day) % 7 == 0:
                lines.append(line)
                line = ""
        if line.strip():
            lines.append(line)

        lines.append("\n事件列表 ([N]=当日事件数):")
        has = False
        for day in range(1, days_in_month + 1):
            ds = f"{year}-{month:02d}-{day:02d}"
            ev = data.get("dates", {}).get(ds, [])
            if ev:
                has = True
                lines.append(f"\n  {month:02d}-{day:02d}:")
                for i, e in enumerate(ev):
                    lines.append(f"    [{i}] {e['name']} ({e['type']})")
                    if e.get("description"):
                        lines.append(f"        {e['description'][:80]}")
        if not has:
            lines.append("\n本月暂无事件")
        return "\n".join(lines)

    def view_week(self, date_str: str = None) -> str:
        target = datetime.strptime(date_str, "%Y-%m-%d") if date_str else datetime.now()
        wd = target.weekday()
        mon = target - timedelta(days=wd)
        data = self._load()
        lines = [f"\n{mon.strftime('%Y-%m-%d')} 这一周:", ""]
        for i in range(7):
            d = mon + timedelta(days=i)
            ds = d.strftime("%Y-%m-%d")
            day_names = ["一", "二", "三", "四", "五", "六", "日"]
            marker = "→" if ds == target.strftime("%Y-%m-%d") else " "
            ev = data.get("dates", {}).get(ds, [])
            if ev:
                names = " | ".join(e["name"] for e in ev)
                lines.append(f" {marker} {ds} ({day_names[i]}): {names}")
            else:
                lines.append(f" {marker} {ds} ({day_names[i]}): —")
        return "\n".join(lines)

    def get_active_event_for_injection(self, date: str) -> dict | None:
        """返回当日事件摘要，供群昵称和状态辅助读取。schedule 条目优先。"""
        events = self.get_events(date)
        if not events:
            return None
        # schedule 条目优先——它们有 phase/mood 等完整字段
        for ev in events:
            if ev.get("type") == "schedule":
                return {
                    "event_name": ev.get("name", ""),
                    "event_type": ev.get("type", ""),
                    "phase": ev.get("phase", ""),
                    "mood": ev.get("mood", ""),
                    "encounter_hint": ev.get("encounter_hint"),
                    "thought_hint": ev.get("thought_hint"),
                    "location_override": ev.get("location_override"),
                }
        ev = events[0]
        ctx = ev.get("context", {})
        full_name = ev.get("name", "")
        phase_label = ""
        if " — " in full_name:
            after_dash = full_name.split(" — ", 1)[1]
            phase_label = after_dash.split(" ")[0] if after_dash else ""
        return {
            "event_name": full_name,
            "event_type": ev.get("type", ""),
            "phase": phase_label,
            "mood": ctx.get("mood", ""),
            "encounter_hint": ctx.get("encounter_hint"),
            "thought_hint": ctx.get("thought_hint"),
        }

    def get_calendar_context_for_diary(self, date: str) -> str | None:
        """给日记生成提供当天日程上下文"""
        events = self.get_events(date)
        if not events:
            return None
        parts = []
        for ev in events:
            p = f"日程事件: {ev['name']}——{ev.get('description', '')}"
            ctx = ev.get("context", {})
            if ctx.get("mood"):
                p += f"\n  心情底色: {ctx['mood']}"
            if ctx.get("encounter_hint"):
                p += f"\n  偶遇: {ctx['encounter_hint']}"
            if ctx.get("thought_hint"):
                p += f"\n  思绪: {ctx['thought_hint']}"
            phase = ev.get("phase", "")
            if phase:
                p += f"\n  阶段: {phase}"
            parts.append(p)
        parts.append(
            "以上是今日的日程提示，不是剧本。语境、心情、偶遇、思绪只是线索——你可以部分遵循也可以偏离。用你自己的语气叙述今天的经历，不要复述上面的描述。"
        )
        return "\n".join(parts)

    # ==================== 日程注册（ScheduleManager ↔ Calendar 桥接）====================

    def register_schedule_dates(self, entry) -> int:
        """将 ScheduleEntry 的所有日期注册到 Calendar。返回注册天数。"""
        data = self._load()
        count = 0
        start = datetime.strptime(entry.start_date, "%Y-%m-%d")
        for day_idx, plan in enumerate(entry.daily_plans):
            dt = start + timedelta(days=day_idx)
            date_str = dt.strftime("%Y-%m-%d")
            if not self.in_range(date_str):
                continue
            data["dates"].setdefault(date_str, [])
            # 去重：清除同一 schedule_id 的旧条目
            data["dates"][date_str] = [
                e
                for e in data["dates"][date_str]
                if e.get("schedule_id") != entry.event_id
            ]
            ev = {
                "name": entry.name,
                "type": "schedule",
                "schedule_id": entry.event_id,
                "day_number": day_idx + 1,
                "total_days": entry.days,
                "description": plan.get("description", ""),
                "phase": plan.get("phase", ""),
                "phase_label": plan.get("phase_label", ""),
                "mood": plan.get("mood", ""),
                "encounter_hint": plan.get("encounter_hint"),
                "thought_hint": plan.get("thought_hint"),
                "is_first_day": day_idx == 0,
                "is_last_day": day_idx == entry.days - 1,
                "added_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            data["dates"][date_str].append(ev)
            count += 1
        self._save(data)
        return count

    def unregister_schedule_dates(self, schedule_id: str) -> int:
        """清除 Calendar 上属于某个 schedule_id 的所有条目。返回清除天数。"""
        data = self._load()
        count = 0
        for date_str in list(data.get("dates", {}).keys()):
            before = len(data["dates"][date_str])
            data["dates"][date_str] = [
                e
                for e in data.get("dates", {}).get(date_str, [])
                if e.get("schedule_id") != schedule_id
            ]
            removed = before - len(data["dates"][date_str])
            count += removed
            if not data["dates"][date_str]:
                del data["dates"][date_str]
        self._save(data)
        return count

    def get_active_schedule(self, date: str) -> dict | None:
        """获取某天的活动日程（首个 type=schedule 的条目）。"""
        for e in self.get_events(date):
            if e.get("type") == "schedule":
                return e
        return None

    def has_active_schedule(self, date: str) -> bool:
        return self.get_active_schedule(date) is not None
