"""
NPC event library and daily activity library managers.

NPCEventLibrary: per-important-NPC event template library.
DailyActivityLibrary: shared daily activity templates used as fallback.
"""

from __future__ import annotations

import json
import os
import random
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .storage import JsonStore


# ─────────────────────────────────────────────
# NPCEventLibrary
# ─────────────────────────────────────────────


class NPCEventLibrary:
    """
    Per-NPC event template library manager.
    Each important NPC has its own JSON file at data/world/npc_events/{npc_id}_events.json.
    """

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir) / "npc_events"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._recent_ids: dict[str, list[str]] = {}
        self._recent_dates: dict[str, dict[str, int]] = {}

    def _path(self, npc_id: str) -> Path:
        return self.data_dir / f"{npc_id}_events.json"

    def load(self, npc_id: str) -> dict[str, Any]:
        """Load an NPC's event library. Returns empty structure if missing."""
        fp = self._path(npc_id)
        if not fp.exists():
            return self._empty_library(npc_id)
        with open(fp, "r", encoding="utf-8") as f:
            return json.load(f)

    def save(self, npc_id: str, library: dict[str, Any]) -> None:
        """Save an NPC's event library."""
        library["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        fp = self._path(npc_id)
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(library, f, ensure_ascii=False, indent=2)

    def _empty_library(self, npc_id: str) -> dict[str, Any]:
        return {
            "version": "2.0.0",
            "npc_id": npc_id,
            "npc_name": "",
            "updated_at": "",
            "categories": {
                "workday": {"label": "工作日事件", "templates": []},
                "weekend": {"label": "周末事件", "templates": []},
                "special": {"label": "特殊事件", "templates": []},
            },
        }

    # ─── CRUD ───

    def get_template(self, npc_id: str, template_id: str) -> dict[str, Any] | None:
        """Get a specific template by ID."""
        lib = self.load(npc_id)
        for cat in lib.get("categories", {}).values():
            for tpl in cat.get("templates", []):
                if tpl.get("id") == template_id:
                    return tpl
        return None

    def add_template(
        self, npc_id: str, category: str, template: dict[str, Any]
    ) -> bool:
        """Add a template to a category. Returns False if category not found."""
        lib = self.load(npc_id)
        cats = lib.get("categories", {})
        if category not in cats:
            return False
        cats[category].setdefault("templates", []).append(template)
        self.save(npc_id, lib)
        return True

    def edit_template(
        self, npc_id: str, template_id: str, updates: dict[str, Any]
    ) -> bool:
        """Edit a template's fields. Returns False if not found."""
        lib = self.load(npc_id)
        for cat in lib.get("categories", {}).values():
            for tpl in cat.get("templates", []):
                if tpl.get("id") == template_id:
                    tpl.update(updates)
                    self.save(npc_id, lib)
                    return True
        return False

    def delete_template(self, npc_id: str, template_id: str) -> bool:
        """Delete a template. Returns False if not found."""
        lib = self.load(npc_id)
        for cat in lib.get("categories", {}).values():
            templates = cat.get("templates", [])
            for i, tpl in enumerate(templates):
                if tpl.get("id") == template_id:
                    cat["templates"].pop(i)
                    self.save(npc_id, lib)
                    return True
        return False

    def list_templates(self, npc_id: str, category: str = "") -> list[dict[str, Any]]:
        """List templates, optionally filtered by category."""
        lib = self.load(npc_id)
        result = []
        for cat_name, cat_data in lib.get("categories", {}).items():
            if category and cat_name != category:
                continue
            for tpl in cat_data.get("templates", []):
                result.append({"category": cat_name, **tpl})
        return result

    def exists(self, npc_id: str) -> bool:
        return self._path(npc_id).exists()

    # ─── Sampling ───

    def sample(
        self, npc_id: str, date: str = "", weekday: int = 0, relationship: float = 0.5
    ) -> dict[str, Any] | None:
        """
        Sample a template by weekday.
        - weekday 1-5 → workday
        - weekday 6-7 → weekend
        - Never returns 'special' — those are only returned by sample_special().
        - Relationship below 0.2 reduces event frequency.
        Returns a dict with morning/midday/afternoon/evening/conclusion keys.
        """
        lib = self.load(npc_id)
        cat_key = "weekend" if weekday >= 6 else "workday"
        templates = lib.get("categories", {}).get(cat_key, {}).get("templates", [])
        if not templates:
            return None
        if relationship < 0.2 and random.random() < (0.2 - relationship) * 2:
            return None
        recent = self._recent_ids.get(npc_id, [])
        available = [t for t in templates if t.get("id") not in recent]
        if not available:
            available = templates
        picked = self._pick_weighted(available)
        if picked:
            self._track_template_usage(npc_id, picked.get("id", ""))
        return picked

    def sample_special(
        self, npc_id: str, weather: dict[str, Any] | None = None, date: str = ""
    ) -> dict[str, Any] | None:
        """Check and sample a special event template. Returns None if none match."""
        lib = self.load(npc_id)
        templates = lib.get("categories", {}).get("special", {}).get("templates", [])
        if not templates:
            return None
        # Dedup: filter out templates used in last 7 days
        recent = self._recent_ids.get(npc_id, [])
        available = [t for t in templates if t.get("id") not in recent]
        if not available:
            available = templates
        if random.random() < 0.3:
            picked = self._pick_weighted(available)
            if picked:
                self._track_template_usage(npc_id, picked.get("id", ""))
            return picked
        return None

    def sample_with_outline(self, npc: "NPC", outline: str) -> dict[str, Any]:
        """
        Build a story-frame from an admin outline.
        The outline overrides random sampling entirely.
        Returns a single-block dict with 'story_blocks' containing the outline text.
        """
        return {
            "id": "outline_driven",
            "name": "大纲驱动",
            "story_blocks": {
                "morning": "",
                "midday": "",
                "afternoon": "",
                "evening": "",
            },
            "outline_raw": outline,
            "mood_range": ["平静"],
            "conclusion_options": [""],
        }

    def generate_dynamic_event(
        self, npc_id: str, npc_name: str, date: str, state_hint: str = ""
    ) -> dict[str, Any] | None:
        """Generate a dynamic event template when few are available."""
        templates = self.list_templates(npc_id)
        if len(templates) >= 3:
            return None

        from datetime import datetime as dt

        season = ""
        month = dt.strptime(date, "%Y-%m-%d").month if date else 0
        if month in (3, 4, 5):
            season = "春"
        elif month in (6, 7, 8):
            season = "夏"
        elif month in (9, 10, 11):
            season = "秋"
        else:
            season = "冬"

        template_id = f"{npc_id}_dynamic_{hash(date) % 100000}"
        return {
            "id": template_id,
            "name": f"动态事件-{season}季",
            "weight": 1.0,
            "season": season,
            "mood_match": "全",
            "time_slot": "全",
            "story_blocks": {
                "morning": f"{npc_name}今天一早就注意到了天气的变化。{season}天的晨光不太一样。",
                "midday": "",
                "afternoon": f"{state_hint or f'下午的{season}风里有些熟悉的气味。'}",
                "evening": f"傍晚之前，{npc_name}把这个季节的又一个日子收进了记忆里。",
            },
            "mood_range": ["平静"],
            "conclusion_options": [f"这一天就这么过去了。{season}天还长。"],
        }

    def _track_template_usage(self, npc_id: str, template_id: str) -> None:
        if npc_id not in self._recent_dates:
            self._recent_dates[npc_id] = {}
        self._recent_dates[npc_id][template_id] = 0
        for tid in list(self._recent_dates.get(npc_id, {}).keys()):
            if tid != template_id:
                self._recent_dates[npc_id][tid] = (
                    self._recent_dates[npc_id].get(tid, 0) + 1
                )
        self._recent_dates[npc_id] = {
            tid: days for tid, days in self._recent_dates[npc_id].items() if days < 7
        }
        self._recent_ids[npc_id] = list(self._recent_dates[npc_id].keys())

    def sample_by_context(
        self,
        npc_id: str,
        date: str = "",
        weekday: int = 0,
        season: str = "",
        mood: str = "",
        time_slot: str = "",
        relationship: float = 0.5,
    ) -> dict[str, Any] | None:
        """Sample a template matching season, mood, and time slot context."""
        lib = self.load(npc_id)
        cat_key = "weekend" if weekday >= 6 else "workday"
        templates = lib.get("categories", {}).get(cat_key, {}).get("templates", [])
        if not templates:
            return None

        if relationship < 0.2 and random.random() < (0.2 - relationship) * 2:
            return None

        if season:
            season_matched = [
                t for t in templates if t.get("season", "全") in (season, "全")
            ]
            if season_matched:
                templates = season_matched

        if mood:
            mood_matched = [
                t for t in templates if t.get("mood_match", "全") in (mood, "全")
            ]
            if mood_matched:
                templates = mood_matched

        if time_slot:
            slot_matched = [
                t for t in templates if t.get("time_slot", "全") in (time_slot, "全")
            ]
            if slot_matched:
                templates = slot_matched

        recent = self._recent_ids.get(npc_id, [])
        available = [t for t in templates if t.get("id") not in recent]
        if not available:
            available = templates

        picked = self._pick_weighted(available)
        if picked:
            self._track_template_usage(npc_id, picked.get("id", ""))
        return picked

    @staticmethod
    def _pick_weighted(templates: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Pick a template by weight."""
        if not templates:
            return None
        weights = [float(t.get("weight", 1.0)) for t in templates]
        total = sum(weights)
        if total <= 0:
            return templates[0]
        r = random.random() * total
        for t, w in zip(templates, weights):
            r -= w
            if r <= 0:
                return t
        return templates[-1]

    def create_default(self, npc_id: str, npc_name: str) -> dict[str, Any]:
        """Create a minimal event library for a newly added NPC."""
        lib = self._empty_library(npc_id)
        lib["npc_name"] = npc_name
        lib["categories"]["workday"]["templates"] = [
            {
                "id": f"{npc_id}_wd_default",
                "name": "平常的一天",
                "weight": 1.0,
                "story_blocks": {
                    "morning": f"{npc_name}今天一早起来，像往常一样开始了一天的生活。",
                    "midday": f"中午休息了一会儿。今天的天气还不错。",
                    "afternoon": f"下午处理了一些日常事务，没什么特别的事。",
                    "evening": f"傍晚时分，{npc_name}停下来歇了歇。今天就这么过去了。",
                },
                "mood_range": ["平静"],
                "conclusion_options": [f"{npc_name}把今天的事做完，关上了门。"],
            },
        ]
        lib["categories"]["weekend"]["templates"] = [
            {
                "id": f"{npc_id}_we_default",
                "name": "普通的周末",
                "weight": 1.0,
                "story_blocks": {
                    "morning": f"周末到了，{npc_name}比平时起得晚了一些。",
                    "afternoon": f"下午出门走了走，遇到了几个熟人，聊了几句。",
                    "evening": f"天黑了才回家。周末的时间总是过得特别快。",
                },
                "mood_range": ["轻松"],
                "conclusion_options": [f"{npc_name}觉得这个周末还不错。"],
            },
        ]
        self.save(npc_id, lib)
        return lib


# ─────────────────────────────────────────────
# DailyActivityLibrary
# ─────────────────────────────────────────────


class DailyActivityLibrary:
    """
    Shared daily activity templates used as fallback when event library
    has no matching template for the day.
    """

    def __init__(self, data_dir: str | Path):
        self.path = Path(data_dir) / "daily_activity_library.json"

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        with open(self.path, "r", encoding="utf-8") as f:
            return json.load(f)

    def save(self, data: dict[str, Any]) -> None:
        data["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {
            "version": "2.0.0",
            "description": "通用日常活动模板库",
            "last_updated": "",
            "weekday": {"label": "工作日日常", "templates": []},
            "weekend": {"label": "周末日常", "templates": []},
        }

    def sample_weekday(self) -> dict[str, Any] | None:
        data = self.load()
        return NPCEventLibrary._pick_weighted(
            data.get("weekday", {}).get("templates", [])
        )

    def sample_weekend(self) -> dict[str, Any] | None:
        data = self.load()
        return NPCEventLibrary._pick_weighted(
            data.get("weekend", {}).get("templates", [])
        )

    def sample(self, weekday: int) -> dict[str, Any] | None:
        if weekday >= 6:
            return self.sample_weekend()
        return self.sample_weekday()

    # ─── CRUD ───

    def add_template(self, category: str, template: dict[str, Any]) -> bool:
        data = self.load()
        cat = data.get(category)
        if cat is None:
            return False
        cat.setdefault("templates", []).append(template)
        self.save(data)
        return True

    def edit_template(self, template_id: str, updates: dict[str, Any]) -> bool:
        data = self.load()
        for cat_key in ("weekday", "weekend"):
            for tpl in data.get(cat_key, {}).get("templates", []):
                if tpl.get("id") == template_id:
                    tpl.update(updates)
                    self.save(data)
                    return True
        return False

    def delete_template(self, template_id: str) -> bool:
        data = self.load()
        for cat_key in ("weekday", "weekend"):
            templates = data.get(cat_key, {}).get("templates", [])
            for i, tpl in enumerate(templates):
                if tpl.get("id") == template_id:
                    templates.pop(i)
                    self.save(data)
                    return True
        return False

    def list_templates(self, category: str = "") -> list[dict[str, Any]]:
        data = self.load()
        result = []
        for cat_key in ("weekday", "weekend"):
            if category and cat_key != category:
                continue
            for tpl in data.get(cat_key, {}).get("templates", []):
                result.append({"category": cat_key, **tpl})
        return result
