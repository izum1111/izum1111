"""Runtime configuration helpers for phrolova_life_sim."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


DEFAULT_PLUGIN_CONFIG: dict[str, Any] = {
    "world_core": {
        "enable_current_state_injection": True,
        "use_v3_diary_generation": True,
    },
    "visibility": {
        "owner_user_ids": [],
        "friend_user_ids": [],
        "default_private_role": "owner",
        "default_group_role": "group_member",
    },
    "npc_soulmap": {
        "enabled": True,
        "auto_capture_enabled": True,
        "min_score": 0.55,
        "max_items_per_npc": 24,
        "prompt_limit": 6,
    },
    "startup": {
        "startup_tick_days": 2,
        "generate_yesterday_diary_on_startup": False,
        "sync_livingmemory_on_startup": False,
        "livingmemory_sync_limit": 0,
    },
    "automation": {
        "auto_llm_world_tick": False,
        "send_casual_reply_after_diary": False,
        "interesting_highlights_enabled": False,
        "interesting_highlights_min_score": 0.62,
        "interesting_highlights_max_items": 5,
        "daily_token_budget": 50000,
        "npc_diary_llm_max_per_week": 2,
    },
    "nickname": {
        "enabled": False,
        "group_id": "562065857",
        "platform_id": "",
        "candidate_count": 10,
        "max_length": 24,
        "avoid_repeat_days": 7,
    },
    "proactivity": {
        "enable_heartbeat": False,
        "interval_minutes": 30,
        "auto_thinking_days": 7,
        "daily_share": True,
        "event_notifications": True,
        "max_llm_calls_per_day": 3,
        "max_daily_candidates": 2,
        "min_interval_minutes": 180,
        "quiet_hours_start": 22,
        "quiet_hours_end": 8,
    },
    "token_budget": {
        "daily_soft_limit": 40000,
        "daily_hard_limit": 50000,
        "single_task_max_tokens": 12000,
    },
    "providers": {
        "default_provider_id": "",
        "task_provider_ids": {},
        "task_policies": {},
    },
    "economy": {
        "base_balance": 100000,
        "comfort_balance": 100000,
        "safety_reserve": 60000,
        "wealthy_balance": 200000,
    },
    "simulation": {
        "enable_npc_daily_storylines": True,
        "enable_goal_lifecycle": True,
        "enable_auto_opportunity_choice": True,
        "enable_daily_random_events": True,
    },
    "fatigue": {
        "rest_fatigue_threshold": 0.72,
        "rest_energy_threshold": 0.28,
        "rest_debt_threshold": 0.68,
        "max_work_streak": 3,
        "natural_recovery_quality": 0.08,
        "forced_recovery_quality": 0.26,
        "deep_recovery_quality": 0.34,
    },
    "rag": {
        "enable_rag_compaction": True,
        "compact_max_entries": 260,
        "compact_keep_recent": 140,
        "compact_min_importance": 0.78,
        "rag_max_results": 6,
        "rag_entry_char_limit": 900,
    },
    "rag_connection": {
        "enabled": False,
        "mysql_host": "localhost",
        "mysql_port": 3306,
        "mysql_user": "root",
        "mysql_password": "",
        "mysql_database": "phrolova_rag",
        "milvus_host": "localhost",
        "milvus_port": 19530,
        "milvus_user": "",
        "milvus_password": "",
        "embedding_provider": "dashscope",
        "embedding_model": "text-embedding-v3",
        "embedding_base_url": "",
        "embedding_api_key_env": "DASHSCOPE_API_KEY",
        "embedding_dim": 1024,
        "livingmemory_sync_enabled": False,
    },
    "pages": {
        "allow_world_actions": True,
        "default_rag_limit": 16,
        "default_npc_story_limit": 18,
    },
    "schedule": {
        "wake": "08:20",
        "morning_start": "09:00",
        "noon": "12:00",
        "afternoon": "14:00",
        "evening": "18:30",
        "night": "22:30",
    },
    "limits": {
        "world_changes": 5,
        "direct_impacts": 3,
        "economic_events": 3,
        "opportunities": 3,
        "npc_updates": 4,
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    merged = deepcopy(base)
    if not isinstance(override, dict):
        return merged
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _known_only(data: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    filtered: dict[str, Any] = {}
    if not isinstance(data, dict):
        return filtered
    for key, default_value in schema.items():
        if key not in data:
            continue
        value = data[key]
        if isinstance(default_value, dict):
            filtered[key] = _known_only(value, default_value)
        else:
            filtered[key] = value
    return filtered


def normalize_config(raw: Any) -> dict[str, Any]:
    data = {}
    if isinstance(raw, dict):
        data = dict(raw)
    elif raw is not None:
        for key in DEFAULT_PLUGIN_CONFIG:
            try:
                value = raw.get(key)
            except Exception:
                continue
            if value is not None:
                data[key] = value
    return deep_merge(DEFAULT_PLUGIN_CONFIG, _known_only(data, DEFAULT_PLUGIN_CONFIG))


def get_path(data: dict[str, Any], path: str, default: Any = None) -> Any:
    cur: Any = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def set_path(data: dict[str, Any], path: str, value: Any) -> None:
    cur: Any = data
    parts = path.split(".")
    for part in parts[:-1]:
        if not isinstance(cur.get(part), dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


def as_float(value: Any, default: float) -> float:
    try:
        if value is None or value == "":
            return float(default)
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def as_int(value: Any, default: int) -> int:
    try:
        if value is None or value == "":
            return int(default)
        return int(float(value))
    except (TypeError, ValueError):
        return int(default)


# Task 13: 配置预设
PRESETS = {
    "strict": {
        "economy": {
            "base_balance": 80000,
            "comfort_balance": 50000,
            "safety_reserve": 40000,
        },
        "fatigue": {
            "rest_fatigue_threshold": 0.55,
            "rest_energy_threshold": 0.18,
            "rest_debt_threshold": 0.48,
            "max_work_streak": 2,
        },
        "rag": {
            "enable_rag_compaction": True,
            "compact_max_entries": 180,
            "compact_min_importance": 0.82,
        },
        "limits": {"world_changes": 3, "direct_impacts": 2, "opportunities": 2},
        "automation": {
            "auto_llm_world_tick": False,
            "send_casual_reply_after_diary": False,
            "interesting_highlights_enabled": True,
            "interesting_highlights_min_score": 0.7,
            "interesting_highlights_max_items": 4,
            "daily_token_budget": 30000,
        },
        "npc_soulmap": {
            "enabled": True,
            "auto_capture_enabled": True,
            "min_score": 0.65,
            "max_items_per_npc": 18,
            "prompt_limit": 4,
        },
        "proactivity": {
            "enable_heartbeat": False,
            "daily_share": False,
            "event_notifications": False,
            "max_llm_calls_per_day": 1,
        },
    },
    "standard": {
        "economy": {
            "base_balance": 100000,
            "comfort_balance": 60000,
            "safety_reserve": 60000,
        },
        "fatigue": {
            "rest_fatigue_threshold": 0.62,
            "rest_energy_threshold": 0.25,
            "rest_debt_threshold": 0.58,
            "max_work_streak": 3,
        },
        "rag": {
            "enable_rag_compaction": True,
            "compact_max_entries": 260,
            "compact_min_importance": 0.78,
        },
        "limits": {"world_changes": 5, "direct_impacts": 3, "opportunities": 3},
        "automation": {
            "auto_llm_world_tick": False,
            "send_casual_reply_after_diary": True,
            "interesting_highlights_enabled": True,
            "interesting_highlights_min_score": 0.62,
            "interesting_highlights_max_items": 5,
            "daily_token_budget": 50000,
        },
        "npc_soulmap": {
            "enabled": True,
            "auto_capture_enabled": True,
            "min_score": 0.55,
            "max_items_per_npc": 24,
            "prompt_limit": 6,
        },
        "proactivity": {
            "enable_heartbeat": True,
            "interval_minutes": 30,
            "auto_thinking_days": 7,
            "daily_share": True,
            "event_notifications": True,
            "max_llm_calls_per_day": 3,
        },
    },
    "relaxed": {
        "economy": {
            "base_balance": 150000,
            "comfort_balance": 80000,
            "safety_reserve": 80000,
        },
        "fatigue": {
            "rest_fatigue_threshold": 0.72,
            "rest_energy_threshold": 0.32,
            "rest_debt_threshold": 0.72,
            "max_work_streak": 4,
        },
        "rag": {
            "enable_rag_compaction": True,
            "compact_max_entries": 400,
            "compact_min_importance": 0.7,
        },
        "limits": {"world_changes": 7, "direct_impacts": 4, "opportunities": 5},
        "automation": {
            "auto_llm_world_tick": True,
            "send_casual_reply_after_diary": True,
            "interesting_highlights_enabled": True,
            "interesting_highlights_min_score": 0.55,
            "interesting_highlights_max_items": 6,
            "daily_token_budget": 80000,
        },
        "npc_soulmap": {
            "enabled": True,
            "auto_capture_enabled": True,
            "min_score": 0.45,
            "max_items_per_npc": 36,
            "prompt_limit": 8,
        },
        "proactivity": {
            "enable_heartbeat": True,
            "interval_minutes": 15,
            "auto_thinking_days": 3,
            "daily_share": True,
            "event_notifications": True,
            "max_llm_calls_per_day": 5,
        },
    },
}


def apply_preset(name: str, config: dict) -> dict:
    preset = PRESETS.get(name)
    if not preset:
        return config
    import copy

    result = copy.deepcopy(config)
    for section, values in preset.items():
        result.setdefault(section, {}).update(values)
    return result
