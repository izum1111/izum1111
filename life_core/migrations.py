"""Lightweight world data migrations."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .storage import JsonStore
from ..plugin_settings import DEFAULT_PLUGIN_CONFIG

DATA_VERSION = "2.5.0-rag-connection"


class DataMigrationManager:
    def __init__(self, store: JsonStore):
        self.store = store

    def run(self) -> dict[str, Any]:
        state = self.store.ensure_json(
            "migrations.json",
            default={"data_version": "", "history": []},
        )
        if not isinstance(state, dict):
            state = {"data_version": "", "history": []}
        if state.get("data_version") == DATA_VERSION:
            return {"ok": True, "changed": False, "data_version": DATA_VERSION}
        changes = []
        changes.extend(self._ensure_runtime_fields())
        changes.extend(self._ensure_rag_connection_fields())
        changes.extend(self._ensure_new_dirs())
        state["data_version"] = DATA_VERSION
        history = state.setdefault("history", [])
        if isinstance(history, list):
            history.append(
                {
                    "to": DATA_VERSION,
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "changes": changes,
                }
            )
            state["history"] = history[-50:]
        self.store.write_json("migrations.json", data=state)
        return {
            "ok": True,
            "changed": True,
            "data_version": DATA_VERSION,
            "changes": changes,
        }

    def version(self) -> str:
        data = self.store.read_json("migrations.json", default={})
        return str(data.get("data_version") or "") if isinstance(data, dict) else ""

    def _ensure_runtime_fields(self) -> list[str]:
        settings = self.store.read_json("settings.json", default={})
        if not isinstance(settings, dict):
            return []
        runtime = settings.setdefault("runtime_config", {})
        if not isinstance(runtime, dict):
            runtime = {}
            settings["runtime_config"] = runtime
        changed = []
        visibility = runtime.setdefault("visibility", {})
        if isinstance(visibility, dict):
            for key, value in (
                ("owner_user_ids", []),
                ("friend_user_ids", []),
                ("default_private_role", "owner"),
                ("default_group_role", "group_member"),
            ):
                if key not in visibility:
                    visibility[key] = value
                    changed.append(f"visibility.{key}")
        token = runtime.setdefault("token_budget", {})
        if isinstance(token, dict):
            for key, value in (
                ("daily_soft_limit", 40000),
                ("daily_hard_limit", 50000),
            ):
                if key not in token:
                    token[key] = value
                    changed.append(f"token_budget.{key}")
        providers = runtime.setdefault("providers", {})
        if isinstance(providers, dict) and "task_provider_ids" not in providers:
            providers["task_provider_ids"] = {}
            changed.append("providers.task_provider_ids")
        if changed:
            self.store.write_json("settings.json", data=settings)
        return changed

    def _ensure_rag_connection_fields(self) -> list[str]:
        """Ensure RAG database connection runtime fields exist.

        Returns:
            Names of fields added to runtime configuration.
        """
        settings = self.store.read_json("settings.json", default={})
        if not isinstance(settings, dict):
            return []
        runtime = settings.setdefault("runtime_config", {})
        if not isinstance(runtime, dict):
            runtime = {}
            settings["runtime_config"] = runtime
        defaults = DEFAULT_PLUGIN_CONFIG.get("rag_connection", {})
        section = runtime.setdefault("rag_connection", {})
        if not isinstance(section, dict):
            section = {}
            runtime["rag_connection"] = section
        changed = []
        for key, value in defaults.items():
            if key not in section:
                section[key] = value
                changed.append(f"rag_connection.{key}")
        if changed:
            self.store.write_json("settings.json", data=settings)
        return changed

    def _ensure_new_dirs(self) -> list[str]:
        changed = []
        for name in ("events_log", "timeline", "proactive", "token"):
            path = self.store.ensure_dir(name)
            if path.exists():
                changed.append(f"dir:{name}")
        return changed
