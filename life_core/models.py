"""
Dataclasses used by the v3 life simulation.

These models are plain JSON-compatible containers.  They avoid framework
dependencies so they can be used from AstrBot commands, local pages, tests, or
standalone scripts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .config import BASE_BALANCE, DEFAULT_BUDGETS, WORLD_VERSION


def _dict(data: dict | None) -> dict:
    return dict(data or {})


def _list(data: list | None) -> list:
    return list(data or [])


@dataclass
class WorldState:
    version: str = WORLD_VERSION
    balance: float = BASE_BALANCE
    financial_security: float = 0.62
    spending_temperature: float = 0.45
    work_pressure: float = 0.2
    work_fatigue: float = 0.15
    autonomy_need: float = 0.75
    reputation: float = 0.4
    network_strength: float = 0.3
    energy: float = 0.62
    current_date: str = ""
    last_world_tick: str = ""
    last_daily_simulation: str = ""
    budgets: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_BUDGETS))
    flags: dict[str, Any] = field(default_factory=dict)
    skills: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict | None) -> "WorldState":
        data = _dict(data)
        state = cls()
        for key in asdict(state):
            if key in data:
                setattr(state, key, data[key])
        if not isinstance(state.budgets, dict):
            state.budgets = dict(DEFAULT_BUDGETS)
        return state

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LedgerEntry:
    id: str
    date: str
    type: str
    category: str
    amount: float
    source: str
    description: str
    mood_hint: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "LedgerEntry":
        return cls(
            id=data.get("id", ""),
            date=data.get("date", ""),
            type=data.get("type", ""),
            category=data.get("category", ""),
            amount=float(data.get("amount", 0)),
            source=data.get("source", ""),
            description=data.get("description", ""),
            mood_hint=data.get("mood_hint", ""),
            metadata=_dict(data.get("metadata")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MoodState:
    base_mood: str = "平静"
    surface_mood: str = "平静"
    hidden_mood: str = ""
    dominant_pressure: str = ""
    afterglow: str = ""
    energy: float = 0.62
    tone_guidance: str = "正常对话，克制、准确，不主动解释自己。"
    private_thought: str = ""

    @classmethod
    def from_dict(cls, data: dict | None) -> "MoodState":
        data = _dict(data)
        state = cls()
        for key in asdict(state):
            if key in data:
                setattr(state, key, data[key])
        return state

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TimelineBlock:
    start: str
    end: str
    activity: str
    location: str = ""
    mood_delta: str = ""
    energy_delta: float = 0.0
    money_delta: float = 0.0
    source: str = "simulation"
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "TimelineBlock":
        return cls(
            start=data.get("start", "00:00"),
            end=data.get("end", "23:59"),
            activity=data.get("activity", ""),
            location=data.get("location", ""),
            mood_delta=data.get("mood_delta", ""),
            energy_delta=float(data.get("energy_delta", 0)),
            money_delta=float(data.get("money_delta", 0)),
            source=data.get("source", "simulation"),
            metadata=_dict(data.get("metadata")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Goal:
    id: str
    name: str
    price: float
    kind: str = "item"
    desire: float = 0.5
    rational_resistance: float = 0.5
    status: str = "watching"
    created_at: str = ""
    expires_at: str = ""
    story_ref: str = ""
    progress_note: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "Goal":
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            price=float(data.get("price", 0)),
            kind=data.get("kind", "item"),
            desire=float(data.get("desire", 0.5)),
            rational_resistance=float(data.get("rational_resistance", 0.5)),
            status=data.get("status", "watching"),
            created_at=data.get("created_at", ""),
            expires_at=data.get("expires_at", ""),
            story_ref=data.get("story_ref", ""),
            progress_note=data.get("progress_note", ""),
            metadata=_dict(data.get("metadata")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Asset:
    id: str
    name: str
    kind: str
    condition: float = 1.0
    emotional_value: float = 0.5
    repair_cost_estimate: float = 0.0
    status: str = "normal"
    story_ref: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "Asset":
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            kind=data.get("kind", ""),
            condition=float(data.get("condition", 1.0)),
            emotional_value=float(data.get("emotional_value", 0.5)),
            repair_cost_estimate=float(data.get("repair_cost_estimate", 0)),
            status=data.get("status", "normal"),
            story_ref=data.get("story_ref", ""),
            metadata=_dict(data.get("metadata")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class NPC:
    id: str
    name: str
    role: str
    relationship: float = 0.3
    trust: float = 0.3
    pressure: float = 0.0
    current_state: str = ""
    recent_story: str = ""
    next_possible_events: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    dialogue: str = ""
    emotional_state: str = ""

    # ── NPC分世界 新增字段 ──
    sub_type: str = "normal"  # "important" | "normal"
    movement_type: str = "fixed"  # "fixed" | "roaming" | "passive"
    home_grid: str = ""  # 归属格子坐标 "0,4"
    current_grid: str = ""  # 当前格子坐标
    roam_history: list[str] = field(default_factory=list)  # 漫游历史格
    owned_buildings: list[str] = field(default_factory=list)  # 拥有的建筑ID
    today_outline: str = ""  # 今日日记大纲
    tomorrow_outline: str = ""  # 明日日记大纲
    outline_updated_at: str = ""  # 大纲最后更新时间
    outline_source: str = ""  # "admin" | "joint"
    today_outline_consumed: bool = False  # 大纲已被日记消费
    npc_params: dict[str, Any] = field(default_factory=dict)  # NPC特有参数
    active: bool = True  # 是否活跃
    created_at: str = ""  # 创建日期
    updated_at: str = ""  # 最后更新日期

    @classmethod
    def from_dict(cls, data: dict) -> "NPC":
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            role=data.get("role", ""),
            relationship=float(data.get("relationship", 0.3)),
            trust=float(data.get("trust", 0.3)),
            pressure=float(data.get("pressure", 0)),
            current_state=data.get("current_state", ""),
            recent_story=data.get("recent_story", ""),
            next_possible_events=_list(data.get("next_possible_events")),
            tags=_list(data.get("tags")),
            metadata=_dict(data.get("metadata")),
            dialogue=data.get("dialogue", ""),
            emotional_state=data.get("emotional_state", ""),
            sub_type=data.get("sub_type", "normal"),
            movement_type=data.get("movement_type", "fixed"),
            home_grid=data.get("home_grid", ""),
            current_grid=data.get("current_grid", ""),
            roam_history=_list(data.get("roam_history")),
            owned_buildings=_list(data.get("owned_buildings")),
            today_outline=data.get("today_outline", ""),
            tomorrow_outline=data.get("tomorrow_outline", ""),
            outline_updated_at=data.get("outline_updated_at", ""),
            outline_source=data.get("outline_source", ""),
            today_outline_consumed=bool(data.get("today_outline_consumed", False)),
            npc_params=_dict(data.get("npc_params")),
            active=bool(data.get("active", True)),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Opportunity:
    id: str
    title: str
    kind: str
    starts_at: str = ""
    expires_at: str = ""
    cost: float = 0.0
    income: float = 0.0
    fatigue: float = 0.0
    desire: float = 0.5
    pressure: float = 0.0
    source: str = ""
    status: str = "active"
    description: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "Opportunity":
        return cls(
            id=data.get("id", ""),
            title=data.get("title", ""),
            kind=data.get("kind", ""),
            starts_at=data.get("starts_at", ""),
            expires_at=data.get("expires_at", ""),
            cost=float(data.get("cost", 0)),
            income=float(data.get("income", 0)),
            fatigue=float(data.get("fatigue", 0)),
            desire=float(data.get("desire", 0.5)),
            pressure=float(data.get("pressure", 0)),
            source=data.get("source", ""),
            status=data.get("status", "active"),
            description=data.get("description", ""),
            metadata=_dict(data.get("metadata")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Consequence:
    id: str
    date: str
    kind: str
    intensity: float
    text: str
    expires_at: str = ""
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "Consequence":
        return cls(
            id=data.get("id", ""),
            date=data.get("date", ""),
            kind=data.get("kind", ""),
            intensity=float(data.get("intensity", 0)),
            text=data.get("text", ""),
            expires_at=data.get("expires_at", ""),
            tags=_list(data.get("tags")),
            metadata=_dict(data.get("metadata")),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RAGEntry:
    id: str
    date: str
    kind: str
    title: str
    text: str
    tags: list[str] = field(default_factory=list)
    refs: dict[str, str] = field(default_factory=dict)
    importance: float = 0.5
    scope: str = "world"

    @classmethod
    def from_dict(cls, data: dict) -> "RAGEntry":
        return cls(
            id=data.get("id", ""),
            date=data.get("date", ""),
            kind=data.get("kind", ""),
            title=data.get("title", ""),
            text=data.get("text", ""),
            tags=_list(data.get("tags")),
            refs=_dict(data.get("refs")),
            importance=float(data.get("importance", 0.5)),
            scope=data.get("scope") or "world",
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LifeSnapshot:
    date: str
    world_state: WorldState
    timeline: list[TimelineBlock] = field(default_factory=list)
    mood_state: MoodState = field(default_factory=MoodState)
    affect_context: dict[str, Any] = field(default_factory=dict)
    economy_context: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    money_changes: list[dict[str, Any]] = field(default_factory=list)
    goals_in_focus: list[dict[str, Any]] = field(default_factory=list)
    npc_impacts: list[dict[str, Any]] = field(default_factory=list)
    opportunities: list[dict[str, Any]] = field(default_factory=list)
    diary_seeds: list[str] = field(default_factory=list)
    rag_refs: list[str] = field(default_factory=list)
    npc_mentions_today: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "LifeSnapshot":
        return cls(
            date=data.get("date", ""),
            world_state=WorldState.from_dict(data.get("world_state")),
            timeline=[TimelineBlock.from_dict(x) for x in data.get("timeline", [])],
            mood_state=MoodState.from_dict(data.get("mood_state")),
            affect_context=_dict(data.get("affect_context")),
            economy_context=_dict(data.get("economy_context")),
            events=_list(data.get("events")),
            money_changes=_list(data.get("money_changes")),
            goals_in_focus=_list(data.get("goals_in_focus")),
            npc_impacts=_list(data.get("npc_impacts")),
            opportunities=_list(data.get("opportunities")),
            diary_seeds=_list(data.get("diary_seeds")),
            rag_refs=_list(data.get("rag_refs")),
            npc_mentions_today=_list(data.get("npc_mentions_today")),
        )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["world_state"] = self.world_state.to_dict()
        data["timeline"] = [x.to_dict() for x in self.timeline]
        data["mood_state"] = self.mood_state.to_dict()
        return data


@dataclass
class CurrentSnapshot:
    now: str
    date: str
    location: str
    activity: str
    public_status: str
    mood_state: MoodState
    energy: float
    financial_pressure: float
    work_fatigue: float
    tone_guidance: str
    private_thought: str = ""
    affect_context: dict[str, Any] = field(default_factory=dict)
    active_goals: list[dict[str, Any]] = field(default_factory=list)
    active_opportunities: list[dict[str, Any]] = field(default_factory=list)
    recent_consequences: list[dict[str, Any]] = field(default_factory=list)
    rag_context: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "CurrentSnapshot":
        return cls(
            now=data.get("now", ""),
            date=data.get("date", ""),
            location=data.get("location", ""),
            activity=data.get("activity", ""),
            public_status=data.get("public_status", ""),
            mood_state=MoodState.from_dict(data.get("mood_state")),
            affect_context=_dict(data.get("affect_context")),
            energy=float(data.get("energy", 0.5)),
            financial_pressure=float(data.get("financial_pressure", 0)),
            work_fatigue=float(data.get("work_fatigue", 0)),
            tone_guidance=data.get("tone_guidance", ""),
            private_thought=data.get("private_thought", ""),
            active_goals=_list(data.get("active_goals")),
            active_opportunities=_list(data.get("active_opportunities")),
            recent_consequences=_list(data.get("recent_consequences")),
            rag_context=_list(data.get("rag_context")),
        )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["mood_state"] = self.mood_state.to_dict()
        return data
