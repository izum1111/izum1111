"""
Health and physical state tracker.

Tracks energy, eye strain (right eye sensitivity), hand condition,
and minor ailments. Feeds into mood and timeline.
"""

from __future__ import annotations

import json
import math
import os
import random
import zipfile
from datetime import datetime
from pathlib import Path

from .rag_store import RAGStore
from .storage import JsonStore, stable_id

EYE_STRAIN_TRIGGERS = ["强光", "长时间用眼", "疲劳", "熬夜"]
HAND_STRAIN_TRIGGERS = ["长时间练琴", "排练强度大", "天气潮湿"]


class HealthManager:
    """Tracks physical health state that affects daily life."""

    def __init__(self, store: JsonStore):
        self.store = store

    def ensure_defaults(self) -> None:
        self.store.ensure_json(
            "health",
            "state.json",
            default={
                "eye_strain": 0.0,
                "hand_fatigue": 0.0,
                "sleep_quality": 0.7,
                "general_health": 0.9,
                "last_updated": "",
            },
        )

    def load(self) -> dict:
        return self.store.read_json(
            "health",
            "state.json",
            default={
                "eye_strain": 0.0,
                "hand_fatigue": 0.0,
                "sleep_quality": 0.7,
                "general_health": 0.9,
            },
        )

    def save(self, state: dict, date: str) -> None:
        state["last_updated"] = date
        self.store.write_json("health", "state.json", data=state)

    def apply_daily(
        self,
        date: str,
        hours_practice: float = 1.5,
        hours_screen: float = 1.0,
        slept_well: bool | None = None,
        weather: str = "",
    ) -> dict:
        state = self.load()
        rng = random.Random(stable_id("health", date))

        # Eye strain
        eye_delta = hours_screen * 0.03 + hours_practice * 0.02
        if "晴" in weather and hours_screen > 2:
            eye_delta += 0.05
        if rng.random() < 0.08:
            eye_delta += 0.15  # random flare-up
        state["eye_strain"] = max(0.0, min(1.0, state["eye_strain"] + eye_delta * 0.3))

        # Natural decay
        state["eye_strain"] = max(0.0, state["eye_strain"] - 0.05)

        # Hand fatigue
        hand_delta = hours_practice * 0.04
        state["hand_fatigue"] = max(
            0.0, min(1.0, state["hand_fatigue"] + hand_delta * 0.3)
        )
        state["hand_fatigue"] = max(0.0, state["hand_fatigue"] - 0.03)

        # Sleep quality
        if slept_well is not None:
            state["sleep_quality"] = 0.8 if slept_well else 0.35
        else:
            state["sleep_quality"] = max(
                0.2, min(0.95, state["sleep_quality"] + rng.uniform(-0.1, 0.08))
            )

        self.save(state, date)
        return state

    def eye_strain_hint(self, state: dict) -> str:
        if state.get("eye_strain", 0) > 0.7:
            return "右眼有点疼，光线强的时候会更明显。她可能用头发遮一下。"
        if state.get("eye_strain", 0) > 0.4:
            return "右眼有一点不舒服，不算严重但会注意避光。"
        return ""

    def hand_hint(self, state: dict) -> str:
        if state.get("hand_fatigue", 0) > 0.6:
            return "手指有点酸，握弓的时候能感觉到。"
        if state.get("hand_fatigue", 0) > 0.35:
            return "右手食指关节处有一点酸，不仔细感觉不到。"
        return ""

    def sleep_hint(self, state: dict) -> str:
        sq = state.get("sleep_quality", 0.7)
        if sq < 0.3:
            return "昨晚没睡好，早上起来眼皮很重。"
        if sq < 0.55:
            return "睡得一般，醒了之后在床上躺了一会儿才起来。"
        if sq > 0.85:
            return "昨晚睡得很好，醒来的时候天已经亮了。"
        return ""

    def health_status(self) -> str:
        """Return health tier: healthy / sub_optimal / unwell / sick."""
        state = self.load()
        gh = state.get("general_health", 0.9)
        if gh >= 0.7:
            return "healthy"
        if gh >= 0.4:
            return "sub_optimal"
        if gh >= 0.2:
            return "unwell"
        return "sick"

    def health_status_cn(self) -> str:
        return {
            "healthy": "健康",
            "sub_optimal": "亚健康",
            "unwell": "不适",
            "sick": "生病",
        }.get(self.health_status(), "健康")

    def check_ailment_trigger(
        self, date: str, trigger_type: str, fatigue: float, weather: str
    ) -> dict | None:
        """Check if a health incident should trigger. Returns event dict or None."""
        import random

        rng = random.Random(stable_id("ailment", date, trigger_type))
        state = self.load()
        # Base probabilities
        if trigger_type == "cold":
            base_p = 0.12
            if any(w in weather for w in ("雨", "雪", "冬")):
                base_p *= 1.5
            if fatigue > 0.7:
                base_p *= 1.3
        elif trigger_type == "injury":
            base_p = 0.08
            if fatigue > 0.6:
                base_p *= 1.2
        else:
            base_p = 0.05
        if rng.random() >= base_p:
            return None
        # Determine duration and severity
        days = rng.randint(2, 4) if trigger_type == "cold" else rng.randint(3, 7)
        severity = rng.random() * 0.3  # health drain per day
        state["general_health"] = max(
            0.05, state.get("general_health", 0.9) - severity * days
        )
        state[f"{trigger_type}_active"] = True
        state[f"{trigger_type}_days_left"] = days
        state[f"{trigger_type}_severity"] = severity
        self.save(state, date)
        return {
            "id": stable_id("ailment", date, trigger_type),
            "kind": "health_incident",
            "type": trigger_type,
            "days": days,
            "severity": round(severity, 3),
            "description": "感冒了，头有点沉，嗓子也不太舒服。"
            if trigger_type == "cold"
            else "不小心受伤了，需要休息几天。",
        }

    def heal_daily(self, date: str, rest: bool = False) -> dict:
        """Apply daily healing. Returns updated state."""
        state = self.load()
        # Natural recovery
        state["general_health"] = min(1.0, state.get("general_health", 0.9) + 0.05)
        # Active ailment resolution
        for key in ("cold_active", "injury_active"):
            if state.get(key):
                days_key = key.replace("_active", "_days_left")
                state[days_key] = state.get(days_key, 0) - 1
                if state.get(days_key, 0) <= 0:
                    state[key] = False
        if rest:
            state["general_health"] = min(1.0, state["general_health"] + 0.05)
        self.save(state, date)
        return state

    def context_block(self, date: str) -> str:
        state = self.load()
        lines = []
        for hint_fn in [self.eye_strain_hint, self.hand_hint, self.sleep_hint]:
            hint = hint_fn(state)
            if hint:
                lines.append(hint)
        return "\n".join(lines) if lines else ""


