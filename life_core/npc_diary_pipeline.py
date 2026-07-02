"""
NPC diary pipeline.

Loads NPC-specific prompt files from prompts/npc/{npc_id}_diary.txt,
fills placeholders with assembled material, calls LLM, saves diaries.
"""

from __future__ import annotations

import json
import os
import random
from datetime import datetime
from pathlib import Path
from typing import Any

from .npc_event_library import NPCEventLibrary, DailyActivityLibrary
from .grid_map import GridMapManager
from .models import NPC
from .npc import NPCManager


# ── 凉的被动破坏模板 ──
_DESTRUCTION_TEMPLATES = [
    ("不小心碰倒了门口的花架", "旁边的老人笑着说：「大象来了，今天日子好。」"),
    ("踩扁了几株刚种好的花", "种花的人看了看说：「没事没事，这是有福气。」"),
    ("尾巴扫翻了路边的一筐果子", "摊主一边捡果子一边说：「哎哟，吉祥哦。」"),
    ("在青石板上留下一个浅浅的脚印", "脚印里积了水，孩子们把它当小池塘玩。"),
    ("把晾着的蓝染布卷了下来", "坊主老太太笑着摇头：「大象也喜欢这个颜色啊。」"),
    ("挤歪了茶摊的几张椅子", "茶客们挪了挪位置继续喝茶，谁也没抱怨。"),
    ("蹭掉了一片墙皮", "墙主人出来看了一眼，说：「这堵墙本来也该修了。」"),
    ("鼻子卷了一下路边的小旗杆——杆子弯了", "旁边的人说：「也算开过光了。」"),
]

# ── 羽墨的观察内容模板（按NPC类型分类）──
_OBSERVATION_TEMPLATES = {
    "flower_related": [
        "看见他对着花说话。声音很轻，花不会回答，但他好像也不需要回答。",
        "在花田的垄沟里趴了一整个下午。他浇水的时候差点浇到我，我躲开了。",
        "他在修剪花枝，被刺扎到手，甩了甩血继续干。好像不知道自己会疼一样。",
    ],
    "horse_related": [
        "那匹棕色的大个子今天又睡过头了。有人在走廊上喊了三遍才有动静。",
        "马场后面的草堆很软。我在那里睡了一觉。醒来的时候他们在训练——她跑起来的时候鬃毛很好看。",
    ],
    "museum_related": [
        "今天又回到博物馆了。储藏室里那条干鱼还在原来的位置。我用爪子碰了一下——真的很硬。",
        "趁管理员不注意钻进储藏室。在标本柜前蹲了一会儿。那条鱼在看着我——不，它没有眼睛。",
    ],
    "general": [
        "他今天出门比平时早。我跟了一段，他买了一杯豆浆和两根油条。然后一天就没什么特别的了。",
        "蹲在屋顶上看他忙了一整天。人类的「忙」看起来总是很重，我只是看着都觉得累。",
        "没什么事发生。今天的人类都很无聊。我在屋顶上睡了大半天。",
    ],
}


def _classify_npc(npc_id: str) -> str:
    if npc_id in ("npc_general_shu",):
        return "flower_related"
    if npc_id in ("npc_all_night_sleeper",):
        return "horse_related"
    if npc_id in ("npc_fish",):
        return "museum_related"
    return "general"


