"""Token usage accounting and soft/hard budget gates."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .storage import JsonStore, stable_id

LOW_PRIORITY_TASKS = {
    "rag_compaction",
    "npc_story",
    "proactive_candidate",
    "proactive_review",
    "reply_context",
    "webui_diagnostic",
    "config_draft",
    "memory_sync",
}


class TokenBudget:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("token")

    def ensure_defaults(self) -> None:
        self.store.ensure_json(
            "token",
            "usage.json",
            default={
                "totals": {},
                "by_day": {},
                "by_task": {},
                "by_provider": {},
                "by_day_task": {},
                "by_day_provider": {},
                "budget_skips": {},
                "recent": [],
            },
        )
        log_path = self.store.path("token", "usage_log.jsonl")
        if not log_path.exists():
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("", encoding="utf-8")

    def record(
        self,
        *,
        task: str,
        provider_id: str = "",
        model: str = "",
        prompt: str = "",
        completion: str = "",
        success: bool = True,
        latency_ms: int = 0,
        error: str = "",
        response: Any = None,
    ) -> dict[str, Any]:
        self.ensure_defaults()
        now = datetime.now()
        usage = self.extract_usage(response, prompt=prompt, completion=completion)
        task = str(task or "other")
        provider_id = str(
            provider_id or self._provider_from_response(response) or "default"
        )
        model = str(model or self._model_from_response(response) or provider_id)
        row = {
            "id": stable_id(
                "token",
                now.isoformat(timespec="seconds"),
                task,
                provider_id,
                usage["total_tokens"],
                length=18,
            ),
            "time": now.isoformat(timespec="seconds"),
            "date": now.strftime("%Y-%m-%d"),
            "task": task,
            "provider_id": provider_id,
            "model": model,
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "total_tokens": usage["total_tokens"],
            "estimated": usage["estimated"],
            "success": bool(success),
            "latency_ms": max(0, int(latency_ms or 0)),
            "error": str(error or "")[:200],
        }
        self.store.append_jsonl("token", "usage_log.jsonl", row=row)
        self._bump(row)
        return row

    def record_skip(
        self, *, task: str, reason: str, provider_id: str = ""
    ) -> dict[str, Any]:
        self.ensure_defaults()
        now = datetime.now()
        usage = self.store.read_json("token", "usage.json", default={})
        if not isinstance(usage, dict):
            usage = {}
        skips = usage.setdefault("budget_skips", {})
        today = now.strftime("%Y-%m-%d")
        bucket = skips.setdefault(today, {})
        bucket["count"] = int(bucket.get("count", 0) or 0) + 1
        bucket[reason] = int(bucket.get(reason, 0) or 0) + 1
        bucket["last_time"] = now.isoformat(timespec="seconds")
        recent = usage.setdefault("recent", [])
        row = {
            "time": now.isoformat(timespec="seconds"),
            "date": today,
            "task": task or "other",
            "provider_id": provider_id or "default",
            "success": False,
            "total_tokens": 0,
            "error": reason,
            "budget_skip": True,
        }
        if isinstance(recent, list):
            recent.append(row)
            usage["recent"] = recent[-240:]
        self.store.write_json("token", "usage.json", data=usage)
        return row

    def can_run_task(
        self, *, task: str, runtime_config: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        runtime_config = runtime_config or {}
        today_total = self.today_total()
        hard = self._limit(runtime_config, "hard")
        soft = self._limit(runtime_config, "soft")
        task = str(task or "other")
        if hard > 0 and today_total >= hard:
            return {
                "ok": False,
                "reason": "daily_hard_limit",
                "used": today_total,
                "limit": hard,
            }
        if soft > 0 and today_total >= soft and task in LOW_PRIORITY_TASKS:
            return {
                "ok": False,
                "reason": "daily_soft_limit",
                "used": today_total,
                "limit": soft,
            }
        return {
            "ok": True,
            "reason": "ok",
            "used": today_total,
            "hard_limit": hard,
            "soft_limit": soft,
        }

    def today_total(self, date: str | None = None) -> int:
        self.ensure_defaults()
        date = date or datetime.now().strftime("%Y-%m-%d")
        usage = self.store.read_json("token", "usage.json", default={})
        by_day = usage.get("by_day", {}) if isinstance(usage, dict) else {}
        bucket = by_day.get(date, {}) if isinstance(by_day, dict) else {}
        return (
            int(bucket.get("total_tokens", 0) or 0) if isinstance(bucket, dict) else 0
        )

    def summary(self, *, days: int = 7) -> dict[str, Any]:
        self.ensure_defaults()
        usage = self.store.read_json("token", "usage.json", default={})
        if not isinstance(usage, dict):
            usage = {}
        recent = usage.get("recent", [])
        if not isinstance(recent, list):
            recent = []
        return {
            "ok": True,
            "today_total": self.today_total(),
            "totals": usage.get("totals", {}),
            "by_day": usage.get("by_day", {}),
            "by_task": usage.get("by_task", {}),
            "by_provider": usage.get("by_provider", {}),
            "budget_skips": usage.get("budget_skips", {}),
            "recent": recent[-120:][::-1],
            "days": days,
        }

    def extract_usage(
        self, response: Any, *, prompt: str, completion: str
    ) -> dict[str, Any]:
        usage = None
        for candidate in (
            getattr(response, "usage", None),
            getattr(response, "token_usage", None),
            getattr(response, "raw_usage", None),
        ):
            if candidate:
                usage = candidate
                break
        prompt_tokens = self._usage_int(
            usage, "prompt_tokens", "input_tokens", "prompt", "input"
        )
        completion_tokens = self._usage_int(
            usage, "completion_tokens", "output_tokens", "completion", "output"
        )
        total_tokens = self._usage_int(usage, "total_tokens", "total")
        estimated = False
        if total_tokens <= 0:
            if prompt_tokens <= 0:
                prompt_tokens = self.estimate_tokens(prompt)
                estimated = True
            if completion_tokens <= 0:
                completion_tokens = self.estimate_tokens(completion)
                estimated = True
            total_tokens = prompt_tokens + completion_tokens
        elif prompt_tokens <= 0 and completion_tokens <= 0:
            prompt_tokens = self.estimate_tokens(prompt)
            completion_tokens = max(0, total_tokens - prompt_tokens)
            estimated = True
        return {
            "prompt_tokens": max(0, int(prompt_tokens)),
            "completion_tokens": max(0, int(completion_tokens)),
            "total_tokens": max(0, int(total_tokens)),
            "estimated": estimated or usage is None,
        }

    def estimate_tokens(self, text: Any) -> int:
        raw = str(text or "")
        if not raw:
            return 0
        ascii_chars = sum(1 for ch in raw if ord(ch) < 128)
        non_ascii_chars = len(raw) - ascii_chars
        return max(1, int(ascii_chars / 4.0 + non_ascii_chars / 1.6))

    def _bump(self, row: dict[str, Any]) -> None:
        usage = self.store.read_json("token", "usage.json", default={})
        if not isinstance(usage, dict):
            usage = {}
        task = row["task"]
        provider = row["provider_id"]
        day = row["date"]
        targets = [
            usage.setdefault("totals", {}),
            usage.setdefault("by_day", {}).setdefault(day, {}),
            usage.setdefault("by_task", {}).setdefault(task, {}),
            usage.setdefault("by_provider", {}).setdefault(provider, {}),
            usage.setdefault("by_day_task", {})
            .setdefault(day, {})
            .setdefault(task, {}),
            usage.setdefault("by_day_provider", {})
            .setdefault(day, {})
            .setdefault(provider, {}),
        ]
        for bucket in targets:
            self._bump_bucket(bucket, row)
        recent = usage.setdefault("recent", [])
        if isinstance(recent, list):
            recent.append(row)
            usage["recent"] = recent[-240:]
        usage["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.store.write_json("token", "usage.json", data=usage)

    def _bump_bucket(self, bucket: dict[str, Any], row: dict[str, Any]) -> None:
        bucket["calls"] = int(bucket.get("calls", 0) or 0) + 1
        bucket["success"] = int(bucket.get("success", 0) or 0) + (
            1 if row.get("success") else 0
        )
        bucket["errors"] = int(bucket.get("errors", 0) or 0) + (
            0 if row.get("success") else 1
        )
        for key in ("prompt_tokens", "completion_tokens", "total_tokens", "latency_ms"):
            bucket[key] = int(bucket.get(key, 0) or 0) + int(row.get(key, 0) or 0)
        bucket["last_time"] = row.get("time", "")

    def _limit(self, runtime_config: dict[str, Any], kind: str) -> int:
        token_cfg = (
            runtime_config.get("token_budget", {})
            if isinstance(runtime_config, dict)
            else {}
        )
        automation = (
            runtime_config.get("automation", {})
            if isinstance(runtime_config, dict)
            else {}
        )
        if kind == "hard":
            raw = token_cfg.get(
                "daily_hard_limit", automation.get("daily_token_budget", 50000)
            )
        else:
            raw = token_cfg.get(
                "daily_soft_limit",
                int(float(automation.get("daily_token_budget", 50000) or 50000) * 0.8),
            )
        try:
            return max(0, int(float(raw)))
        except (TypeError, ValueError):
            return 0

    def _usage_int(self, usage: Any, *keys: str) -> int:
        if not usage:
            return 0
        for key in keys:
            current = usage
            for part in key.split("."):
                if isinstance(current, dict):
                    current = current.get(part)
                else:
                    current = getattr(current, part, None)
                if current is None:
                    break
            try:
                value = int(current)
            except (TypeError, ValueError):
                value = 0
            if value > 0:
                return value
        return 0

    def _provider_from_response(self, response: Any) -> str:
        if response is None:
            return ""
        for key in ("provider_id", "llm_provider_id", "chat_provider_id"):
            value = getattr(response, key, "")
            if value:
                return str(value)
        return ""

    def _model_from_response(self, response: Any) -> str:
        if response is None:
            return ""
        for key in ("model", "model_name"):
            value = getattr(response, key, "")
            if value:
                return str(value)
        return ""