class WorldHealthChecker:
    """Validates world data files and creates/restores backups."""

    def __init__(self, store: JsonStore):
        self.store = store

    def check(self, repair: bool = False) -> dict:
        data_dir = Path(self.store.root)
        issues: list[dict] = []
        files_checked = 0
        errors = 0
        warnings = 0

        # Check required directories and files
        required_items = [
            ("state.json", "file"),
            ("economy", "dir"),
            ("events", "dir"),
            ("work", "dir"),
            ("goals", "dir"),
            ("npcs", "dir"),
            ("locations", "dir"),
            ("rag", "dir"),
            ("daily_snapshots", "dir"),
        ]
        for name, kind in required_items:
            path = data_dir / name
            files_checked += 1
            if kind == "file" and not path.exists():
                issues.append(
                    {
                        "severity": "error" if name == "state.json" else "warning",
                        "path": str(path),
                        "message": f"缺少{name}",
                    }
                )
                errors += 1
            elif kind == "dir" and not path.is_dir():
                path.mkdir(parents=True, exist_ok=True)

        # Validate JSON files
        for fpath in data_dir.rglob("*.json"):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    json.load(f)
                files_checked += 1
            except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
                rel = fpath.relative_to(data_dir)
                issues.append(
                    {
                        "severity": "error",
                        "path": str(rel),
                        "message": f"JSON解析失败: {e}",
                    }
                )
                errors += 1

        # Validate JSONL files
        for fpath in data_dir.rglob("*.jsonl"):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            json.loads(line)
                files_checked += 1
            except (json.JSONDecodeError, OSError) as e:
                rel = fpath.relative_to(data_dir)
                issues.append(
                    {
                        "severity": "warning",
                        "path": str(rel),
                        "message": f"JSONL行解析失败: {e}",
                    }
                )
                warnings += 1

        # Count data
        counts = {}
        for kind in ("events", "work", "goals"):
            path = data_dir / kind / "templates.json"
            if path.exists():
                try:
                    counts[f"{kind}_templates"] = len(
                        json.load(open(path, encoding="utf-8"))
                    )
                except Exception:
                    counts[f"{kind}_templates"] = 0

        npcs_path = data_dir / "npcs" / "npcs.json"
        if npcs_path.exists():
            try:
                counts["npcs"] = len(json.load(open(npcs_path, encoding="utf-8")))
            except Exception:
                counts["npcs"] = 0

        try:
            rag_store = RAGStore(self.store)
            counts["rag_entries"] = rag_store.count() if hasattr(rag_store, 'count') else len(rag_store.entries())
        except Exception:
            counts["rag_entries"] = 0

        # NPC name consistency check
        npcs_profiles_path = data_dir / "npcs" / "profiles.json"
        if npcs_path.exists() and npcs_profiles_path.exists():
            try:
                npcs_data = json.load(open(npcs_path, "r", encoding="utf-8"))
                profiles_data = json.load(
                    open(npcs_profiles_path, "r", encoding="utf-8")
                )
                npcs_by_id = {
                    n.get("id", ""): n.get("name", "") for n in npcs_data if n.get("id")
                }
                for nid, nname in npcs_by_id.items():
                    p_entry = profiles_data.get(nid)
                    if p_entry:
                        pname = p_entry.get("name", "")
                        if pname and nname != pname:
                            issues.append(
                                {
                                    "severity": "warning",
                                    "path": f"npcs/{nid}",
                                    "message": f"NPC名字不一致: npcs.json={nname} vs profiles.json={pname}",
                                }
                            )
                            warnings += 1
            except Exception:
                pass

        result = {
            "ok": errors == 0,
            "files_checked": files_checked,
            "summary": {
                "errors": errors,
                "warnings": warnings,
                "repairs": 0,
                "backups": 0,
            },
            "counts": counts,
            "issues": issues[:50],
        }
        return result

    def create_backup(self, note: str = "") -> dict:
        data_dir = Path(self.store.root)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = data_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        filename = f"manual_{timestamp}.zip"
        zip_path = backup_dir / filename

        file_count = 0
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fpath in data_dir.rglob("*"):
                if fpath.is_file() and fpath.suffix in (".json", ".jsonl", ".txt"):
                    rel = fpath.relative_to(data_dir)
                    if "backups" not in str(rel):
                        zf.write(fpath, rel)
                        file_count += 1
            if note:
                zf.writestr("backup_note.txt", note)

        size = zip_path.stat().st_size
        return {
            "ok": True,
            "path": str(zip_path),
            "file_count": file_count,
            "size": size,
            "note": note or "无备注",
        }

    def restore_backup(self, filename: str) -> dict:
        """Restore world state from a backup zip."""
        import shutil

        backup_dir = Path(self.store.root) / "backups"
        src = backup_dir / filename
        if not src.exists():
            return {"ok": False, "error": "backup not found: " + filename}
        # Create safety snapshot before restore
        safety_dir = backup_dir / ("pre_restore_" + filename.replace(".zip", ""))
        safety_dir.mkdir(parents=True, exist_ok=True)
        world_dir = Path(self.store.root)
        for f in world_dir.glob("*.json"):
            if f.is_file():
                shutil.copy2(str(f), str(safety_dir / f.name))
        try:
            with zipfile.ZipFile(src, "r") as z:
                z.extractall(str(world_dir))
            return {"ok": True, "restored": filename}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def list_backups(self, limit: int = 30) -> dict:
        backup_dir = Path(self.store.root) / "backups"
        if not backup_dir.is_dir():
            return {"ok": True, "backups": []}
        backups = []
        for f in sorted(
            backup_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
        )[:limit]:
            if f.is_file() and f.suffix == ".zip":
                backups.append(
                    {
                        "filename": f.name,
                        "to": str(f),
                        "size": f.stat().st_size,
                    }
                )
        return {"ok": True, "backups": backups}
