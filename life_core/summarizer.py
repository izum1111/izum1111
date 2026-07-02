"""
Small deterministic summarizer for world data.

LLM summarization can be added later.  This file currently keeps history from
growing without requiring a provider.
"""

from __future__ import annotations

from collections import defaultdict

from .rag_store import RAGStore
from .storage import JsonStore


class WorldSummarizer:
    def __init__(self, store: JsonStore):
        self.store = store

    def summarize_rag_by_kind(self) -> dict:
        rows = [entry.to_dict() for entry in RAGStore(self.store).entries()]
        by_kind = defaultdict(list)
        for row in rows:
            by_kind[row.get("kind", "misc")].append(row)
        summaries = {}
        for kind, items in by_kind.items():
            recent = items[-12:]
            text = "；".join(
                f"{x.get('title')}: {x.get('text', '')[:80]}" for x in recent
            )
            summaries[kind] = {
                "count": len(items),
                "recent_summary": text,
            }
        self.store.write_json("rag", "summaries.json", data=summaries)
        return summaries

    def summarize_world_history(self, limit: int = 30) -> str:
        events = self.store.read_json("events", "history.json", default=[])
        changes = self.store.read_json("locations", "changes.json", default=[])
        world = self.store.read_json("world_history.json", default=[])
        parts = []
        for item in (events + changes + world)[-limit:]:
            date = item.get("date", "")
            desc = (
                item.get("description")
                or item.get("change")
                or item.get("reason")
                or ""
            )
            if not desc and item.get("changes"):
                ch = item["changes"]
                counts = []
                for key in (
                    "npc_updates",
                    "location_changes",
                    "network_changes",
                    "goal_updates",
                    "asset_updates",
                    "direct_impacts_on_phrolova",
                ):
                    if ch.get(key):
                        counts.append(f"{key}:{len(ch[key])}")
                desc = "世界变化 " + ", ".join(counts) if counts else ""
            if desc:
                parts.append(f"[{date}] {desc[:90]}")
        return "\n".join(parts)

    def build_digest(self, limit: int = 8) -> dict:
        state = self.store.read_json("state.json", default={})
        ledger = self.store.read_json("economy", "ledger.json", default=[])
        opportunities = {
            "active": self.store.read_json("opportunities", "active.json", default=[]),
            "accepted": self.store.read_json(
                "opportunities", "accepted.json", default=[]
            ),
            "declined": self.store.read_json(
                "opportunities", "declined.json", default=[]
            ),
        }
        pending_choices = [
            item
            for item in self.store.read_json(
                "events", "pending_choices.json", default=[]
            )
            if item.get("status", "pending") == "pending"
        ]
        rag_summary = self.summarize_rag_by_kind()
        rag_compactions = self.store.read_json("rag", "compactions.json", default=[])
        return {
            "state": {
                "date": state.get("current_date", ""),
                "balance": state.get("balance", 0),
                "financial_security": state.get("financial_security", 0),
                "spending_temperature": state.get("spending_temperature", 0),
                "work_pressure": state.get("work_pressure", 0),
                "work_fatigue": state.get("work_fatigue", 0),
            },
            "recent_ledger": ledger[-limit:],
            "opportunity_counts": {
                key: len(value) for key, value in opportunities.items()
            },
            "pending_choices": pending_choices[:limit],
            "rag_summary": rag_summary,
            "rag_compactions": rag_compactions[-5:],
            "recent_world_history": self.summarize_world_history(limit=limit),
        }
