"""
Composition root for the v3 life simulation.

Use LifeCoreSystem from AstrBot integration code instead of instantiating every
manager manually.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from .affect import AffectManager
from .assets import AssetManager
from .calendar_events import CalendarEventProvider
from .consequences import ConsequenceManager
from .context_surface import ContextSurface
from .crisis import CrisisManager
from .current_state import CurrentStateEngine
from .dreams import DreamGenerator
from .diary_context import DiaryContextBuilder
from .economy import EconomyManager
from .events import EventEngine
from .goals import GoalManager
from .grid_map import GridMapManager
from .health import HealthManager, WorldHealthChecker
from .health_check import WorldDiagnostics
from .impact_resolver import ImpactResolver
from .livingmemory_bridge import LivingMemoryBridge
from .locations import LocationManager
from .market import MarketManager
from .music import MusicManager
from .memory_sync import WorldMemorySync
from .migrations import DataMigrationManager
from .network import NetworkManager
from .npc import NPCManager
from .npc_event_library import NPCEventLibrary, DailyActivityLibrary
from .npc_diary_pipeline import NPCDiaryPipeline
from .npc_outline_manager import OutlineManager, OutlineCoordinator
from .npc_encounter import NPCMeetSystem
from .opportunities import OpportunityManager
from .planner import Planner
from .proactive_audit import ProactiveAuditLog
from .proactive_candidate import ProactiveCandidatePool
from .proactive_quota import ProactiveQuota
from .proactive_review import ProactiveReviewer
from .provider_router import ProviderRouter
from .prompt_builder import PromptBuilder
from .rag_index import RAGIndex
from .rag_store import RAGStore
from .seasons import SeasonManager
from .self_timeline import SelfTimeline
from .social_life import SocialLifeManager
from .story_chains import StoryChainManager
from .user_interaction import UserInteraction
from .simulator import DailySimulator
from .storage import JsonStore, stable_id
from .summarizer import WorldSummarizer
from .token_budget import TokenBudget
from .weather import WeatherManager
from .work import WorkManager
from .world_event_log import WorldEventLog
from .world_tick import WorldTick
from ..plugin_settings import (
    DEFAULT_PLUGIN_CONFIG,
    as_float,
    as_int,
    get_path,
    normalize_config,
)


class LifeCoreSystem:
    def __init__(
        self,
        data_dir: str | Path,
        prompt_dir: str | Path,
        context=None,
        calendar_manager=None,
    ):
        self.data_dir = Path(data_dir)
        self.prompt_dir = Path(prompt_dir)
        self.context = context
        self.calendar_manager = calendar_manager
        self.store = JsonStore(self.data_dir)
        self.health = WorldHealthChecker(self.store)
        self.migrations = DataMigrationManager(self.store)
        self.world_events = WorldEventLog(self.store)
        self.self_timeline = SelfTimeline(self.store, self.world_events)
        self.token_budget = TokenBudget(self.store)
        self.provider_router = ProviderRouter(self.runtime_get)
        self.proactive_candidates = ProactiveCandidatePool(
            self.store, self.world_events
        )
        self.proactive_reviewer = ProactiveReviewer()
        self.proactive_quota = ProactiveQuota(self.store, self.runtime_get)
        self.proactive_audit = ProactiveAuditLog(self.store)
        self.diagnostics = WorldDiagnostics(self.store)

        self.economy = EconomyManager(self.store)
        self.market = MarketManager(self.store)
        self.goals = GoalManager(self.store)
        self.assets = AssetManager(self.store)
        self.npcs = NPCManager(self.store)
        self.grid_map = GridMapManager(self.store)
        self.npc_events = NPCEventLibrary(self.data_dir)
        self.daily_activity = DailyActivityLibrary(self.data_dir)
        self.weather = WeatherManager()
        self.rag = RAGStore(self.store)
        self.rag_index = RAGIndex(self.store, self.rag)
        self.goals.rag_store = self.rag  # Task 6
        self.npc_diary = NPCDiaryPipeline(
            data_dir=self.data_dir,
            prompt_dir=self.prompt_dir,
            npc_manager=self.npcs,
            npc_events=self.npc_events,
            daily_activity=self.daily_activity,
            grid_map=self.grid_map,
            diary_generator=None,  # set from main.py after DiaryGenerator init
            weather_manager=self.weather,
            rag_store=self.rag,
            snapshot_provider=self._get_latest_snapshot,
        )
        self.outline_mgr = OutlineManager(self.npcs)
        self.outline_coord = OutlineCoordinator(self.npcs)
        self.npc_meet = NPCMeetSystem(self.npcs, self.grid_map)
        self.network = NetworkManager(self.store)
        self.locations = LocationManager(self.store)
        self.opportunities = OpportunityManager(self.store)
        self.consequences = ConsequenceManager(self.store)
        self.affect = AffectManager(self.store)
        self.work = WorkManager(self.store)
        self.crisis = CrisisManager(self.store)
        self.summarizer = WorldSummarizer(self.store)
        self.planner = Planner(self.store, self.opportunities)
        self.resolver = ImpactResolver()
        self.seasons = SeasonManager()
        self.calendar = CalendarEventProvider()
        self.music = MusicManager(self.store)
        self.social = SocialLifeManager(self.store)
        self.physical_health = HealthManager(self.store)
        self.dreams = DreamGenerator()
        self.story_chains = StoryChainManager(self.store)
        self.user_interaction = UserInteraction(
            npc_manager=self.npcs,
            affect_manager=self.affect,
            asset_manager=self.assets,
            rag_store=self.rag,
            opportunity_manager=self.opportunities,
        )

        self.events = EventEngine(
            store=self.store,
            economy=self.economy,
            assets=self.assets,
            opportunities=self.opportunities,
            consequences=self.consequences,
            work=self.work,
        )
        self.world_tick = WorldTick(
            store=self.store,
            economy=self.economy,
            market=self.market,
            goals=self.goals,
            assets=self.assets,
            npcs=self.npcs,
            locations=self.locations,
            opportunities=self.opportunities,
            network=self.network,
            rag=self.rag,
            planner=self.planner,
            consequences=self.consequences,
            resolver=self.resolver,
            work=self.work,
            grid_map=self.grid_map,
        )
        self.simulator = DailySimulator(
            store=self.store,
            economy=self.economy,
            market=self.market,
            goals=self.goals,
            assets=self.assets,
            npcs=self.npcs,
            opportunities=self.opportunities,
            consequences=self.consequences,
            affect=self.affect,
            planner=self.planner,
            event_engine=self.events,
            rag=self.rag,
            work=self.work,
            seasons=self.seasons,
            weather=self.weather,
            calendar=self.calendar,
            music=self.music,
            calendar_mgr=self.calendar_manager,
        )
        self.current_state = CurrentStateEngine(
            store=self.store,
            economy=self.economy,
            goals=self.goals,
            opportunities=self.opportunities,
            consequences=self.consequences,
            affect=self.affect,
            rag=self.rag,
        )
        self.diary_context = DiaryContextBuilder()
        self.prompts = PromptBuilder(self.prompt_dir)
        self.context_surface = ContextSurface(
            self, self.world_events, self.self_timeline
        )

        self.livingmemory = (
            LivingMemoryBridge(context)
            if context is not None and bool(self.runtime_get("startup.livingmemory_sync_enabled", False))
            else None
        )
        self.memory_sync = (
            WorldMemorySync(self.store, self.rag, self.livingmemory)
            if self.livingmemory is not None
            else None
        )
        self._runtime_config = normalize_config({})

    def apply_runtime_config(self, config: dict | None) -> dict:
        """Persist plugin runtime config into world settings for sub-managers."""
        normalized = normalize_config(config)
        settings = self.store.ensure_json(
            "settings.json",
            default={
                "auto_llm_world_tick": False,
                "last_auto_llm_tick": "",
                "runtime_config": normalize_config({}),
            },
        )
        if not isinstance(settings, dict):
            settings = {}
        settings["runtime_config"] = normalized
        settings["auto_llm_world_tick"] = bool(
            get_path(normalized, "automation.auto_llm_world_tick", False)
        )
        settings.setdefault("last_auto_llm_tick", "")
        self.store.write_json("settings.json", data=settings)
        self._runtime_config = normalized
        return normalized

    def runtime_config(self) -> dict:
        settings = self.store.read_json("settings.json", default={})
        if not isinstance(settings, dict):
            return normalize_config(getattr(self, "_runtime_config", None))
        self._runtime_config = normalize_config(
            settings.get("runtime_config", getattr(self, "_runtime_config", None))
        )
        return self._runtime_config

    def runtime_get(self, path: str, default=None):
        return get_path(self.runtime_config(), path, default)

    def ensure_defaults(self) -> None:
        settings = self.store.ensure_json(
            "settings.json",
            default={
                "auto_llm_world_tick": False,
                "last_auto_llm_tick": "",
                "runtime_config": normalize_config({}),
            },
        )
        if not isinstance(settings, dict):
            settings = {}
        runtime = normalize_config(
            settings.get("runtime_config", DEFAULT_PLUGIN_CONFIG)
        )
        changed = False
        if settings.get("runtime_config") != runtime:
            settings["runtime_config"] = runtime
            changed = True
        if "auto_llm_world_tick" not in settings:
            settings["auto_llm_world_tick"] = bool(
                get_path(runtime, "automation.auto_llm_world_tick", False)
            )
            changed = True
        if "last_auto_llm_tick" not in settings:
            settings["last_auto_llm_tick"] = ""
            changed = True
        if changed:
            self.store.write_json("settings.json", data=settings)
        self._runtime_config = runtime
        self.migrations.run()
        self.world_events.ensure_defaults()
        self.self_timeline.ensure_defaults()
        self.proactive_candidates.ensure_defaults()
        self.proactive_quota.ensure_defaults()
        self.proactive_audit.ensure_defaults()
        self.token_budget.ensure_defaults()
        self.economy.ensure_defaults()
        self.market.ensure_defaults()
        self.grid_map.ensure_defaults()
        self.goals.ensure_defaults()
        self.assets.ensure_defaults()
        self.npcs.ensure_defaults()
        self.network.ensure_defaults()
        self.locations.ensure_defaults()
        self.opportunities.ensure_defaults()
        self.consequences.ensure_defaults()
        self.affect.ensure_defaults()
        self.music.ensure_defaults()
        self.work.ensure_defaults()
        self.events.ensure_defaults()
        self.rag.ensure_defaults()
        self.rag_index.rebuild()

        skills = self.music.skills()
        state = self.economy.load_state()
        if state.skills != skills:
            state.skills = skills
            self.economy.save_state(state)

    def health_check(self, repair: bool = False) -> dict:
        result = self.health.check(repair=repair)
        try:
            result["rag_backend"] = self.rag.backend_status()
        except Exception as exc:
            result["rag_backend"] = {
                "enabled": False,
                "backend": "jsonl",
                "error": str(exc),
            }
        try:
            diagnostics = self.diagnostics.report()
            result["companion_surface"] = diagnostics
            result.setdefault("counts", {}).update(
                {
                    f"surface_{key}": value
                    for key, value in diagnostics.get("counts", {}).items()
                }
            )
            for issue in diagnostics.get("issues", []):
                result.setdefault("issues", []).append(issue)
            result["ok"] = bool(result.get("ok")) and diagnostics.get("ok", True)
            summary = result.setdefault("summary", {})
            summary["warnings"] = int(summary.get("warnings", 0) or 0) + sum(
                1
                for item in diagnostics.get("issues", [])
                if item.get("severity") == "warning"
            )
            summary["errors"] = int(summary.get("errors", 0) or 0) + sum(
                1
                for item in diagnostics.get("issues", [])
                if item.get("severity") == "error"
            )
        except Exception as exc:
            result.setdefault("issues", []).append(
                {
                    "severity": "warning",
                    "code": "companion_surface_diagnostic_failed",
                    "path": "data/world",
                    "label": "陪伴层诊断",
                    "message": str(exc),
                }
            )
        if repair and result.get("repairs"):
            try:
                self.ensure_defaults()
                result["post_repair"] = self.health.check(repair=False)
            except Exception as exc:
                result.setdefault("issues", []).append(
                    {
                        "severity": "error",
                        "code": "post_repair_defaults_failed",
                        "path": "data/world",
                        "label": "默认数据补齐",
                        "message": str(exc),
                    }
                )
                result["ok"] = False
        return result

    def create_backup(self, note: str = "") -> dict:
        self.ensure_defaults()
        return self.health.create_backup(note=note)

    def list_backups(self, limit: int = 30) -> dict:
        return self.health.list_backups(limit=limit)

    def tick_and_simulate(
        self, date: str | None = None, force_simulation: bool = False
    ):
        self.ensure_defaults()
        tick_result = self.world_tick.run(date)
        snapshot = self.simulator.run(date, force=force_simulation)
        self.maintain_world(date or snapshot.date)
        date_str = date or snapshot.date
        state = self.economy.load_state()
        self.story_chains.spawn_if_needed(date_str, state)
        self.story_chains.progress_chains(date_str)
        self._record_world_outputs(date_str, tick_result, snapshot)
        return tick_result, snapshot

    def build_world_tick_prompt(self, date: str | None = None) -> str:
        self.ensure_defaults()
        state = self.economy.load_state()
        date = date or state.current_date or datetime.now().strftime("%Y-%m-%d")
        return self.prompts.build_world_tick_prompt(
            date=date,
            state=state,
            economy_context=self.economy.human_summary(date),
            market_context=self.market.context_for_prompt(),
            goals_context=self.goals.context_for_prompt(state),
            npc_context=self.npcs.context_for_prompt(["work", "goal", "daily"]),
            location_context=self.locations.context_for_prompt(
                ["work", "goal", "daily"]
            ),
            opportunity_context=self.opportunities.context_for_prompt(state, date),
            consequence_context=self.consequences.context_for_prompt(date),
            recent_world_history=self.summarizer.summarize_world_history(limit=20),
        )

    async def tick_with_llm(
        self,
        provider,
        date: str | None = None,
        force: bool = False,
        force_simulation: bool = True,
    ):
        self.ensure_defaults()
        date = date or self.economy.load_state().current_date
        prompt = self.build_world_tick_prompt(date)
        gate = self.token_budget.can_run_task(
            task="world_tick_llm",
            runtime_config=self.runtime_config(),
        )
        if not gate.get("ok"):
            self.token_budget.record_skip(
                task="world_tick_llm",
                reason=gate.get("reason", "token_budget_blocked"),
                provider_id=self._provider_id(provider),
            )
            raise RuntimeError(
                f"token budget blocked world_tick_llm: {gate.get('reason')}"
            )
        start = time.time()
        response = None
        raw = ""
        try:
            response = await provider.text_chat(
                prompt=prompt,
                session_id="phrolova_world_tick",
            )
            raw = (
                response.completion_text
                if hasattr(response, "completion_text")
                else str(response)
            )
            self.token_budget.record(
                task="world_tick_llm",
                provider_id=self._provider_id(provider),
                prompt=prompt,
                completion=raw,
                success=True,
                latency_ms=int((time.time() - start) * 1000),
                response=response,
            )
        except Exception as exc:
            self.token_budget.record(
                task="world_tick_llm",
                provider_id=self._provider_id(provider),
                prompt=prompt,
                completion=raw,
                success=False,
                latency_ms=int((time.time() - start) * 1000),
                error=str(exc),
                response=response,
            )
            raise
        tick_result = self.world_tick.run(date, llm_changes=raw, force=force)
        snapshot = self.simulator.run(date, force=force_simulation)
        self.maintain_world(date or snapshot.date)
        self._record_world_outputs(date or snapshot.date, tick_result, snapshot)
        return tick_result, snapshot, raw

    def maintain_world(self, date: str | None = None) -> dict:
        self.ensure_defaults()
        date = (
            date
            or self.economy.load_state().current_date
            or datetime.now().strftime("%Y-%m-%d")
        )
        if self.runtime_get("rag.enable_rag_compaction", True):
            max_entries = max(
                80, as_int(self.runtime_get("rag.compact_max_entries", 260), 260)
            )
            keep_recent = max(
                40,
                min(
                    max_entries - 20,
                    as_int(self.runtime_get("rag.compact_keep_recent", 140), 140),
                ),
            )
            min_importance = max(
                0.0,
                min(
                    1.0,
                    as_float(
                        self.runtime_get("rag.compact_min_importance", 0.78), 0.78
                    ),
                ),
            )
            rag_result = self.rag.compact(
                date=date,
                max_entries=max_entries,
                keep_recent=keep_recent,
                min_importance_to_keep=min_importance,
            )
        else:
            self.rag.rebuild_index()
            rag_result = {
                "compacted": False,
                "reason": "disabled",
                "count": len(self.rag.entries()),
            }
        summaries = self.summarizer.summarize_rag_by_kind()
        return {
            "date": date,
            "rag": rag_result,
            "summaries": summaries,
            "fatigue": self.work.fatigue_context(),
            "goals": self.goals.lifecycle_summary(),
        }

    def settings(self) -> dict:
        self.ensure_defaults()
        return self.store.read_json("settings.json", default={})

    def set_auto_llm_world_tick(self, enabled: bool) -> dict:
        settings = self.settings()
        settings["auto_llm_world_tick"] = bool(enabled)
        runtime = normalize_config(
            settings.get("runtime_config", self.runtime_config())
        )
        runtime.setdefault("automation", {})["auto_llm_world_tick"] = bool(enabled)
        settings["runtime_config"] = runtime
        self._runtime_config = runtime
        self.store.write_json("settings.json", data=settings)
        return settings

    async def auto_llm_tick_if_enabled(self, provider, date: str | None = None) -> dict:
        self.ensure_defaults()
        settings = self.settings()
        date = date or datetime.now().strftime("%Y-%m-%d")
        if not settings.get("auto_llm_world_tick"):
            return {"enabled": False, "ran": False, "reason": "disabled"}
        if settings.get("last_auto_llm_tick") == date:
            return {
                "enabled": True,
                "ran": False,
                "reason": "already_ran",
                "date": date,
            }
        tick, snapshot, raw = await self.tick_with_llm(
            provider,
            date=date,
            force=True,
            force_simulation=True,
        )
        settings["last_auto_llm_tick"] = date
        self.store.write_json("settings.json", data=settings)
        return {
            "enabled": True,
            "ran": True,
            "date": date,
            "tick": tick,
            "snapshot": snapshot.to_dict(),
            "raw_preview": raw[:600],
        }

    async def sync_livingmemory(self, limit: int = 20) -> dict:
        if not self.memory_sync:
            return {"available": False, "synced": 0, "skipped": 0}
        return await self.memory_sync.sync_unsynced(limit=limit)

    def pending_event_choices(self) -> list[dict]:
        self.ensure_defaults()
        return self.events.pending_choices()

    def resolve_event_choice(
        self,
        choice_id: str,
        option_id: str,
        date: str | None = None,
    ) -> dict:
        self.ensure_defaults()
        date = (
            date
            or self.economy.load_state().current_date
            or datetime.now().strftime("%Y-%m-%d")
        )
        result = self.events.resolve_pending_choice(date, choice_id, option_id)
        if result.get("ok"):
            choice = result["choice"]
            option = result["option"]
            memory = self.rag.add_entry(
                date=date,
                kind="event_choice",
                title=f"选择：{choice.get('title', '')}",
                text=option.get("result", option.get("label", "")),
                tags=["choice", choice.get("kind", "")],
                refs={"choice_id": choice.get("id", "")},
                importance=0.62,
            )
            result["rag_entry"] = memory.id
            self.world_events.record(
                source="user",
                event_type="world_choice_resolved",
                title=f"处理世界选择：{choice.get('title', '')}",
                summary=option.get("result", option.get("label", "")),
                date=date,
                importance=0.62,
                sensitivity="normal",
                tags=["choice", choice.get("kind", "")],
                raw_ref={
                    "module": "events",
                    "choice_id": choice.get("id", ""),
                    "option_id": option_id,
                },
                event_id=stable_id(
                    "evt_choice", date, choice.get("id", ""), option_id, length=20
                ),
            )
            self.self_timeline.build_for_date(date, force=True)
        return result

    def build_future_calendar_plan(
        self, start_date: str | None = None, days: int = 14
    ) -> list[dict]:
        self.ensure_defaults()
        state = self.economy.load_state()
        start_date = (
            start_date or state.current_date or datetime.now().strftime("%Y-%m-%d")
        )
        return self.planner.future_calendar_plan(start_date, state, days=days)

    def apply_future_calendar_plan(
        self, calendar_manager, start_date: str | None = None, days: int = 14
    ) -> dict:
        plan = self.build_future_calendar_plan(start_date=start_date, days=days)
        added = []
        skipped = []
        for item in plan:
            existing = []
            if hasattr(calendar_manager, "get_events"):
                existing = calendar_manager.get_events(item["date"])
            duplicate = any(
                ev.get("name") == item["name"] and ev.get("type") == item["type"]
                for ev in existing
            )
            if duplicate:
                skipped.append(item)
                continue
            ok = calendar_manager.add_event(
                item["date"],
                item["name"],
                item.get("description", ""),
                item.get("type", "v3_plan"),
                context=item.get("context", {}),
            )
            if ok:
                added.append(item)
            else:
                skipped.append(item)
        return {"planned": len(plan), "added": added, "skipped": skipped}

    def world_digest(self) -> dict:
        self.ensure_defaults()
        digest = self.summarizer.build_digest()
        digest["fatigue"] = self.work.fatigue_context()
        digest["goals_lifecycle"] = self.goals.lifecycle_summary()
        return digest

    def opportunity_choices(
        self, status: str = "active", date: str | None = None
    ) -> list[dict]:
        self.ensure_defaults()
        if status not in {"accepted", "declined", "expired"}:
            status = "active"
        if status == "active":
            return [item.to_dict() for item in self.opportunities.active(date)]
        return self.store.read_json("opportunities", f"{status}.json", default=[])

    def rename_npc(self, npc_id: str, name: str) -> dict:
        self.ensure_defaults()
        result = self.npcs.rename(npc_id, name)
        if result.get("ok"):
            current = self.store.read_json("current_snapshot.json", default={})
            for item in (
                current.get("npc_impacts", []) if isinstance(current, dict) else []
            ):
                if isinstance(item, dict) and item.get("id") == npc_id:
                    item["name"] = result["name"]
            if isinstance(current, dict) and current:
                self.store.write_json("current_snapshot.json", data=current)
        return result

    def accept_opportunity(
        self, opportunity_id: str, date: str | None = None, note: str = ""
    ) -> dict:
        self.ensure_defaults()
        date = (
            date
            or self.economy.load_state().current_date
            or datetime.now().strftime("%Y-%m-%d")
        )
        target = self.opportunities.resolve_active(opportunity_id)
        if not target:
            return {
                "ok": False,
                "reason": "not_found_or_ambiguous",
                "id": opportunity_id,
            }

        accepted = self.opportunities.accept(date, target.id, note=note)
        if not accepted:
            return {"ok": False, "reason": "accept_failed", "id": opportunity_id}

        ledger_entries = []
        if accepted.income:
            category = (
                "work"
                if accepted.kind
                in {
                    "commission",
                    "conducting",
                    "freelance",
                    "performance",
                    "recording",
                    "salon",
                    "sheet_music",
                    "teaching",
                    "work",
                }
                else accepted.kind
            )
            entry, created = self.economy.add_ledger_entry(
                date=date,
                entry_type="income",
                category=category,
                amount=accepted.income,
                source="accepted_opportunity",
                description=accepted.title,
                entry_id=f"{date}_{accepted.id}_income",
                metadata={"opportunity_id": accepted.id},
            )
            if created:
                ledger_entries.append(entry.to_dict())
        if accepted.cost:
            entry, created = self.economy.add_ledger_entry(
                date=date,
                entry_type="expense",
                category=accepted.kind or "opportunity",
                amount=-accepted.cost,
                source="accepted_opportunity",
                description=accepted.title,
                entry_id=f"{date}_{accepted.id}_expense",
                metadata={"opportunity_id": accepted.id},
            )
            if created:
                ledger_entries.append(entry.to_dict())

        repaired_asset = None
        if accepted.metadata.get("asset_id") and accepted.cost:
            repaired_asset = self.assets.repair(
                date=date,
                asset_id=accepted.metadata["asset_id"],
                amount=float(accepted.metadata.get("repair_condition_delta", 0.15)),
                cost=accepted.cost,
                reason=f"接受机会：{accepted.title}",
            )

        if accepted.kind == "rest" or accepted.fatigue < 0:
            state = self.economy.load_state()
            state = self.work.recover(state, abs(accepted.fatigue) or 0.12)
            self.economy.save_state(state)
        elif accepted.fatigue:
            state = self.economy.load_state()
            state = self.work.apply_work_fatigue(
                state,
                accepted.fatigue,
                date=date,
                source=accepted.title,
            )
            self.economy.save_state(state)

        consequence_text = self._accepted_opportunity_consequence(accepted.to_dict())
        self.consequences.add(
            date=date,
            kind="accepted_opportunity",
            intensity=max(
                0.25,
                min(
                    0.75,
                    accepted.desire * 0.35
                    + accepted.pressure * 0.3
                    + accepted.fatigue * 0.4,
                ),
            ),
            text=consequence_text,
            days=2,
            tags=["opportunity", accepted.kind],
        )
        memory = self.rag.add_entry(
            date=date,
            kind="opportunity_choice",
            title=f"接受机会：{accepted.title}",
            text=f"{accepted.description} 选择结果：接受。{note}".strip(),
            tags=["opportunity", "choice", accepted.kind],
            refs={"opportunity_id": accepted.id},
            importance=max(
                0.45, min(0.85, 0.5 + accepted.desire * 0.2 + accepted.pressure * 0.15)
            ),
        )
        event = self.world_events.record(
            source="opportunity",
            event_type="opportunity_accepted",
            title=f"接受机会：{accepted.title}",
            summary=f"{accepted.description} {note}".strip(),
            date=date,
            entities=[
                {"kind": "opportunity", "id": accepted.id, "name": accepted.title}
            ],
            world_delta={
                "income": accepted.income,
                "cost": accepted.cost,
                "fatigue": accepted.fatigue,
            },
            importance=max(
                0.45, min(0.85, 0.5 + accepted.desire * 0.2 + accepted.pressure * 0.15)
            ),
            sensitivity="normal",
            tags=["opportunity", "accepted", accepted.kind],
            raw_ref={
                "module": "opportunities",
                "file": "opportunities/accepted.json",
                "record_id": accepted.id,
            },
            event_id=stable_id("evt_opp_accept", date, accepted.id, length=20),
        )
        self.self_timeline.build_for_date(date, force=True)
        return {
            "ok": True,
            "opportunity": accepted.to_dict(),
            "ledger_entries": ledger_entries,
            "consequence": consequence_text,
            "rag_entry": memory.id,
            "world_event": event["id"],
            "repaired_asset": repaired_asset.to_dict() if repaired_asset else None,
        }

    def decline_opportunity(
        self, opportunity_id: str, date: str | None = None, note: str = ""
    ) -> dict:
        self.ensure_defaults()
        date = (
            date
            or self.economy.load_state().current_date
            or datetime.now().strftime("%Y-%m-%d")
        )
        target = self.opportunities.resolve_active(opportunity_id)
        if not target:
            return {
                "ok": False,
                "reason": "not_found_or_ambiguous",
                "id": opportunity_id,
            }

        declined = self.opportunities.decline(date, target.id, note=note)
        if not declined:
            return {"ok": False, "reason": "decline_failed", "id": opportunity_id}

        consequence_text = (
            f"她把「{declined.title}」先放下了。不是不能做，只是今天不想被它牵走。"
        )
        self.consequences.add(
            date=date,
            kind="declined_opportunity",
            intensity=max(
                0.18, min(0.55, declined.pressure * 0.35 + declined.desire * 0.2)
            ),
            text=consequence_text,
            days=1,
            tags=["opportunity", declined.kind],
        )
        memory = self.rag.add_entry(
            date=date,
            kind="opportunity_choice",
            title=f"放弃机会：{declined.title}",
            text=f"{declined.description} 选择结果：放弃。{note}".strip(),
            tags=["opportunity", "choice", "declined", declined.kind],
            refs={"opportunity_id": declined.id},
            importance=max(0.35, min(0.75, 0.42 + declined.pressure * 0.2)),
        )
        event = self.world_events.record(
            source="opportunity",
            event_type="opportunity_declined",
            title=f"放弃机会：{declined.title}",
            summary=f"{declined.description} {note}".strip(),
            date=date,
            entities=[
                {"kind": "opportunity", "id": declined.id, "name": declined.title}
            ],
            importance=max(0.35, min(0.75, 0.42 + declined.pressure * 0.2)),
            sensitivity="normal",
            tags=["opportunity", "declined", declined.kind],
            raw_ref={
                "module": "opportunities",
                "file": "opportunities/declined.json",
                "record_id": declined.id,
            },
            event_id=stable_id("evt_opp_decline", date, declined.id, length=20),
        )
        self.self_timeline.build_for_date(date, force=True)
        return {
            "ok": True,
            "opportunity": declined.to_dict(),
            "consequence": consequence_text,
            "rag_entry": memory.id,
            "world_event": event["id"],
        }

    def _get_latest_snapshot(self, date: str):
        try:
            return self.simulator.latest_snapshot
        except Exception:
            return None

    def _accepted_opportunity_consequence(self, opportunity: dict) -> str:
        title = opportunity.get("title", "这个机会")
        income = float(opportunity.get("income", 0) or 0)
        cost = float(opportunity.get("cost", 0) or 0)
        fatigue = float(opportunity.get("fatigue", 0) or 0)
        if income and fatigue > 0.25:
            return f"她接下了「{title}」。钱会到账，但肩颈和耳朵大概会替她记住这件事。"
        if income:
            return f"她接下了「{title}」。这不是长工，只是一段可以完成、也可以结束的自由安排。"
        if cost:
            return (
                f"她安排了「{title}」。钱少了一些，但这件事确实让今天更像自己的生活。"
            )
        return f"她接受了「{title}」，把它放进了今天的生活里。"

    def build_diary_prompt(
        self, date: str | None = None, force_simulation: bool = False
    ) -> str:
        self.ensure_defaults()
        snapshot = self.simulator.run(date, force=force_simulation)
        date_str = date or self.simulator.clock.today()
        mood_base = snapshot.mood_state.base_mood if snapshot.mood_state else "平静"
        goals_list = snapshot.goals_in_focus if snapshot.goals_in_focus else None
        affect = snapshot.affect_context if snapshot.affect_context else None
        dream_block = self.dreams.context_block(date_str, mood_base, goals_list, affect)
        story_block = self.story_chains.context_block(date_str)
        music_context = ""
        try:
            practice_note = self.music.daily_practice_segment(date_str)
            music_context = f"今天练了琴。{practice_note}" if practice_note else ""
        except Exception:
            music_context = ""
        style_block = ""
        try:
            import json

            style_path = self.data_dir / "diary_style.json"
            if style_path.exists():
                with open(style_path, "r", encoding="utf-8") as f:
                    style_data = json.load(f)
                guidance = []
                if style_data.get("vocabulary_richness", 0.5) > 0.65:
                    guidance.append("用更精确、更丰富的词汇")
                if style_data.get("emotional_depth", 0.4) > 0.6:
                    guidance.append("写更深层的感受和情绪")
                if style_data.get("paragraph_length", 0.5) < 0.35:
                    guidance.append("用短句，留白多一点")
                if style_data.get("metaphor_usage", 0.2) > 0.5:
                    guidance.append("适当使用隐喻和意象")
                if guidance:
                    style_block = "写作风格建议：" + "；".join(guidance) + "。"
        except Exception:
            pass
        # 日程上下文注入（Calendar 总登记台）
        schedule_block = ""
        try:
            if self.calendar_manager:
                sch = self.calendar_manager.get_active_schedule(date_str)
                if sch:
                    parts = []
                    parts.append(
                        f"今天你在「{sch.get('name')}」的第 {sch.get('day_number', '?')}/{sch.get('total_days', '?')} 天。"
                    )
                    phase = sch.get("phase_label") or sch.get("phase")
                    if phase:
                        parts.append(f"当前阶段：{phase}。")
                    desc = sch.get("description")
                    if desc:
                        parts.append(f"今天要做：{desc}。")
                    mood = sch.get("mood")
                    if mood:
                        parts.append(f"心情基调：{mood}。")
                    if sch.get("encounter_hint"):
                        parts.append(f"可能遇到：{sch.get('encounter_hint')}。")
                    if sch.get("thought_hint"):
                        parts.append(f"可能的想法：{sch.get('thought_hint')}。")
                    if sch.get("narrative_position"):
                        parts.append(sch.get("narrative_position"))
                    loc = sch.get("location_override")
                    if loc:
                        parts.append(
                            f"注意：今天你不在南溪巷，你在{loc}。不要生成在宅院/琴房/巷子的日常活动。"
                        )
                    schedule_block = "\n".join(parts)
        except Exception:
            pass
        return self.prompts.build_diary_prompt(
            snapshot,
            weather_block=self.weather.context_block(date_str),
            season_block=self.seasons.context_block(date_str),
            calendar_block=self.calendar.context_block(date_str),
            social_block=self.social.daily_context_block(date_str),
            health_block=self.physical_health.context_block(date_str),
            dream_block=dream_block,
            story_block=story_block,
            bgm_block=music_context,
            style_block=style_block,
            schedule_block=schedule_block,
        )

    def build_current_chat_injection(
        self, date: str | None = None, time_str: str | None = None
    ) -> str:
        self.ensure_defaults()
        current = self.current_state.get(date=date, time_str=time_str)
        date_str = date or self.simulator.clock.today()
        return self.prompts.build_chat_injection(
            current,
            weather_block=self.weather.context_block(date_str),
            season_block=self.seasons.context_block(date_str),
            calendar_block=self.calendar.context_block(date_str),
        )

    def build_context_surface(
        self,
        *,
        message: str = "",
        date: str | None = None,
        time_str: str | None = None,
        role: str = "owner",
        level: str = "auto",
    ) -> str:
        self.ensure_defaults()
        return self.context_surface.build(
            message=message,
            date=date or self.simulator.clock.today(),
            time_str=time_str or "",
            role=role,
            level=level,
        )

    def record_diary_written(
        self, date: str, content: str, title: str = "写下今天的日记"
    ) -> dict:
        summary = " ".join(str(content or "").split())[:240]
        event = self.self_timeline.record_diary(
            date=date,
            title=title,
            summary=summary,
        )
        return event

    def proactive_surface(
        self, date: str | None = None, target_session_id: str = ""
    ) -> dict:
        self.ensure_defaults()
        date = date or datetime.now().strftime("%Y-%m-%d")
        created = self.proactive_candidates.generate_from_events(
            date=date,
            target_session_id=target_session_id,
        )
        return {
            "ok": True,
            "date": date,
            "created": created,
            "candidates": self.proactive_candidates.list(limit=80),
            "audit": self.proactive_audit.recent(40),
            "quota": self.store.read_json("proactive", "quota_state.json", default={}),
        }

    def _record_world_outputs(self, date: str, tick_result: dict, snapshot) -> None:
        try:
            if isinstance(tick_result, dict) and not tick_result.get("skipped"):
                history_id = stable_id(
                    "world_history",
                    date,
                    (tick_result.get("changes") or {}).get("id", ""),
                )
                self.world_events.ingest_history_row(
                    {
                        "id": history_id,
                        "date": date,
                        "changes": tick_result.get("changes", {}),
                        "applied": tick_result.get("applied", {}),
                    }
                )
            self.world_events.record_snapshot(snapshot)
            self.self_timeline.build_for_date(date, force=True)
            self.proactive_candidates.generate_from_events(date=date)
        except Exception:
            # Event surface must never break the core simulator.
            pass

    def _provider_id(self, provider) -> str:
        if provider is None:
            return ""
        try:
            meta = provider.meta()
            if isinstance(meta, dict):
                return str(meta.get("id") or "")
            value = getattr(meta, "id", "")
            if value:
                return str(value)
        except Exception:
            pass
        for attr in ("provider_id", "id", "name"):
            value = getattr(provider, attr, "")
            if value:
                return str(value)
        return ""