class NPCDiaryPipeline:
    """NPC日记生成管线。"""

    def __init__(
        self,
        data_dir: str | Path,
        prompt_dir: str | Path,
        npc_manager: NPCManager,
        npc_events: NPCEventLibrary,
        daily_activity: DailyActivityLibrary,
        grid_map: GridMapManager,
        diary_generator: Any,
        weather_manager: Any = None,
        rag_store: Any = None,
        snapshot_provider: Any = None,
    ):
        self.data_dir = Path(data_dir)
        self.prompt_dir = Path(prompt_dir) / "npc"
        self.npc_mgr = npc_manager
        self.npc_events = npc_events
        self.daily_activity = daily_activity
        self.grid_map = grid_map
        self.diary_gen = diary_generator
        self.weather = weather_manager
        self.rag_store = rag_store
        self.snapshot_provider = snapshot_provider

        self._diary_root = self.data_dir / "npc_diary"
        self._diary_root.mkdir(parents=True, exist_ok=True)
        self._today_events: dict[str, Any] = {}

    async def generate_daily_diaries(self, date: str) -> dict[str, Any]:
        results: dict[str, Any] = {
            "date": date,
            "generated": [],
            "skipped": [],
            "errors": [],
        }
        self._today_events = {}
        self._tick_world_events(date)
        self._advance_outlines()

        for npc in self.npc_mgr.npcs():
            if npc.sub_type != "important" or not npc.active:
                continue
            if self._has_diary(npc.id, date):
                results["skipped"].append(
                    {"npc_id": npc.id, "reason": "already_exists"}
                )
                continue
            try:
                result = await self.generate_single_diary(npc, date)
                if result:
                    results["generated"].append(result["npc_id"])
                else:
                    results["skipped"].append(
                        {"npc_id": npc.id, "reason": "generation_failed"}
                    )
            except Exception as e:
                results["errors"].append({"npc_id": npc.id, "error": str(e)})
        return results

    async def generate_single_diary(self, npc: NPC, date: str) -> dict | None:
        material = self._build_material(npc, date)
        prompt = self._load_prompt(npc.id)
        if not prompt:
            return None
        weekday = datetime.strptime(date, "%Y-%m-%d").weekday()
        weekday_cn = ["一", "二", "三", "四", "五", "六", "日"][weekday]
        vars_dict = {
            "date": date,
            "weekday": f"星期{weekday_cn}",
            "weather": self._get_weather(date),
            "material": material,
            "location": npc.current_grid or npc.home_grid or "未知",
            "wind": self._get_wind(date),
            "target": self._get_observation_target(npc.id),
            "sleep_status": self._get_sleep_status(npc),
            "schedule": self._get_schedule(npc),
        }
        prompt_filled = self._fill_prompt(prompt, vars_dict)
        diary_text = await self._call_llm(prompt_filled)
        if not diary_text:
            return None
        metadata = {
            "npc_id": npc.id,
            "npc_name": npc.name,
            "date": date,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "outline_consumed": bool(npc.today_outline),
        }
        self._save_diary(npc.id, date, diary_text, metadata)
        if npc.today_outline:
            npc.today_outline = ""
            npc.today_outline_consumed = True
            npc.outline_updated_at = ""
            self.npc_mgr.upsert(npc)
        return {"npc_id": npc.id, "date": date, "content": diary_text}

    # ─── 世界事件 tick ───

    def _tick_world_events(self, date: str) -> None:
        for npc in self.npc_mgr.npcs():
            if not npc.active:
                continue
            if npc.movement_type == "roaming":
                self._move_roaming(npc)
            elif npc.movement_type == "passive":
                self._move_passive(npc, date)

    def _move_roaming(self, npc: NPC) -> None:
        if npc.id == "npc_liang":
            cur = self.grid_map.get_roaming_position(npc.id) or "0,0"
            if random.random() < 0.6:
                steps = random.randint(1, 3)
                for _ in range(steps):
                    new_ = self.grid_map.move_random_adjacent(npc.id)
                    if new_:
                        cur = new_
            self.grid_map.set_npc_position(npc.id, cur)
            npc.current_grid = cur
            self._append_roam_history(npc, cur)
            if random.random() < 0.2:
                cell = self.grid_map.get_cell_by_coord(cur)
                dmg, react = random.choice(_DESTRUCTION_TEMPLATES)
                self._today_events["liang_destruction"] = {
                    "location": cell["name"] if cell else cur,
                    "damage": dmg,
                    "reaction": react,
                }
                npc.recent_story = (
                    "今天在" + (cell["name"] if cell else cur) + dmg + "。" + react
                )
                self.npc_mgr.upsert(npc)
        elif npc.id == "npc_yumo":
            fixed = [
                n
                for n in self.npc_mgr.npcs()
                if n.movement_type == "fixed" and n.sub_type == "important"
            ]
            if fixed:
                target = random.choice(fixed)
                tg = target.home_grid
                if tg:
                    self.grid_map.set_npc_position(npc.id, tg)
                    npc.current_grid = tg
                    self._append_roam_history(npc, tg)
                    cat_class = _classify_npc(target.id)
                    obs_text = random.choice(
                        _OBSERVATION_TEMPLATES.get(
                            cat_class, _OBSERVATION_TEMPLATES["general"]
                        )
                    )
                    self._today_events["yumo_observation"] = {
                        "target_name": target.name,
                        "target_id": target.id,
                        "observation": obs_text,
                    }
                    npc.recent_story = (
                        "今天在"
                        + target.name
                        + "那里待了一阵。"
                        + obs_text[:40]
                        + "..."
                    )
                    self.npc_mgr.upsert(npc)

    def _move_passive(self, npc: NPC, date: str) -> None:
        rng = random.Random(date + npc.id)
        wind = self._get_wind_float(date)
        pos = self.grid_map.get_roaming_position(npc.id) or npc.home_grid
        pool = self.grid_map.get_encounter_pool(pos) if pos else []
        cats_present = "npc_yumo" in pool
        new_pos = None
        reason = ""
        if wind > 0.6 and rng.random() < (wind - 0.3):
            new_pos = self.grid_map.move_random_adjacent(npc.id)
            reason = "大风"
        elif cats_present and rng.random() < 0.15:
            yumo_pos = self.grid_map.get_roaming_position("npc_yumo")
            if yumo_pos:
                new_pos = yumo_pos
                reason = "被黑猫叼走"
        elif datetime.strptime(date, "%Y-%m-%d").weekday() < 5 and rng.random() < 0.05:
            new_pos = self.grid_map.move_random_adjacent(npc.id)
            reason = "被管理员拿错放错位置"
        else:
            reason = "没有移动"
        if new_pos:
            self.grid_map.set_npc_position(npc.id, new_pos)
            npc.current_grid = new_pos
            self._append_roam_history(npc, new_pos)
            self._today_events["fish_movement"] = {
                "reason": reason,
                "destination": new_pos,
            }
        npc.recent_story = "今天" + reason + "。"
        self.npc_mgr.upsert(npc)

    @staticmethod
    def _append_roam_history(npc: NPC, coord: str) -> None:
        if npc.roam_history is None:
            npc.roam_history = []
        npc.roam_history.append(coord)
        if len(npc.roam_history) > 20:
            npc.roam_history = npc.roam_history[-20:]

    # ─── Material assembly ───

    def _build_material(self, npc: NPC, date: str) -> str:
        weather_part = self._weather_aftermath_block(date)

        from datetime import datetime as dt

        season = ""
        try:
            month = dt.strptime(date, "%Y-%m-%d").month
            if month in (3, 4, 5):
                season = "春"
            elif month in (6, 7, 8):
                season = "夏"
            elif month in (9, 10, 11):
                season = "秋"
            else:
                season = "冬"
        except ValueError:
            pass

        mood = npc.emotional_state or "全"

        if npc.today_outline:
            base = (
                "[管理员大纲]\n"
                + npc.today_outline
                + "\n\n请围绕此大纲展开今天的日记。"
            )
            material = (weather_part + base) if weather_part else base
            return self._append_shared_context(material, npc, date)

        weekday = dt.strptime(date, "%Y-%m-%d").weekday() + 1

        if npc.id == "npc_liang" and "liang_destruction" in self._today_events:
            ev = self._today_events["liang_destruction"]
            material = (
                "今天在 "
                + ev["location"]
                + "：\n"
                + ev["damage"]
                + "\n周围人的反应："
                + ev["reaction"]
            )
            return self._append_shared_context(material, npc, date)

        if npc.id == "npc_yumo" and "yumo_observation" in self._today_events:
            ev = self._today_events["yumo_observation"]
            material = "今天观察了 " + ev["target_name"] + "：\n" + ev["observation"]
            return self._append_shared_context(material, npc, date)

        if npc.id == "npc_fish" and "fish_movement" in self._today_events:
            ev = self._today_events["fish_movement"]
            dest = self.grid_map.get_cell_by_coord(ev["destination"])
            dest_name = dest["name"] if dest else ev["destination"]
            material = ev["reason"] + "。\n现在在 " + dest_name + "。"
            return self._append_shared_context(material, npc, date)

        special = self.npc_events.sample_special(npc.id)
        if special:
            material = self._format_template(special)
            return self._append_shared_context(material, npc, date)

        event = self.npc_events.sample_by_context(
            npc.id,
            date,
            weekday,
            season=season,
            mood=mood,
            relationship=npc.relationship,
        )
        if not event:
            event = self.npc_events.sample(
                npc.id, date, weekday, relationship=npc.relationship
            )
        if event:
            material = self._format_template(event)
            return self._append_shared_context(material, npc, date)
        daily = self.daily_activity.sample(weekday)
        if daily:
            material = self._format_template(daily)
            return self._append_shared_context(material, npc, date)
        material = "今天是很平常的一天，没有什么特别的事。"
        return self._append_shared_context(material, npc, date)

    def _append_shared_context(self, material: str, npc: NPC, date: str) -> str:
        shared = self._shared_event_context(npc, date)
        if shared:
            return material + "\n\n" + shared
        return material

    def _shared_event_context(self, npc: NPC, date: str) -> str:
        parts = []

        if self.snapshot_provider:
            try:
                snapshot = self.snapshot_provider(date)
                if snapshot and hasattr(snapshot, "npc_mentions_today"):
                    if npc.id in (snapshot.npc_mentions_today or []):
                        parts.append(
                            "[共享事件] 今天你和弗洛洛有过交集。从你的视角描述这次相遇。"
                        )
            except Exception:
                pass

        if self.rag_store:
            try:
                results = self.rag_store.search(
                    npc.name,
                    limit=3,
                    scope=f"npc:{npc.id}",
                )
                if results:
                    mentions = [
                        r
                        for r in results
                        if r.kind
                        in (
                            "opportunity_choice",
                            "event",
                            "npc_story",
                            "npc_daily_story",
                            "indirect_impact",
                        )
                    ]
                    if mentions:
                        summary = "；".join(m.title[:60] for m in mentions[:2])
                        if summary:
                            parts.append(f"[最近记忆] 你的近期记忆中提到：{summary}")
            except Exception:
                pass

        if parts:
            return "\n".join(parts)
        return ""

    def _format_template(self, template: dict) -> str:
        blocks = template.get("story_blocks", {})
        parts = []
        for period in ("morning", "midday", "afternoon", "evening"):
            text = blocks.get(period, "")
            if text:
                label_map = {
                    "morning": "早上",
                    "midday": "中午",
                    "afternoon": "下午",
                    "evening": "傍晚",
                }
                parts.append("[" + label_map.get(period, period) + "]\n" + text)
        conclusions = template.get("conclusion_options", [])
        if conclusions:
            parts.append("[收尾]\n" + random.choice(conclusions))
        return "\n\n".join(parts) if parts else "今天没什么特别的事。"

    # ─── Prompt loading & filling ───

    def _load_prompt(self, npc_id: str) -> str | None:
        fp = self.prompt_dir / f"{npc_id}_diary.txt"
        if not fp.exists():
            return self._generic_prompt()
        with open(fp, "r", encoding="utf-8") as f:
            return f.read()

    @staticmethod
    def _generic_prompt() -> str:
        return (
            "请写一篇 NPC 的第一人称日记正文，不要标题，不要解释。\n"
            "日期：{date}，{weekday}，天气：{weather}，风：{wind}。\n"
            "当前位置：{location}。睡眠状态：{sleep_status}。日程：{schedule}。\n\n"
            "今天的事实材料：\n{material}\n\n"
            "写作要求：\n"
            "1. 用这个 NPC 自己的视角写，语气克制、有生活细节。\n"
            "2. 不要写成弗洛洛的日记，不要总结设定。\n"
            "3. 正文至少 200 字，可以提到对弗洛洛的观察或交集，但不要抢主角视角。"
        )

    @staticmethod
    def _fill_prompt(prompt: str, vars_dict: dict[str, str]) -> str:
        for key, val in vars_dict.items():
            prompt = prompt.replace("{" + key + "}", val or "")
        return prompt

    # ─── LLM call ───

    async def _call_llm(self, prompt: str) -> str | None:
        if not self.diary_gen:
            return None
        entry = await self.diary_gen.generate_diary_from_prompt(
            date="",
            prompt=prompt,
            metadata={"generator": "npc_diary_pipeline"},
            session_id="phrolova_npc_diary",
        )
        return entry.content if entry else None

    # ─── Persistence ───

    def _save_diary(self, npc_id: str, date: str, content: str, metadata: dict) -> None:
        npc_dir = self._diary_root / npc_id
        npc_dir.mkdir(parents=True, exist_ok=True)
        with open(npc_dir / f"{date}.json", "w", encoding="utf-8") as fp:
            json.dump(
                {"date": date, "content": content, "metadata": metadata},
                fp,
                ensure_ascii=False,
                indent=2,
            )

    def _has_diary(self, npc_id: str, date: str) -> bool:
        return (self._diary_root / npc_id / f"{date}.json").exists()

    def get_diary(self, npc_id: str, date: str) -> dict | None:
        fp = self._diary_root / npc_id / f"{date}.json"
        if fp.exists():
            with open(fp, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    def list_diary_dates(self, npc_id: str) -> list[str]:
        npc_dir = self._diary_root / npc_id
        if not npc_dir.exists():
            return []
        return sorted(
            f.replace(".json", "") for f in os.listdir(npc_dir) if f.endswith(".json")
        )

    # ─── Outline management ───

    def _advance_outlines(self) -> None:
        for npc in self.npc_mgr.npcs():
            if npc.tomorrow_outline and not npc.today_outline:
                npc.today_outline = npc.tomorrow_outline
                npc.tomorrow_outline = ""
                npc.today_outline_consumed = False
                self.npc_mgr.upsert(npc)

    # ─── Weather / status helpers ───

    def _get_weather(self, date: str) -> str:
        return self.weather.roll_weather(date) if self.weather else "晴"

    def _get_wind(self, date: str) -> str:
        return self._wind_from_weather(self._get_weather(date))[0]

    def _get_wind_float(self, date: str) -> float:
        return self._wind_from_weather(self._get_weather(date))[1]

    @staticmethod
    def _wind_from_weather(w: str) -> tuple:
        if w == "大风":
            return "大风", 0.8
        if w == "雷暴":
            return "暴雨狂风", 0.85
        if w == "暴雨":
            return "强风", 0.7
        if w == "冰雹":
            return "狂风", 0.75
        if w == "大雪":
            return "寒风", 0.5
        if w in ("大雨",):
            return "大风", 0.5
        return "微风", 0.3

    def _weather_aftermath_block(self, date: str) -> str:
        if not self.weather:
            return ""
        from datetime import datetime as dt, timedelta

        try:
            cur = dt.strptime(date, "%Y-%m-%d")
        except ValueError:
            return ""
        for days_ago in range(1, 5):
            check = (cur - timedelta(days=days_ago)).strftime("%Y-%m-%d")
            w = self.weather.roll_weather(check)
            if self.weather.is_extreme(w) and days_ago <= self.weather.aftermath_days(
                w
            ):
                desc = self.weather.aftermath_description(w, day=days_ago)
                if desc:
                    return "[天气后续]\n" + desc + "\n"
        return ""

    def _get_observation_target(self, npc_id: str) -> str:
        if npc_id == "npc_yumo" and "yumo_observation" in self._today_events:
            return "观察目标: " + self._today_events["yumo_observation"]["target_name"]
        return ""

    @staticmethod
    def _get_sleep_status(npc: NPC) -> str:
        if npc.id == "npc_all_night_sleeper":
            quality = random.uniform(0.3, 0.95)
            return "神状态（睡眠充足）" if quality > 0.6 else "鬼状态（没睡好）"
        return ""

    @staticmethod
    def _get_schedule(npc: NPC) -> str:
        if npc.id == "npc_all_night_sleeper":
            return random.choice(["训练日", "比赛日", "休息日"])
        return ""
