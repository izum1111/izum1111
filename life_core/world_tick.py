"""
Daily world iteration.

WorldTick mutates background world state: NPC storylines, market indices,
opportunities, item lore, rumors, and RAG memory.  It does not write diaries;
the simulator and diary layers consume the result afterward.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from .assets import AssetManager
from .clock import LifeClock
from .consequences import ConsequenceManager
from .economy import EconomyManager
from .goals import GoalManager
from .grid_map import GridMapManager
from .impact_resolver import ImpactResolver
from .locations import LocationManager
from .market import MarketManager
from .models import WorldState
from .network import NetworkManager
from .npc import NPCManager
from .opportunities import OpportunityManager
from .planner import Planner
from .rag_store import RAGStore
from .storage import JsonStore, stable_id
from .work import WorkManager
from ..plugin_settings import get_path


LOCATION_GRID_HINTS = {
    "loc_nanxi_courtyard": "3,0",
    "loc_nanxi_lane": "3,1",
    "loc_shared_dining_yard": "3,2",
    "loc_rice_fields": "3,3",
    "loc_lotus_pond": "3,4",
    "loc_bamboo_hill": "3,5",
    "loc_lane_school": "4,0",
    "loc_corner_store": "4,1",
    "loc_community_clinic": "4,2",
    "loc_luthier_shop": "4,3",
    "loc_lane_bus_stop": "4,4",
    "loc_river_walk": "4,5",
    "loc_city_mall_complex": "5,0",
    "loc_city_supermarket": "5,0",
    "loc_city_studio_23f": "5,1",
    "loc_night_market_bar_street": "5,2",
    "loc_south_piano_room": "4,0",
    "loc_east_music_hall": "5,0",
    "loc_copy_shop": "5,3",
    "loc_old_bookstall": "5,4",
    "loc_mall_quiet_restaurant": "5,5",
}


class WorldTick:
    def __init__(
        self,
        store: JsonStore,
        economy: EconomyManager,
        market: MarketManager,
        goals: GoalManager,
        assets: AssetManager | None,
        npcs: NPCManager,
        locations: LocationManager,
        opportunities: OpportunityManager,
        network: NetworkManager,
        rag: RAGStore,
        planner: Planner,
        consequences: ConsequenceManager | None = None,
        resolver: ImpactResolver | None = None,
        work: WorkManager | None = None,
        grid_map: GridMapManager | None = None,
        rng: random.Random | None = None,
    ):
        self.store = store
        self.economy = economy
        self.market = market
        self.goals = goals
        self.assets = assets
        self.npcs = npcs
        self.locations = locations
        self.opportunities = opportunities
        self.network = network
        self.rag = rag
        self.planner = planner
        self.consequences = consequences
        self.resolver = resolver or ImpactResolver(store=self.store)
        self.work = work
        self.grid_map = grid_map
        self.rng = rng or random.Random()
        self.clock = LifeClock()

    def _runtime_enabled(self, path: str, default: bool = True) -> bool:
        settings = self.store.read_json("settings.json", default={})
        runtime = (
            settings.get("runtime_config", {}) if isinstance(settings, dict) else {}
        )
        return bool(get_path(runtime, path, default))

    def ensure_defaults(self) -> None:
        self.economy.ensure_defaults()
        self.market.ensure_defaults()
        self.goals.ensure_defaults()
        if self.assets:
            self.assets.ensure_defaults()
        self.npcs.ensure_defaults()
        self.locations.ensure_defaults()
        self.opportunities.ensure_defaults()
        self.network.ensure_defaults()
        self.rag.ensure_defaults()
        if self.work:
            self.work.ensure_defaults()
        if self.consequences:
            self.consequences.ensure_defaults()

    def run(
        self,
        date: str | None = None,
        llm_changes: dict | str | None = None,
        force: bool = False,
    ) -> dict:
        self.ensure_defaults()
        date = date or self.clock.today()
        try:
            from .music import MusicManager

            music = MusicManager(self.store)
            skills = music.skills()
            if skills:
                last_practice = self.store.read_json(
                    "music", "practice_log.json", default=[]
                )
                if last_practice:
                    last_date = last_practice[-1].get("date", "")
                    from datetime import datetime

                    try:
                        days_idle = (
                            datetime.strptime(date, "%Y-%m-%d")
                            - datetime.strptime(last_date, "%Y-%m-%d")
                        ).days
                        if days_idle > 7:
                            decays = music.skill_decay(days_idle)
                            if decays:
                                import logging

                                logging.getLogger(__name__).info(
                                    f"Skill decay applied: {decays}"
                                )
                    except Exception:
                        pass
        except Exception:
            pass
        state = self.economy.load_state()
        if state.last_world_tick >= date and not force:
            return {"date": date, "skipped": True, "reason": "already_ticked"}

        pre_applied = self._apply_pre_tick_maintenance(date, state)
        state = self.economy.load_state()
        changes = (
            self._parse_llm_changes(llm_changes)
            if llm_changes
            else self._deterministic_changes(date, state)
        )
        changes = self.resolver.normalize_world_changes(date, changes)
        applied = self._apply_changes(date, changes, state)
        self._merge_applied(applied, pre_applied)
        state = self.economy.load_state()
        state.last_world_tick = date
        state.current_date = date
        if self._runtime_enabled("simulation.enable_goal_lifecycle", True):
            state, budget_record = self.goals.apply_goal_budget_lock(date, state)
        else:
            budget_record = {"date": date, "disabled": True}
        applied["goal_budget_lock"] = budget_record
        self.economy.save_state(state)
        self.store.write_json(
            "world_history.json",
            data=self._append_history(date, changes, applied),
        )
        self._evolve_diary_style(date)
        return {"date": date, "skipped": False, "changes": changes, "applied": applied}

    def _apply_pre_tick_maintenance(self, date: str, state: WorldState) -> dict:
        applied = {"rest_recovery": [], "consequences": [], "rag_entries": []}
        if not self.work:
            return applied
        state, record = self.work.apply_daily_recovery(date, state)
        self.economy.save_state(state)
        if not record.get("applied"):
            return applied
        applied["rest_recovery"].append(record)
        if record.get("forced_rest"):
            text = "弗洛洛今天把一部分空白留给恢复。不是偷懒，是长期自由的一部分。"
            entry = self.rag.add_entry(
                date=date,
                kind="rest_recovery",
                title="疲劳触发留白",
                text=text,
                tags=["rest", "fatigue", "daily"],
                importance=0.58,
            )
            applied["rag_entries"].append(entry.id)
            if self.consequences:
                consequence = self.consequences.add(
                    date=date,
                    kind="rest_recovery",
                    intensity=0.42,
                    text=text,
                    days=1,
                    tags=["rest", "fatigue"],
                )
                applied["consequences"].append(consequence.to_dict())
        return applied

    def _merge_applied(self, target: dict, extra: dict) -> None:
        for key, value in extra.items():
            if isinstance(value, list):
                target.setdefault(key, []).extend(value)
            elif value:
                target[key] = value

    def catch_up(self, until: str | None = None) -> list[dict]:
        state = self.economy.load_state()
        dates = self.clock.missing_tick_dates(
            state.last_world_tick, until or self.clock.today()
        )
        return [self.run(date) for date in dates]

    def _deterministic_changes(self, date: str, state: WorldState) -> dict:
        rng = random.Random(
            stable_id("world", date, round(state.balance, 2), state.current_date)
        )
        changes: dict[str, Any] = {
            "npc_updates": [],
            "market_changes": [],
            "location_changes": [],
            "network_changes": [],
            "goal_updates": [],
            "asset_updates": [],
            "new_opportunities": [],
            "item_lore_updates": [],
            "rumors": [],
            "direct_impacts_on_phrolova": [],
        }

        npc_candidates = [
            {
                "npc_id": "npc_student_nanxi",
                "state": "凉的初试日期近了，练习时更容易卡在同一个小节。",
                "story": "她问能不能把下节课提前，说完又立刻补了一句如果麻烦就算了。",
                "pressure_delta": 0.05,
                "importance": 0.62,
            },
            {
                "npc_id": "npc_aunt_lin",
                "state": "林姨开始张罗这周的晒谷坪长桌饭。",
                "story": "她说不用正式邀请，谁有空谁就端个碗出来。",
                "pressure_delta": -0.01,
                "importance": 0.48,
            },
            {
                "npc_id": "npc_cousin_yaoyao",
                "state": "瑶瑶在商场兼职时听见剧院那边要换新海报。",
                "story": "她把消息发给弗洛洛，顺手问晚上要不要下楼吃夜市。",
                "pressure_delta": 0.01,
                "importance": 0.46,
            },
        ]
        if rng.random() < 0.55:
            changes["npc_updates"].append(rng.choice(npc_candidates))

        # --- NPC interaction events (NPC-to-NPC) ---
        npc_interactions = [
            {
                "npc_id": "npc_aunt_lin",
                "state": "林姨在巷口遇到谢老头，聊了几句天气和田里的事。",
                "story": "她顺便提了一句弗洛洛最近好像瘦了。谢老头说年轻人忙，正常。林姨说不正常，忙也要吃饭。",
                "pressure_delta": 0.0,
                "importance": 0.35,
            },
            {
                "npc_id": "npc_teacher_he",
                "state": "江尽老师在巷口小学碰见马叔来送快递。",
                "story": "马叔说城里商场在招周末小提琴手，问江尽老师有没有合适的人推荐。江尽老师想到了弗洛洛但没有立刻说。",
                "pressure_delta": 0.0,
                "importance": 0.42,
            },
            {
                "npc_id": "npc_cousin_yaoyao",
                "state": "瑶瑶在二十三楼电梯里碰到罗叔。",
                "story": "罗叔说昨晚有人弹琴弹到很晚，问是不是她。瑶瑶说不是，可能是楼上那个拉小提琴的。罗叔说挺好听的。",
                "pressure_delta": 0.0,
                "importance": 0.38,
            },
            {
                "npc_id": "npc_bar_singer_yan",
                "state": "软软在酒吧歇场时收到陈理人的消息。",
                "story": "陈理人问软软认不认识能临时替一场的小提琴手。软软说有，但不一定叫得动。",
                "pressure_delta": 0.0,
                "importance": 0.45,
            },
            {
                "npc_id": "npc_luthier_shen",
                "state": "段宏修琴时陆伯路过进来坐了一会儿。",
                "story": "陆伯说最近有一批旧谱子从收旧货那边流出来，里面有几页总谱。段宏说可以转告弗洛洛来看看。",
                "pressure_delta": 0.0,
                "importance": 0.4,
            },
            {
                "npc_id": "npc_teacher_he",
                "state": "江尽老师和林姨在菜市场遇到，聊到晒谷坪下周要不要办一次秋收饭。",
                "story": "林姨说这次可以叫上弗洛洛来拉一首，江尽老师说孩子们会喜欢。",
                "pressure_delta": 0.0,
                "importance": 0.36,
            },
            {
                "npc_id": "npc_music_hall_chen",
                "state": "陈理人和孟岚在剧院碰了个头。",
                "story": "孟岚问最近有没有看到好的年轻演奏者。陈理人想了想，提了弗洛洛的名字，但说她不一定会接。",
                "pressure_delta": 0.0,
                "importance": 0.5,
            },
            {
                "npc_id": "npc_security_luo",
                "state": "罗叔值夜班时看到瑶瑶带了几个人回来，在楼下聊了很久。",
                "story": "他没有干涉，只是在交接记录里写了一笔。没有特别的意思，只是习惯。",
                "pressure_delta": 0.0,
                "importance": 0.28,
            },
            {
                "npc_id": "npc_bookstall_old_lu",
                "state": "陆伯的旧书摊来了一位懂谱子的客人。",
                "story": "那人翻了很久，最后买了一本手写谱。陆伯问他是做什么的，他说以前也拉琴，后来改了行。",
                "pressure_delta": 0.0,
                "importance": 0.32,
            },
        ]
        for interaction in npc_interactions:
            if rng.random() < 0.4:
                changes["npc_updates"].append(interaction)

        if rng.random() < 0.38:
            category = rng.choice(
                ["food", "transport", "instrument_repair", "concert_ticket"]
            )
            delta = rng.choice([-0.03, -0.02, 0.02, 0.04])
            labels = {
                "food": "饮食",
                "transport": "交通",
                "instrument_repair": "乐器维护",
                "concert_ticket": "演出票",
            }
            changes["market_changes"].append(
                {
                    "category": category,
                    "delta": delta,
                    "reason": f"{labels.get(category, category)}价格出现小幅波动。",
                }
            )

        location_events = [
            {
                "location_id": "loc_nanxi_lane",
                "change": "巷口有人新挂了一串小灯，晚上邻居聊天会多停一会儿。",
                "impact": "南溪巷的熟人气更明显，夜里回大宅院时不那么空。",
                "tags": ["village", "neighbor", "night"],
                "importance": 0.48,
            },
            {
                "location_id": "loc_rice_fields",
                "change": "小田地开始灌新水，稻苗边有很浅的青色。",
                "impact": "适合散步，也适合让她从账本里退出来一会儿。",
                "tags": ["village", "field", "rest"],
                "importance": 0.44,
            },
            {
                "location_id": "loc_lotus_pond",
                "change": "小荷塘的荷叶铺开了，孩子们说水边泥鳅变多了。",
                "impact": "可能带来孩子们的探险邀请和低成本休息。",
                "tags": ["village", "pond", "children"],
                "importance": 0.43,
            },
            {
                "location_id": "loc_city_studio_23f",
                "change": "二十三楼小寝室窗外新换了广告屏，夜里霓虹更亮。",
                "impact": "下班晚住城里时，城市繁华会更强烈地压到窗前。",
                "tags": ["city", "night", "studio"],
                "importance": 0.46,
            },
            {
                "location_id": "loc_city_mall_complex",
                "change": "澄桥剧院商场挂出新一季演出和餐厅活动海报。",
                "impact": "她更容易刷到想看的演出，也更容易出现舒适消费。",
                "tags": ["city", "mall", "concert", "food"],
                "importance": 0.5,
            },
        ]
        if rng.random() < 0.7:
            changes["location_changes"].append(rng.choice(location_events))

        rumor_candidates = [
            {
                "title": "城东音乐厅的临时名单",
                "text": "有人说城东小音乐厅下周可能缺一位替班指挥。消息还没正式发出来。",
                "tags": ["work", "concert", "rumor"],
                "importance": 0.48,
            },
            {
                "title": "南溪巷晒谷坪长桌饭",
                "text": "林姨说这周要在晒谷坪摆长桌，理由还没定，但邻居们已经开始问谁带鱼谁带汤。",
                "tags": ["village", "neighbor", "food"],
                "importance": 0.45,
            },
            {
                "title": "澄桥剧院商场新海报",
                "text": "商场剧院换了新海报，室内乐、餐厅活动和晚间市集被贴在同一面灯箱上。",
                "tags": ["city", "mall", "concert"],
                "importance": 0.44,
            },
        ]
        if rng.random() < 0.62:
            changes["rumors"].append(rng.choice(rumor_candidates))

        if rng.random() < 0.42:
            lore = rng.choice(
                [
                    {
                        "title": "红木小提琴的背板短诗",
                        "text": "段宏做那把红木小提琴时，在背板内侧刻了一句短诗：火不说话，只记得木头怎样发声。",
                        "tags": ["instrument", "goal", "violin"],
                        "refs": {"goal_id": "goal_hongmu_violin"},
                        "importance": 0.74,
                    },
                    {
                        "title": "二十三楼小寝室的窗",
                        "text": "城里小寝室的窗正对夜市和酒吧街。下班晚住在那里时，她会看到年轻男女从霓虹里走过。",
                        "tags": ["city", "studio", "night"],
                        "refs": {"location_id": "loc_city_studio_23f"},
                        "importance": 0.58,
                    },
                    {
                        "title": "小荷塘旧竹竿",
                        "text": "谢老头说那根旧竹竿比巷子里几个孩子年纪都大，钓不上鱼也能钓住一段安静时间。",
                        "tags": ["village", "pond", "rest"],
                        "refs": {"location_id": "loc_lotus_pond"},
                        "importance": 0.5,
                    },
                ]
            )
            changes["item_lore_updates"].append(lore)

        goal_seed = self.goals.maybe_seed_goal_candidate(date, state)
        if goal_seed:
            changes["goal_updates"].append(goal_seed)
            hook = goal_seed.get("metadata", {}).get("source_hook", "")
            changes["item_lore_updates"].append(
                {
                    "title": f"新的高价值目标：{goal_seed.get('name', '')}",
                    "text": hook or goal_seed.get("note", ""),
                    "tags": list(
                        set(
                            ["goal", "high_value"]
                            + goal_seed.get("metadata", {}).get("tags", [])
                        )
                    ),
                    "refs": {"goal_id": goal_seed.get("goal_id", "")},
                    "importance": goal_seed.get("importance", 0.58),
                }
            )

        asset_needs = self.assets.maintenance_needs() if self.assets else []
        changes["new_opportunities"].extend(
            self.planner.maybe_seed_opportunities(date, state, asset_needs)
        )
        return changes

    def _parse_llm_changes(self, raw: dict | str) -> dict:
        if isinstance(raw, dict):
            return raw
        if not isinstance(raw, str):
            return {"rumors": [{"title": "未解析的世界变化", "text": str(raw)[:500]}]}
        text = raw.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if "\n" in text:
                first, rest = text.split("\n", 1)
                text = (
                    rest
                    if first.lower().strip() in ("json", "javascript", "js")
                    else raw.strip("`")
                )
        if "{" in text and "}" in text:
            text = text[text.find("{") : text.rfind("}") + 1]
        try:
            return json.loads(text)
        except (TypeError, json.JSONDecodeError):
            return {"rumors": [{"title": "未解析的世界变化", "text": str(raw)[:500]}]}

    def _apply_changes(self, date: str, changes: dict, state: WorldState) -> dict:
        applied = {
            "npc_updates": [],
            "npc_storylines": [],
            "market_changes": [],
            "location_changes": [],
            "network_changes": [],
            "goal_updates": [],
            "goal_lifecycle": [],
            "goal_budget_lock": {},
            "asset_updates": [],
            "opportunities": [],
            "consequences": [],
            "rest_recovery": [],
            "rag_entries": [],
        }
        for item in changes.get("npc_updates", []):
            npc = self.npcs.update_story(
                date,
                npc_id=item.get("npc_id", ""),
                state=item.get("state", ""),
                story=item.get("story", ""),
                pressure_delta=float(item.get("pressure_delta", 0)),
                dialogue=item.get("dialogue", ""),
                emotional_state=item.get("emotional_state", ""),
            )
            if npc:
                applied["npc_updates"].append(npc.to_dict())
                rag_text = f"{npc.current_state} {npc.recent_story}"
                if npc.dialogue:
                    rag_text += f" {npc.name}说：{npc.dialogue}"
                entry = self.rag.add_entry(
                    date=date,
                    kind="npc_story",
                    title=f"{npc.name}的变化",
                    text=rag_text,
                    tags=list(set(npc.tags + ["npc"])),
                    refs={
                        "npc_id": npc.id,
                        "grid": npc.current_grid or npc.home_grid,
                    },
                    importance=float(item.get("importance", 0.55)),
                    scope=f"npc:{npc.id}",
                )
                applied["rag_entries"].append(entry.id)

        if self._runtime_enabled("simulation.enable_npc_daily_storylines", True):
            for record in self.npcs.daily_story_updates(date, state):
                applied["npc_storylines"].append(record)
                daily_text = (
                    f"{record.get('state', '')} {record.get('story', '')}".strip()
                )
                if record.get("dialogue"):
                    daily_text += f" {record.get('name', '')}说：{record['dialogue']}"
                entry = self.rag.add_entry(
                    date=date,
                    kind="npc_daily_story",
                    title=f"{record.get('name', 'NPC')} 的日常变化",
                    text=daily_text,
                    tags=list(set(record.get("tags", []) + ["npc", "daily"])),
                    refs={"npc_id": record.get("npc_id", "")},
                    importance=float(record.get("importance", 0.5)),
                    scope=f"npc:{record.get('npc_id', '')}",
                )
                applied["rag_entries"].append(entry.id)
                state = self._apply_indirect_impacts(
                    date=date,
                    impacts=record.get("impacts", []),
                    applied=applied,
                    state=state,
                    source=f"npc:{record.get('npc_id', '')}",
                )

        for item in changes.get("market_changes", []):
            record = self.market.adjust_index(
                date,
                category=item.get("category", "food"),
                delta=float(item.get("delta", 0)),
                reason=item.get("reason", "物价出现小幅波动。"),
            )
            applied["market_changes"].append(record)

        for item in changes.get("location_changes", []):
            record = self.locations.apply_change(
                date=date,
                location_id=item.get("location_id", ""),
                change=item.get("change", ""),
                impact=item.get("impact", ""),
                price_delta=float(item.get("price_delta", 0) or 0),
                tags=item.get("tags", []),
            )
            applied["location_changes"].append(record)
            entry = self.rag.add_entry(
                date=date,
                kind="location_change",
                title=f"{record.get('location_name', record.get('location_id', '地点'))}的变化",
                text=f"{record.get('change', '')} {record.get('impact', '')}".strip(),
                tags=list(set(["location"] + item.get("tags", []))),
                refs={
                    "location_id": item.get("location_id", ""),
                    "grid": self._grid_from_refs(
                        {"location_id": item.get("location_id", "")}
                    ),
                },
                importance=float(item.get("importance", 0.45)),
            )
            applied["rag_entries"].append(entry.id)
            applied["rag_entries"].extend(
                self._mirror_world_entry_to_visible_npcs(
                    date=date,
                    kind="location_change",
                    title=entry.title,
                    text=entry.text,
                    tags=entry.tags,
                    refs=entry.refs,
                    importance=entry.importance,
                )
            )

        for item in changes.get("network_changes", []):
            record = self.network.apply_channel_change(
                date=date,
                channel=item.get("channel", ""),
                delta=float(item.get("delta", 0) or 0),
                reason=item.get("reason", ""),
            )
            applied["network_changes"].append(record)
            if item.get("reputation_delta"):
                state = self.network.apply_reputation_change(
                    date,
                    state,
                    float(item.get("reputation_delta", 0) or 0),
                    item.get("reason", ""),
                )
            entry = self.rag.add_entry(
                date=date,
                kind="network_change",
                title=f"人脉变化：{item.get('channel', '')}",
                text=item.get("reason", ""),
                tags=["network", item.get("channel", "")],
                refs={},
                importance=float(item.get("importance", 0.5)),
            )
            applied["rag_entries"].append(entry.id)

        for item in changes.get("goal_updates", []):
            goal = self.goals.apply_update(date, item, state)
            if goal:
                applied["goal_updates"].append(goal.to_dict())
                entry = self.rag.add_entry(
                    date=date,
                    kind="goal_update",
                    title=f"目标变化：{goal.name}",
                    text=goal.progress_note or item.get("note", "") or goal.name,
                    tags=["goal", goal.kind],
                    refs={"goal_id": goal.id},
                    importance=float(item.get("importance", 0.55)),
                )
                applied["rag_entries"].append(entry.id)

        for item in changes.get("asset_updates", []):
            if not self.assets:
                continue
            asset = self.assets.apply_update(date, item)
            if asset:
                applied["asset_updates"].append(asset.to_dict())
                entry = self.rag.add_entry(
                    date=date,
                    kind="asset_update",
                    title=f"物品变化：{asset.name}",
                    text=item.get("reason", ""),
                    tags=["asset", asset.kind],
                    refs={"asset_id": asset.id},
                    importance=float(item.get("importance", 0.55)),
                )
                applied["rag_entries"].append(entry.id)

        if self.assets:
            for item in self.planner.create_maintenance_opportunities(
                date,
                state,
                self.assets.maintenance_needs(),
            ):
                if item.get("id") not in {
                    x.get("id") for x in applied["opportunities"]
                }:
                    applied["opportunities"].append(item)

        for item in changes.get("new_opportunities", []):
            if "id" in item:
                applied["opportunities"].append(item)
            else:
                opp = self.opportunities.create(
                    date=date,
                    title=item.get("title", "未命名机会"),
                    kind=item.get("kind", "misc"),
                    days_valid=int(item.get("days_valid", 3)),
                    cost=float(item.get("cost", 0)),
                    income=float(item.get("income", 0)),
                    fatigue=float(item.get("fatigue", 0)),
                    desire=float(item.get("desire", 0.5)),
                    pressure=float(item.get("pressure", 0)),
                    source=item.get("source", "world_tick"),
                    description=item.get("description", ""),
                )
                applied["opportunities"].append(opp.to_dict())

        for item in changes.get("item_lore_updates", []):
            entry = self.rag.add_entry(
                date=date,
                kind="item_lore",
                title=item.get("title", "物品故事"),
                text=item.get("text", ""),
                tags=item.get("tags", ["item"]),
                refs=item.get("refs", {}),
                importance=float(item.get("importance", 0.6)),
            )
            applied["rag_entries"].append(entry.id)
            applied["rag_entries"].extend(
                self._mirror_world_entry_to_visible_npcs(
                    date=date,
                    kind="item_lore",
                    title=entry.title,
                    text=entry.text,
                    tags=entry.tags,
                    refs=entry.refs,
                    importance=entry.importance,
                )
            )

        for item in changes.get("rumors", []):
            entry = self.rag.add_entry(
                date=date,
                kind="rumor",
                title=item.get("title", "城市传闻"),
                text=item.get("text", ""),
                tags=item.get("tags", ["rumor"]),
                refs=item.get("refs", {}),
                importance=float(item.get("importance", 0.45)),
            )
            applied["rag_entries"].append(entry.id)
            applied["rag_entries"].extend(
                self._mirror_world_entry_to_visible_npcs(
                    date=date,
                    kind="rumor",
                    title=entry.title,
                    text=entry.text,
                    tags=entry.tags,
                    refs=entry.refs,
                    importance=entry.importance,
                )
            )

        for item in self.resolver.score_direct_impacts(
            changes.get("direct_impacts_on_phrolova", [])
        ):
            title = item.get("title", "影响弗洛洛的世界变化")
            text = item.get("text") or item.get("description") or ""
            money_delta = float(item.get("money_delta", 0) or 0)
            if money_delta:
                self.economy.add_ledger_entry(
                    date=date,
                    entry_type="income" if money_delta > 0 else "expense",
                    category=item.get("category", "world_impact"),
                    amount=money_delta,
                    source="world_tick_direct_impact",
                    description=text or title,
                    entry_id=stable_id(date, "direct_impact", title, money_delta),
                    mood_hint=item.get("mood_hint", ""),
                    metadata={
                        "impact_score": item.get("impact_score", 0),
                        "raw": item,
                    },
                )
            if text or title:
                entry = self.rag.add_entry(
                    date=date,
                    kind="direct_impact",
                    title=title,
                    text=text or title,
                    tags=item.get("tags", ["direct_impact"]),
                    refs=item.get("refs", {}),
                    importance=float(
                        item.get("impact_score", item.get("importance", 0.55))
                    ),
                )
                applied["rag_entries"].append(entry.id)
                applied["rag_entries"].extend(
                    self._mirror_world_entry_to_visible_npcs(
                        date=date,
                        kind="direct_impact",
                        title=entry.title,
                        text=entry.text,
                        tags=entry.tags,
                        refs=entry.refs,
                        importance=entry.importance,
                    )
                )
            if self.consequences and (text or item.get("mood_hint")):
                consequence = self.consequences.add(
                    date=date,
                    kind=item.get("category", "world_impact"),
                    intensity=float(
                        item.get("impact_score", item.get("importance", 0.45))
                    ),
                    text=item.get("mood_hint") or text or title,
                    days=2,
                    tags=item.get("tags", ["direct_impact"]),
                )
                applied["consequences"].append(consequence.to_dict())

        state = self.economy.load_state()
        if self._runtime_enabled("simulation.enable_goal_lifecycle", True):
            for goal in self.goals.review_goals(date, state):
                applied["goal_updates"].append(goal)
            state, budget_record = self.goals.apply_goal_budget_lock(date, state)
            self.economy.save_state(state)
            applied["goal_budget_lock"] = budget_record
            for transition in self.goals.advance_lifecycle(date, state):
                applied["goal_lifecycle"].append(transition)
                entry = self.rag.add_entry(
                    date=date,
                    kind="goal_lifecycle",
                    title=f"目标变化：{transition.get('name', '')}",
                    text=transition.get("note", "")
                    or f"{transition.get('from')} -> {transition.get('to')}",
                    tags=["goal", "lifecycle", transition.get("to", "")],
                    refs={"goal_id": transition.get("goal_id", "")},
                    importance=float(transition.get("importance", 0.55)),
                )
                applied["rag_entries"].append(entry.id)
                purchase_amount = float(transition.get("purchase_amount", 0) or 0)
                if purchase_amount:
                    ledger_entry, created = self.economy.add_ledger_entry(
                        date=date,
                        entry_type="expense",
                        category="goal_purchase",
                        amount=-purchase_amount,
                        source="goal_lifecycle",
                        description=f"购买目标：{transition.get('name', '')}",
                        entry_id=stable_id(
                            date,
                            "goal_purchase",
                            transition.get("goal_id", ""),
                            purchase_amount,
                        ),
                        metadata={"goal_id": transition.get("goal_id", "")},
                    )
                    if created:
                        applied.setdefault("ledger_entries", []).append(
                            ledger_entry.to_dict()
                        )
                    if self.assets:
                        asset = self.assets.acquire(
                            date=date,
                            name=transition.get("name", "目标物品"),
                            kind="instrument"
                            if "violin" in transition.get("goal_id", "")
                            else "goal_item",
                            cost=purchase_amount,
                            story_ref=transition.get("goal_id", ""),
                            emotional_value=0.86,
                            source_goal_id=transition.get("goal_id", ""),
                        )
                        applied["asset_updates"].append(asset.to_dict())
                if self.consequences and transition.get("note"):
                    consequence = self.consequences.add(
                        date=date,
                        kind="goal_lifecycle",
                        intensity=float(transition.get("importance", 0.5)),
                        text=transition.get("note", ""),
                        days=2,
                        tags=["goal", transition.get("to", "")],
                    )
                    applied["consequences"].append(consequence.to_dict())
        else:
            applied["goal_budget_lock"] = {"date": date, "disabled": True}
        return applied

    def _apply_indirect_impacts(
        self,
        date: str,
        impacts: list[dict],
        applied: dict,
        state: WorldState,
        source: str = "",
    ) -> WorldState:
        for item in impacts or []:
            impact_type = item.get("type", "")
            if impact_type == "opportunity":
                metadata = dict(item.get("metadata", {}) or {})
                if source:
                    metadata["source_actor"] = source
                opp = self.opportunities.create(
                    date=date,
                    title=item.get("title", "未命名机会"),
                    kind=item.get("kind", "misc"),
                    days_valid=int(item.get("days_valid", 3)),
                    cost=float(item.get("cost", 0) or 0),
                    income=float(item.get("income", 0) or 0),
                    fatigue=float(item.get("fatigue", 0) or 0),
                    desire=float(item.get("desire", 0.5) or 0.5),
                    pressure=float(item.get("pressure", 0) or 0),
                    source=item.get("source", source or "indirect_impact"),
                    description=item.get("description", ""),
                    metadata=metadata,
                )
                applied["opportunities"].append(opp.to_dict())
            elif impact_type == "goal_update":
                goal = self.goals.apply_update(date, item, state)
                if goal:
                    applied["goal_updates"].append(goal.to_dict())
                    entry = self.rag.add_entry(
                        date=date,
                        kind="goal_update",
                        title=f"目标变化：{goal.name}",
                        text=item.get("note", "") or goal.progress_note,
                        tags=["goal", goal.kind],
                        refs={"goal_id": goal.id},
                        importance=float(item.get("importance", 0.55)),
                    )
                    applied["rag_entries"].append(entry.id)
            elif impact_type == "network_change":
                record = self.network.apply_channel_change(
                    date=date,
                    channel=item.get("channel", ""),
                    delta=float(item.get("delta", 0) or 0),
                    reason=item.get("reason", ""),
                )
                applied["network_changes"].append(record)
                if item.get("reputation_delta"):
                    state = self.network.apply_reputation_change(
                        date,
                        state,
                        float(item.get("reputation_delta", 0) or 0),
                        item.get("reason", ""),
                    )
            elif impact_type == "consequence" and self.consequences:
                consequence = self.consequences.add(
                    date=date,
                    kind=item.get("kind", "indirect_impact"),
                    intensity=float(
                        item.get("intensity", item.get("importance", 0.4)) or 0.4
                    ),
                    text=item.get("text", ""),
                    days=int(item.get("days", 1) or 1),
                    tags=item.get("tags", [source, "npc"]),
                )
                applied["consequences"].append(consequence.to_dict())
            elif impact_type == "direct":
                entry = self.rag.add_entry(
                    date=date,
                    kind="indirect_impact",
                    title=item.get("title", "间接影响"),
                    text=item.get("text", ""),
                    tags=item.get("tags", ["indirect", "npc"]),
                    refs=item.get("refs", {}),
                    importance=float(item.get("importance", 0.45)),
                )
                applied["rag_entries"].append(entry.id)
                if source.startswith("npc:") and source != "npc:":
                    refs = dict(item.get("refs", {}) or {})
                    refs.setdefault("npc_id", source.removeprefix("npc:"))
                    scoped_entry = self.rag.add_entry(
                        date=date,
                        kind="indirect_impact",
                        title=item.get("title", "间接影响"),
                        text=item.get("text", ""),
                        tags=item.get("tags", ["indirect", "npc"]),
                        refs=refs,
                        importance=float(item.get("importance", 0.45)),
                        scope=source,
                    )
                    applied["rag_entries"].append(scoped_entry.id)
                if self.consequences and item.get("mood_hint"):
                    consequence = self.consequences.add(
                        date=date,
                        kind="indirect_impact",
                        intensity=float(item.get("importance", 0.45)),
                        text=item.get("mood_hint", ""),
                        days=1,
                        tags=item.get("tags", ["indirect"]),
                    )
                    applied["consequences"].append(consequence.to_dict())
        self.economy.save_state(state)
        return state

    def _mirror_world_entry_to_visible_npcs(
        self,
        *,
        date: str,
        kind: str,
        title: str,
        text: str,
        tags: list[str],
        refs: dict[str, Any],
        importance: float,
    ) -> list[str]:
        """Copy a non-private geolocated world entry into nearby NPC scopes.

        Uses ``should_write_to_npc`` from ``memory_isolation`` to apply
        activity-area and privacy filters in addition to grid proximity.

        Args:
            date: Entry date.
            kind: RAG entry kind.
            title: Entry title.
            text: Entry body.
            tags: Entry tags.
            refs: Entry references.
            importance: Entry importance.

        Returns:
            Created scoped RAG entry ids.
        """
        from .memory_isolation import should_write_to_npc, is_phrolova_private

        entry_preview = {"kind": kind, "tags": tags, "sensitivity": refs.get("sensitivity", "normal")}
        if is_phrolova_private(entry_preview):
            return []
        if not self.grid_map:
            return []
        refs = dict(refs or {})
        grid = self._grid_from_refs(refs)
        if not grid:
            return []
        refs["grid"] = grid
        entry_ids = []
        for npc in self.npcs.npcs():
            if npc.sub_type != "important" or not npc.active or not npc.id:
                continue
            npc_grid = npc.current_grid or npc.home_grid
            if not npc_grid:
                continue
            activity_areas = getattr(npc, "activity_areas", [])
            if not should_write_to_npc(
                {"entities": refs.get("entities", []), "tags": tags, "grid": grid},
                npc.id,
                activity_areas,
                npc_grid,
            ):
                continue
            scoped_refs = {
                **refs,
                "observer_npc_id": npc.id,
                "source_scope": "world",
            }
            entry = self.rag.add_entry(
                date=date,
                kind=kind,
                title=title,
                text=text,
                tags=list(dict.fromkeys([*(tags or []), "local_world"])),
                refs=scoped_refs,
                importance=importance,
                scope=f"npc:{npc.id}",
            )
            entry_ids.append(entry.id)
        return entry_ids

    def _grid_from_refs(self, refs: dict[str, Any]) -> str:
        """Resolve a grid coordinate from event references.

        Args:
            refs: RAG reference dictionary.

        Returns:
            A valid grid coordinate, or an empty string when unknown.
        """
        refs = refs or {}
        if not self.grid_map:
            return str(refs.get("grid") or "")
        grid = str(refs.get("grid") or "").strip()
        if grid and self.grid_map.get_cell_by_coord(grid):
            return grid
        location_id = str(refs.get("location_id") or "").strip()
        grid = LOCATION_GRID_HINTS.get(location_id, "")
        if grid and self.grid_map.get_cell_by_coord(grid):
            return grid
        building_id = str(refs.get("building_id") or "").strip()
        if building_id:
            for coord, cell in self.grid_map.get_all_cells().items():
                for building in cell.get("buildings", []) or []:
                    if building.get("id") == building_id:
                        return coord
        return ""

    def _append_history(self, date: str, changes: dict, applied: dict) -> list[dict]:
        history = self.store.read_json("world_history.json", default=[])
        if not isinstance(history, list):
            history = []
        history.append(
            {
                "id": stable_id("world_history", date, changes.get("id", "")),
                "date": date,
                "changes": changes,
                "applied": applied,
            }
        )
        # Record health trends
        self._record_trends(date)
        return history[-365:]

    def _record_trends(self, date: str) -> None:
        """Record daily key metrics for trend analysis."""
        import json

        trend_path = Path(self.store.root) / "health_trends.json"
        state = self.economy.load_state()
        trends = []
        if trend_path.exists():
            with open(trend_path, "r", encoding="utf-8") as f:
                try:
                    trends = json.load(f)
                except json.JSONDecodeError:
                    trends = []
        trends.append(
            {
                "date": date,
                "balance": state.balance,
                "financial_security": state.financial_security,
                "work_fatigue": getattr(state, "work_fatigue", 0),
                "reputation": getattr(state, "reputation", 0),
                "energy": getattr(state, "energy", 0),
            }
        )
        if len(trends) > 30:
            trends = trends[-30:]
        with open(trend_path, "w", encoding="utf-8") as f:
            json.dump(trends, f, ensure_ascii=False, indent=2)

    def _evolve_diary_style(self, date: str) -> None:
        style_path = self.store.root / "diary_style.json"
        if not style_path.exists():
            return
        with open(style_path, "r", encoding="utf-8") as f:
            style = json.load(f)

        from datetime import datetime

        try:
            cur = datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return

        day_num = cur.timetuple().tm_yday
        if day_num % 30 == 0:
            for key in (
                "vocabulary_richness",
                "emotional_depth",
                "self_reflection_freq",
                "paragraph_length",
                "metaphor_usage",
            ):
                style[key] = round(min(1.0, style.get(key, 0.3) + 0.02), 2)

        if (
            style.get("style_mutation_window")
            and style.get("mutation_days_remaining", 0) > 0
        ):
            days_left = style["mutation_days_remaining"] - 1
            if days_left > 0:
                for key in (
                    "vocabulary_richness",
                    "emotional_depth",
                    "self_reflection_freq",
                    "paragraph_length",
                    "metaphor_usage",
                ):
                    delta = random.uniform(-0.1, 0.1)
                    style[key] = round(
                        max(0.0, min(1.0, style.get(key, 0.3) + delta)), 2
                    )
            style["mutation_days_remaining"] = days_left
            if days_left <= 0:
                style["style_mutation_window"] = False

        style["updated_at"] = date
        with open(style_path, "w", encoding="utf-8") as f:
            json.dump(style, f, ensure_ascii=False, indent=2)
