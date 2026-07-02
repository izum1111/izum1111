"""Provider selection helper for task-specific LLM work."""

from __future__ import annotations

from typing import Any


class ProviderRouter:
    def __init__(self, runtime_get):
        self.runtime_get = runtime_get

    def provider_id_for(self, task: str, default: str = "") -> str:
        providers = self.runtime_get("providers", {}) or {}
        if not isinstance(providers, dict):
            return default
        task_map = providers.get("task_provider_ids", {})
        if isinstance(task_map, dict):
            value = str(task_map.get(task, "") or "").strip()
            if value:
                return value
        return str(providers.get("default_provider_id", "") or default or "").strip()

    def task_policy(self, task: str) -> dict[str, Any]:
        policies = self.runtime_get("providers.task_policies", {}) or {}
        if isinstance(policies, dict) and isinstance(policies.get(task), dict):
            return dict(policies[task])
        return {}
