"""
AstrBot Pages API for phrolova_life_sim
提供与原 dashboard_server.py 相同的接口,但用 AstrBot 的 register_web_api 机制。
数据来源：插件本地 data/ 目录。
"""

import inspect
import json
import os
import hashlib
from pathlib import Path
from datetime import datetime

from .life_core.rag_store import RAGStore
from .life_core.storage import JsonStore
from .plugin_settings import as_float, as_int, get_path, normalize_config

DATA_DIR = Path(__file__).parent / "data"
DIARY_DIR = DATA_DIR / "diary"
VARLIBS_DIR = DATA_DIR / "var_libs"
WORLD_DIR = DATA_DIR / "world"
PROMPTS_DIR = Path(__file__).parent / "prompts"

PHROLOVA_DIARY_PROMPT_FILES = {
    "writer": "diary_writer.txt",
    "core": "phrolova_core.txt",
    "phrases": "phrases_reference.txt",
}


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(str(tmp), str(path))


def _empty_event_lib(npc_id: str) -> dict:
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


def _stable_short_id(*parts, length: int = 12) -> str:
    raw = "|".join(str(part) for part in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:length]


def _clean_date(value) -> str:
    date = str(value or "").strip()
    if not date:
        return ""
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return ""
    return date


def _date_list_from_body(body: dict | None) -> list[str]:
    body = body or {}
    raw = body.get("dates", body.get("date", []))
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    dates = []
    seen = set()
    for value in raw:
        date = _clean_date(value)
        if date and date not in seen:
            dates.append(date)
            seen.add(date)
    return dates


def _clip_text(value, limit: int = 180) -> str:
    text = " ".join(str(value or "").split())
    if limit <= 0 or len(text) <= limit:
        return text
    return f"{text[: limit - 3]}..."


def _safe_prompt_text(value, max_chars: int = 50000) -> str:
    text = str(value or "")
    if len(text) > max_chars:
        text = text[:max_chars]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _npc_prompt_path(npc_id: str) -> Path | None:
    npc_id = str(npc_id or "").strip()
    if not npc_id:
        return None
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
    if any(ch not in allowed for ch in npc_id):
        return None
    return PROMPTS_DIR / "npc" / f"{npc_id}_diary.txt"


def _load_list_json(path: Path) -> list:
    data = _load_json(path)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if isinstance(data.get("templates"), list):
            return data["templates"]
        if isinstance(data.get("items"), list):
            return data["items"]
    return []


def _template_payload(body: dict | None) -> dict:
    body = body or {}
    template = body.get("template") if isinstance(body.get("template"), dict) else body
    return dict(template or {})


def _normalize_world_event_template(template: dict) -> dict:
    item = dict(template)
    kind = str(item.get("kind") or "misc").strip()
    desc = str(item.get("description") or item.get("title") or "未命名世界事件").strip()
    item["id"] = str(item.get("id") or f"event_{_stable_short_id(kind, desc)}").strip()
    item["kind"] = kind
    item["description"] = desc
    try:
        item["weight"] = float(item.get("weight", 0.01) or 0.01)
    except (TypeError, ValueError):
        item["weight"] = 0.01
    if "amount" in item:
        try:
            item["amount"] = float(item.get("amount", 0) or 0)
        except (TypeError, ValueError):
            item["amount"] = 0.0
    return item


def _normalize_work_template(template: dict) -> dict:
    item = dict(template)
    kind = str(item.get("kind") or "freelance").strip()
    title = str(item.get("title") or "临时自由工作").strip()
    item["id"] = str(item.get("id") or f"work_{_stable_short_id(kind, title)}").strip()
    item["kind"] = kind
    item["title"] = title
    try:
        item["income"] = float(item.get("income", 0) or 0)
    except (TypeError, ValueError):
        item["income"] = 0.0
    try:
        item["fatigue"] = float(item.get("fatigue", 0.1) or 0.1)
    except (TypeError, ValueError):
        item["fatigue"] = 0.1
    item["description"] = str(item.get("description") or "")
    return item


def _normalize_goal_template(template: dict) -> dict:
    item = dict(template)
    name = str(item.get("name") or "未命名高价值目标").strip()
    kind = str(item.get("kind") or "item").strip()
    item["id"] = str(item.get("id") or f"goal_{_stable_short_id(kind, name)}").strip()
    item["name"] = name
    item["kind"] = kind
    try:
        item["price"] = float(item.get("price", 0) or 0)
    except (TypeError, ValueError):
        item["price"] = 0.0
    try:
        item["desire"] = max(0.0, min(1.0, float(item.get("desire", 0.55) or 0.55)))
    except (TypeError, ValueError):
        item["desire"] = 0.55
    try:
        item["rational_resistance"] = max(
            0.0, min(1.0, float(item.get("rational_resistance", 0.5) or 0.5))
        )
    except (TypeError, ValueError):
        item["rational_resistance"] = 0.5
    try:
        item["weight"] = max(0.01, float(item.get("weight", 0.5) or 0.5))
    except (TypeError, ValueError):
        item["weight"] = 0.5
    item["story_ref"] = str(item.get("story_ref") or "")
    item["source_hook"] = str(item.get("source_hook") or "")
    item["note"] = str(item.get("note") or "")
    tags = item.get("tags", [])
    item["tags"] = tags if isinstance(tags, list) else []
    return item


def _upsert_template(path: Path, body: dict | None, normalizer) -> dict:
    item = normalizer(_template_payload(body))
    if not item.get("id"):
        return {"ok": False, "error": "missing_template_id"}
    rows = _load_list_json(path)
    out = []
    replaced = False
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("id")) == str(item.get("id")):
            out.append(item)
            replaced = True
        else:
            out.append(row)
    if not replaced:
        out.append(item)
    _save_json(path, out)
    return {"ok": True, "template": item, "created": not replaced, "count": len(out)}


def _delete_template(path: Path, body: dict | None) -> dict:
    body = body or {}
    template_id = str(body.get("id", "") or body.get("template_id", "")).strip()
    if not template_id:
        return {"ok": False, "error": "missing_template_id"}
    rows = _load_list_json(path)
    out = [
        row
        for row in rows
        if not (isinstance(row, dict) and str(row.get("id")) == template_id)
    ]
    if len(out) == len(rows):
        return {"ok": False, "error": "template_not_found", "id": template_id}
    _save_json(path, out)
    return {"ok": True, "deleted": template_id, "count": len(out)}


def _coerce_arg(value, default):
    if value is None:
        return value
    if isinstance(default, bool):
        return str(value).strip().lower() in {"1", "true", "yes", "on", "开", "开启"}
    if isinstance(default, int) and not isinstance(default, bool):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    if isinstance(default, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
    return value


async def _invoke_page_handler(
    handler, values: dict | None = None, body: dict | None = None
):
    values = dict(values or {})
    if isinstance(body, dict):
        values.update(body)
    sig = inspect.signature(handler)
    kwargs = {}
    for name, param in sig.parameters.items():
        if name == "body":
            kwargs[name] = body or {}
            continue
        if name in values:
            default = None if param.default is inspect._empty else param.default
            kwargs[name] = _coerce_arg(values[name], default)
    result = handler(**kwargs)
    if inspect.isawaitable(result):
        result = await result
    return result


# ==================== Diary ====================


def api_diary_dates():
    if not DIARY_DIR.exists():
        return {"dates": [], "count": 0}
    dates = sorted(
        [f.replace(".json", "") for f in os.listdir(DIARY_DIR) if f.endswith(".json")],
        reverse=True,
    )
    return {"dates": dates, "count": len(dates)}


def api_diary_read(date: str = ""):
    if not date:
        return {"error": "missing date"}
    fp = DIARY_DIR / f"{date}.json"
    if not fp.exists():
        return {"error": f"diary for {date} not found"}
    entry = _load_json(fp)
    return {
        "date": entry.get("date", date),
        "content": entry.get("content", ""),
        "metadata": entry.get("metadata", {}),
    }


def api_diary_save(body: dict | None = None):
    body = body or {}
    date = str(body.get("date", "")).strip()
    content = str(body.get("content", "")).strip()
    if not date:
        return {"ok": False, "error": "missing date"}
    fp = DIARY_DIR / f"{date}.json"
    existing = _load_json(fp) if fp.exists() else {}
    existing["date"] = date
    existing["content"] = content
    existing.setdefault("metadata", {})
    _save_json(fp, existing)
    return {"ok": True}


def api_diary_search(q: str = ""):
    if not q:
        return {"error": "missing q"}
    results = []
    if DIARY_DIR.exists():
        for fn in os.listdir(DIARY_DIR):
            if not fn.endswith(".json"):
                continue
            entry = _load_json(DIARY_DIR / fn)
            if q.lower() in entry.get("content", "").lower():
                results.append(
                    {
                        "date": entry.get("date", fn.replace(".json", "")),
                        "content": entry.get("content", ""),
                    }
                )
    results.sort(key=lambda x: x["date"], reverse=True)
    return {"results": results, "count": len(results)}


def api_diary_delete(date: str = ""):
    date = _clean_date(date)
    if not date:
        return {"ok": False, "error": "missing date"}
    fp = DIARY_DIR / f"{date}.json"
    if fp.exists():
        os.remove(fp)
        return {"ok": True, "deleted": True, "date": date}
    return {"ok": False, "error": "not found"}


def api_diary_delete_many(body: dict | None = None):
    dates = _date_list_from_body(body)
    if not dates:
        return {
            "ok": False,
            "error": "missing dates",
            "deleted": 0,
            "deleted_dates": [],
        }
    deleted_dates = []
    missing_dates = []
    for date in dates:
        fp = DIARY_DIR / f"{date}.json"
        if fp.exists() and fp.is_file():
            fp.unlink()
            deleted_dates.append(date)
        else:
            missing_dates.append(date)
    return {
        "ok": True,
        "deleted": len(deleted_dates),
        "deleted_dates": deleted_dates,
        "missing_dates": missing_dates,
    }


def api_diary_clear(body: dict | None = None):
    if not DIARY_DIR.exists():
        return {"ok": True, "deleted": 0}
    deleted = 0
    for fp in DIARY_DIR.glob("*.json"):
        if fp.is_file():
            fp.unlink()
            deleted += 1
    return {"ok": True, "deleted": deleted}


# ==================== Varlibs ====================


def api_varlibs_list():
    if not VARLIBS_DIR.exists():
        return {"libs": []}
    items = []
    for fn in sorted(os.listdir(VARLIBS_DIR)):
        if fn.endswith(".json"):
            name = fn.replace(".json", "")
            data = _load_json(VARLIBS_DIR / fn)
            items.append(
                {
                    "name": name,
                    "id": name,
                    "count": len(data.get("items", [])),
                    "size": len(data.get("items", [])),
                }
            )
    return {"libs": items}


def api_varlibs_view(lib: str = ""):
    if not lib:
        return {"error": "missing lib"}
    fp = VARLIBS_DIR / f"{lib}.json"
    if not fp.exists():
        return {"error": f"lib {lib} not found"}
    data = _load_json(fp)
    return {"lib": lib, "items": data.get("items", [])}


def api_varlibs_manage(body: dict):
    action = body.get("action", "")
    lib = body.get("lib", "")
    if not lib:
        return {"error": "missing lib"}
    fp = VARLIBS_DIR / f"{lib}.json"
    if action == "add":
        data = _load_json(fp) if fp.exists() else {"name": lib, "items": []}
        item = body.get("item", {})
        data.setdefault("items", []).append(item)
        _save_json(fp, data)
        return {"ok": True, "count": len(data["items"])}
    if action == "remove":
        if not fp.exists():
            return {"error": "lib not found"}
        data = _load_json(fp)
        idx = body.get("index")
        if isinstance(idx, int) and 0 <= idx < len(data.get("items", [])):
            data["items"].pop(idx)
            _save_json(fp, data)
            return {"ok": True, "count": len(data["items"])}
        return {"error": "invalid index"}
    return {"error": f"unknown action: {action}"}


# ==================== Calendar ====================


def api_calendar_view(year: int = 0, month: int = 0):
    if not year or not month:
        from datetime import datetime

        now = datetime.now()
        year, month = now.year, now.month
    fp = DATA_DIR / "calendar.json"
    data = _load_json(fp)
    dates = data.get("dates", {})
    prefix = f"{year:04d}-{month:02d}-"
    month_dates = {d: v for d, v in dates.items() if d.startswith(prefix)}
    return {
        "year": year,
        "month": month,
        "events_by_date": month_dates,
        "all_dates": dates,
    }


def api_calendar_manage(body: dict):
    action = body.get("action", "")
    fp = DATA_DIR / "calendar.json"
    data = _load_json(fp)
    if action == "add":
        date = body.get("date", "")
        event = body.get("event", {})
        if not event and not isinstance(event, dict):
            event = {
                k: v
                for k, v in body.items()
                if k not in ("action", "date") and v is not None
            }
        if not date or not event:
            return {"ok": False, "error": "missing date or event"}
        data.setdefault("dates", {}).setdefault(date, []).append(event)
        _save_json(fp, data)
        return {"ok": True, "date": date}
    if action == "remove":
        date = body.get("date", "")
        idx = body.get("index")
        evs = data.get("dates", {}).get(date, [])
        if isinstance(idx, int) and 0 <= idx < len(evs):
            evs.pop(idx)
            _save_json(fp, data)
            return {"ok": True}
        return {"ok": False, "error": "invalid index"}
    return {"ok": False, "error": f"unknown action: {action}"}


def api_calendar_clear(body: dict | None = None):
    fp = DATA_DIR / "calendar.json"
    data = _load_json(fp)
    dates = data.get("dates", {}) if isinstance(data, dict) else {}
    event_count = (
        sum(len(events or []) for events in dates.values())
        if isinstance(dates, dict)
        else 0
    )
    cleared = {
        "start": data.get("start", "2026-06-01")
        if isinstance(data, dict)
        else "2026-06-01",
        "end": data.get("end", "2027-06-01")
        if isinstance(data, dict)
        else "2027-06-01",
        "dates": {},
    }
    _save_json(fp, cleared)
    return {
        "ok": True,
        "cleared_dates": len(dates) if isinstance(dates, dict) else 0,
        "cleared_events": event_count,
    }


def api_calendar_delete_many(body: dict | None = None):
    selected_dates = _date_list_from_body(body)
    if not selected_dates:
        return {
            "ok": False,
            "error": "missing dates",
            "deleted_dates": [],
            "deleted_events": 0,
        }
    fp = DATA_DIR / "calendar.json"
    data = _load_json(fp)
    if not isinstance(data, dict):
        data = {"start": "2026-06-01", "end": "2027-06-01", "dates": {}}
    dates = data.setdefault("dates", {})
    if not isinstance(dates, dict):
        dates = {}
        data["dates"] = dates
    deleted_dates = []
    missing_dates = []
    deleted_events = 0
    for date in selected_dates:
        events = dates.pop(date, None)
        if events is None:
            missing_dates.append(date)
            continue
        deleted_dates.append(date)
        if isinstance(events, list):
            deleted_events += len(events)
        else:
            deleted_events += 1
    _save_json(fp, data)
    return {
        "ok": True,
        "deleted_dates": deleted_dates,
        "missing_dates": missing_dates,
        "deleted_events": deleted_events,
    }


# ==================== Schedule ====================


def api_schedule_list():
    """从 ScheduleManager 读取所有日程。"""
    fp_dir = DATA_DIR / "schedule"
    schedules = []
    if fp_dir.exists():
        for fp in sorted(fp_dir.glob("*.json")):
            item = _load_json(fp)
            if isinstance(item, dict):
                schedules.append(item)
    return {"schedules": schedules}


def api_schedule_detail(event_id: str = ""):
    """从 ScheduleManager 读取单个日程详情。"""
    event_id = str(event_id or "").strip()
    if not event_id:
        return {"ok": False, "error": "missing event_id"}
    fp = DATA_DIR / "schedule" / f"{event_id}.json"
    if not fp.exists():
        return {"ok": False, "error": "not found"}
    return {"ok": True, "schedule": _load_json(fp)}


def api_schedule_delete(event_id: str = ""):
    """通过 ScheduleManager 删除日程（自动同步 Calendar）。"""
    event_id = str(event_id or "").strip()
    if not event_id:
        return {"ok": False, "error": "missing event_id"}
    fp = DATA_DIR / "schedule" / f"{event_id}.json"
    if not fp.exists():
        return {"ok": False, "error": "not found"}
    fp.unlink()
    return {"ok": True}


# ==================== Events / Templates ====================


def api_events_templates():
    fp = DATA_DIR / "event_library.json"
    if not fp.exists():
        return {"templates": []}
    data = _load_json(fp)
    return {"templates": data.get("templates", [])}


def api_world_event_templates():
    fp = WORLD_DIR / "events" / "templates.json"
    rows = [
        _normalize_world_event_template(row)
        for row in _load_list_json(fp)
        if isinstance(row, dict)
    ]
    if rows:
        _save_json(fp, rows)
    return {
        "templates": rows,
        "count": len(rows),
        "source": "data/world/events/templates.json",
        "used_by": "DailySimulator -> EventEngine.roll_daily_events",
    }


def api_world_event_template_save(body: dict | None = None):
    return _upsert_template(
        WORLD_DIR / "events" / "templates.json", body, _normalize_world_event_template
    )


def api_world_event_template_delete(body: dict | None = None):
    return _delete_template(WORLD_DIR / "events" / "templates.json", body)


def api_world_work_templates():
    fp = WORLD_DIR / "work" / "templates.json"
    rows = [
        _normalize_work_template(row)
        for row in _load_list_json(fp)
        if isinstance(row, dict)
    ]
    if not rows:
        try:
            from .life_core.work import WORK_TEMPLATES

            rows = [_normalize_work_template(row) for row in WORK_TEMPLATES]
        except Exception:
            rows = []
    if rows:
        _save_json(fp, rows)
    return {
        "templates": rows,
        "count": len(rows),
        "source": "data/world/work/templates.json",
        "used_by": "EventEngine.roll_daily_events -> WorkManager.generate_work_opportunity",
    }


def api_world_work_template_save(body: dict | None = None):
    return _upsert_template(
        WORLD_DIR / "work" / "templates.json", body, _normalize_work_template
    )


def api_world_work_template_delete(body: dict | None = None):
    return _delete_template(WORLD_DIR / "work" / "templates.json", body)


def api_world_goal_templates():
    fp = WORLD_DIR / "goals" / "templates.json"
    rows = [
        _normalize_goal_template(row)
        for row in _load_list_json(fp)
        if isinstance(row, dict)
    ]
    if not rows:
        try:
            from .life_core.goals import DEFAULT_GOAL_TEMPLATES

            rows = [_normalize_goal_template(row) for row in DEFAULT_GOAL_TEMPLATES]
        except Exception:
            rows = []
    if rows:
        _save_json(fp, rows)
    return {
        "templates": rows,
        "count": len(rows),
        "source": "data/world/goals/templates.json",
        "used_by": "WorldTick._deterministic_changes -> GoalManager.maybe_seed_goal_candidate",
    }


def api_world_goal_template_save(body: dict | None = None):
    return _upsert_template(
        WORLD_DIR / "goals" / "templates.json", body, _normalize_goal_template
    )


def api_world_goal_template_delete(body: dict | None = None):
    return _delete_template(WORLD_DIR / "goals" / "templates.json", body)


# ==================== Nickname ====================


def api_nickname_status():
    manager = _get_registered_nickname_manager()
    if manager is not None and hasattr(manager, "status"):
        return manager.status()
    fp = DATA_DIR / "nickname_log.json"
    if not fp.exists():
        return {"entries": []}
    data = _load_json(fp)
    return {"entries": data.get("entries", [])}


_plugin_ref = None


def _get_registered_nickname_manager():
    global _plugin_ref
    if _plugin_ref is not None and hasattr(_plugin_ref, "nickname_manager"):
        manager = _plugin_ref.nickname_manager
        if manager is not None and hasattr(manager, "status"):
            return manager
    return None


# ==================== World Core v3 ====================


def api_world_state():
    return _load_json(WORLD_DIR / "state.json")


def api_world_current():
    return _load_json(WORLD_DIR / "current_snapshot.json")


def api_world_snapshot(date: str = ""):
    if not date:
        from datetime import datetime

        date = datetime.now().strftime("%Y-%m-%d")
    fp = WORLD_DIR / "daily_snapshots" / f"{date}.json"
    if not fp.exists():
        return {"error": f"snapshot for {date} not found"}
    return _load_json(fp)


def api_world_snapshot_dates():
    snapshot_dir = WORLD_DIR / "daily_snapshots"
    if not snapshot_dir.exists():
        return {"dates": [], "count": 0}
    dates = sorted(
        [path.stem for path in snapshot_dir.glob("*.json")],
        reverse=True,
    )
    return {"dates": dates, "count": len(dates)}


def api_world_ledger(date: str = ""):
    rows = _load_json(WORLD_DIR / "economy" / "ledger.json") or []
    if date:
        rows = [row for row in rows if row.get("date") == date]
    rows.sort(key=lambda x: (x.get("date", ""), x.get("id", "")), reverse=True)
    return {"entries": rows, "count": len(rows)}


def api_world_goals():
    return {
        "goals": _load_json(WORLD_DIR / "goals" / "goals.json") or [],
        "lifecycle": _load_json(WORLD_DIR / "goals" / "lifecycle_log.json") or [],
    }


def api_world_goal_lifecycle(limit: int = 30):
    rows = _load_json(WORLD_DIR / "goals" / "lifecycle_log.json") or []
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 30
    limit = max(1, min(limit, 200))
    return {
        "goals": _load_json(WORLD_DIR / "goals" / "goals.json") or [],
        "transitions": rows[-limit:],
        "count": len(rows),
    }


def api_world_assets():
    return {"assets": _load_json(WORLD_DIR / "assets" / "assets.json") or []}


def api_world_npcs():
    profiles = _load_json(WORLD_DIR / "npcs" / "profiles.json") or {}
    return {
        "npcs": _load_json(WORLD_DIR / "npcs" / "npcs.json") or [],
        "profiles": profiles,
        "relationships": _load_json(WORLD_DIR / "npcs" / "relationships.json") or {},
        "recent_storylines": (
            _load_json(WORLD_DIR / "npcs" / "daily_story_log.json") or []
        )[-30:],
    }


def api_world_npc_update(body: dict):
    body = body or {}
    npc_id = str(body.get("id", "") or body.get("npc_id", "")).strip()
    name = str(body.get("name", "")).strip()
    if not npc_id or not name:
        return {"ok": False, "error": "missing_npc_id_or_name"}

    data_path = WORLD_DIR / "npcs" / "npcs.json"
    rows = _load_json(data_path) or []
    old_name = ""
    changed = False
    for row in rows:
        if isinstance(row, dict) and row.get("id") == npc_id:
            old_name = row.get("name", "")
            row["name"] = name
            changed = True
            break
    if not changed:
        return {"ok": False, "error": "npc_not_found", "id": npc_id}
    _save_json(data_path, rows)

    log_path = WORLD_DIR / "npcs" / "daily_story_log.json"
    daily_log = _load_json(log_path) or []
    for row in daily_log:
        if isinstance(row, dict) and row.get("npc_id") == npc_id:
            row["name"] = name
    _save_json(log_path, daily_log)

    story_path = WORLD_DIR / "npcs" / "storylines.json"
    storylines = _load_json(story_path) or {}
    for row in storylines.get(npc_id, []):
        if isinstance(row, dict) and "name" in row:
            row["name"] = name
    _save_json(story_path, storylines)

    current_path = WORLD_DIR / "current_snapshot.json"
    current = _load_json(current_path)
    for item in current.get("npc_impacts", []) if isinstance(current, dict) else []:
        if isinstance(item, dict) and item.get("id") == npc_id:
            item["name"] = name
    if current:
        _save_json(current_path, current)

    return {"ok": True, "id": npc_id, "old_name": old_name, "name": name}


def api_world_npc_storylines(npc_id: str = "", limit: int = 50):
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(limit, 200))
    data = _load_json(WORLD_DIR / "npcs" / "storylines.json") or {}
    if npc_id:
        return {"npc_id": npc_id, "storylines": data.get(npc_id, [])[-limit:]}
    recent = _load_json(WORLD_DIR / "npcs" / "daily_story_log.json") or []
    return {"storylines": recent[-limit:], "count": len(recent)}


def api_world_npc_profile(npc_id: str = "", limit: int = 40):
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 40
    limit = max(1, min(limit, 200))
    profiles = _load_json(WORLD_DIR / "npcs" / "profiles.json") or {}
    npcs = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
    storylines = _load_json(WORLD_DIR / "npcs" / "storylines.json") or {}

    if not profiles and isinstance(npcs, list):
        profiles = {
            row.get("id"): {
                **row,
                "profile_note": "",
                "management_note": "档案尚未由世界更新刷新，下一次维护或推进后会自动补齐。",
                "story_count": len(storylines.get(row.get("id"), []) or [])
                if isinstance(storylines, dict)
                else 0,
            }
            for row in npcs
            if isinstance(row, dict) and row.get("id")
        }

    if npc_id:
        profile = profiles.get(npc_id, {})
        return {
            "npc_id": npc_id,
            "profile": profile,
            "storylines": (
                storylines.get(npc_id, []) if isinstance(storylines, dict) else []
            )[-limit:],
        }

    rows = list(profiles.values()) if isinstance(profiles, dict) else []
    rows.sort(
        key=lambda row: (
            float(row.get("pressure", 0) or 0)
            + float(row.get("relationship", 0) or 0)
            + float(row.get("trust", 0) or 0)
        ),
        reverse=True,
    )
    return {"profiles": rows, "count": len(rows)}


def api_world_fatigue(limit: int = 30):
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 30
    limit = max(1, min(limit, 200))
    return {
        "state": _load_json(WORLD_DIR / "work" / "fatigue_state.json") or {},
        "history": (_load_json(WORLD_DIR / "work" / "fatigue_history.json") or [])[
            -limit:
        ],
        "rest_log": (_load_json(WORLD_DIR / "work" / "rest_log.json") or [])[-limit:],
    }


def api_world_opportunities(status: str = "active"):
    status = (
        status if status in ("active", "expired", "accepted", "declined") else "active"
    )
    return {
        "status": status,
        "opportunities": _load_json(WORLD_DIR / "opportunities" / f"{status}.json")
        or [],
    }


def api_world_choices():
    rows = _load_json(WORLD_DIR / "events" / "pending_choices.json") or []
    pending = [row for row in rows if row.get("status", "pending") == "pending"]
    return {
        "choices": pending,
        "count": len(pending),
    }


def api_world_summary():
    ledger = _load_json(WORLD_DIR / "economy" / "ledger.json") or []
    active = _load_json(WORLD_DIR / "opportunities" / "active.json") or []
    accepted = _load_json(WORLD_DIR / "opportunities" / "accepted.json") or []
    declined = _load_json(WORLD_DIR / "opportunities" / "declined.json") or []
    pending = [
        row
        for row in (_load_json(WORLD_DIR / "events" / "pending_choices.json") or [])
        if row.get("status", "pending") == "pending"
    ]
    lifecycle = _load_json(WORLD_DIR / "goals" / "lifecycle_log.json") or []
    return {
        "state": _load_json(WORLD_DIR / "state.json"),
        "recent_ledger": ledger[-8:],
        "opportunity_counts": {
            "active": len(active),
            "accepted": len(accepted),
            "declined": len(declined),
        },
        "pending_choices": pending,
        "fatigue": _load_json(WORLD_DIR / "work" / "fatigue_state.json") or {},
        "goal_lifecycle": lifecycle[-8:],
        "npc_storylines": (
            _load_json(WORLD_DIR / "npcs" / "daily_story_log.json") or []
        )[-8:],
        "rag_summary": _load_json(WORLD_DIR / "rag" / "summaries.json") or {},
        "rag_compactions": (_load_json(WORLD_DIR / "rag" / "compactions.json") or [])[
            -5:
        ],
    }


def _detail_row(
    kind: str, title: str, text: str = "", meta: str = "", refs: dict | None = None
) -> dict:
    return {
        "kind": kind,
        "title": _clip_text(title, 96),
        "text": _clip_text(text, 260),
        "meta": _clip_text(meta, 160),
        "refs": refs or {},
    }


def _money_summary(row: dict) -> str:
    parts = []
    for key, label in (
        ("income", "收入"),
        ("cost", "成本"),
        ("amount", "金额"),
        ("purchase_amount", "购买"),
    ):
        value = row.get(key)
        if value not in (None, ""):
            try:
                amount = round(float(value))
            except (TypeError, ValueError):
                amount = value
            parts.append(f"{label} {amount}")
    return " / ".join(parts)


def _world_update_details(changes: dict, applied: dict) -> list[dict]:
    details: list[dict] = []

    for row in applied.get("npc_updates", []) or []:
        if not isinstance(row, dict):
            continue
        text = " ".join(
            [
                f"状态：{row.get('current_state', '')}".strip(),
                f"故事：{row.get('recent_story', '')}".strip(),
            ]
        ).strip()
        meta = f"关系 {row.get('relationship', '')} / 信任 {row.get('trust', '')} / 压力 {row.get('pressure', '')}"
        details.append(
            _detail_row(
                "npc_updates",
                row.get("name") or row.get("id") or "NPC 变化",
                text,
                meta,
                {"npc_id": row.get("id", "")},
            )
        )

    for row in applied.get("npc_storylines", []) or []:
        if not isinstance(row, dict):
            continue
        text = " ".join(
            [
                f"状态：{row.get('state', '')}".strip(),
                f"故事：{row.get('story', '')}".strip(),
            ]
        ).strip()
        impact_count = (
            len(row.get("impacts", []) or [])
            if isinstance(row.get("impacts", []), list)
            else 0
        )
        meta = f"{row.get('role', '')} / 影响 {impact_count} 项 / 重要度 {row.get('importance', '')}"
        details.append(
            _detail_row(
                "npc_storylines",
                row.get("name") or row.get("npc_id") or "NPC 故事线",
                text,
                meta,
                {"npc_id": row.get("npc_id", "")},
            )
        )

    for row in applied.get("market_changes", []) or []:
        if not isinstance(row, dict):
            continue
        meta = f"{row.get('old', '')} -> {row.get('new', '')} / delta {row.get('delta', '')}"
        details.append(
            _detail_row(
                "market_changes",
                row.get("category", "物价变化"),
                row.get("reason", ""),
                meta,
            )
        )

    for row in applied.get("location_changes", []) or []:
        if not isinstance(row, dict):
            continue
        title = row.get("location_name") or row.get("location_id") or "地点变化"
        text = " ".join(
            [str(row.get("change", "")).strip(), str(row.get("impact", "")).strip()]
        ).strip()
        meta = f"价格影响 {row.get('price_delta', 0)} / 标签 {' / '.join(row.get('tags', []) or [])}"
        details.append(
            _detail_row(
                "location_changes",
                title,
                text,
                meta,
                {"location_id": row.get("location_id", "")},
            )
        )

    for row in applied.get("network_changes", []) or []:
        if not isinstance(row, dict):
            continue
        title = row.get("channel") or row.get("id") or "人脉变化"
        meta = (
            f"变化 {row.get('delta', '')} / 当前 {row.get('value', row.get('new', ''))}"
        )
        details.append(
            _detail_row("network_changes", title, row.get("reason", ""), meta)
        )

    for row in applied.get("goal_updates", []) or []:
        if not isinstance(row, dict):
            continue
        title = row.get("name") or row.get("goal_id") or row.get("id") or "目标变化"
        meta = f"状态 {row.get('status', '')} / 欲望 {row.get('desire', '')} / 阻力 {row.get('rational_resistance', '')}"
        details.append(
            _detail_row(
                "goal_updates",
                title,
                row.get("progress_note") or row.get("note", ""),
                meta,
                {"goal_id": row.get("id", row.get("goal_id", ""))},
            )
        )

    for row in applied.get("goal_lifecycle", []) or []:
        if not isinstance(row, dict):
            continue
        title = f"{row.get('name') or row.get('goal_id') or '目标'}：{row.get('from', '')} -> {row.get('to', '')}"
        meta_parts = [
            part
            for part in [
                _money_summary(row),
                f"重要度 {row.get('importance', '')}".strip(),
            ]
            if part
        ]
        details.append(
            _detail_row(
                "goal_lifecycle",
                title,
                row.get("note", ""),
                " / ".join(meta_parts),
                {"goal_id": row.get("goal_id", "")},
            )
        )

    budget_lock = applied.get("goal_budget_lock")
    if isinstance(budget_lock, dict) and budget_lock:
        locked = budget_lock.get("locked_amount", budget_lock.get("amount", ""))
        reason = budget_lock.get("reason", budget_lock.get("note", ""))
        if locked or reason:
            details.append(
                _detail_row(
                    "goal_budget_lock", "目标预算约束", reason, f"锁定 {locked}"
                )
            )

    for row in applied.get("asset_updates", []) or []:
        if not isinstance(row, dict):
            continue
        title = row.get("name") or row.get("id") or "物品变化"
        text = (
            row.get("story")
            or row.get("note")
            or row.get("reason")
            or row.get("maintenance_note")
            or ""
        )
        meta = f"{row.get('kind', '')} / 状态 {row.get('condition', row.get('status', ''))} / 价值 {row.get('cost', row.get('value', ''))}"
        details.append(
            _detail_row(
                "asset_updates", title, text, meta, {"asset_id": row.get("id", "")}
            )
        )

    for row in applied.get("opportunities", []) or []:
        if not isinstance(row, dict):
            continue
        title = row.get("title") or row.get("id") or "新机会"
        meta = " / ".join(
            [
                part
                for part in [
                    row.get("kind", ""),
                    _money_summary(row),
                    f"疲劳 {row.get('fatigue', '')}".strip(),
                    f"压力 {row.get('pressure', '')}".strip(),
                ]
                if part
            ]
        )
        details.append(
            _detail_row(
                "opportunities",
                title,
                row.get("description", ""),
                meta,
                {"opportunity_id": row.get("id", "")},
            )
        )

    for row in applied.get("opportunity_decisions", []) or []:
        if not isinstance(row, dict):
            continue
        opportunity = (
            row.get("opportunity", {})
            if isinstance(row.get("opportunity"), dict)
            else {}
        )
        action = row.get("action", "")
        action_label = {"accepted": "接受", "declined": "放弃", "deferred": "搁置"}.get(
            action, action or "决策"
        )
        title = f"{action_label}：{opportunity.get('title') or row.get('title') or row.get('id') or '限时机会'}"
        meta = " / ".join(
            [
                opportunity.get("kind", ""),
                _money_summary(opportunity),
                f"疲劳 {opportunity.get('fatigue', '')}".strip(),
                f"压力 {opportunity.get('pressure', '')}".strip(),
            ]
        )
        details.append(
            _detail_row(
                "opportunity_decisions",
                title,
                row.get("reason") or row.get("description", ""),
                meta,
                {"opportunity_id": opportunity.get("id", "")},
            )
        )

    for row in applied.get("ledger_entries", []) or []:
        if not isinstance(row, dict):
            continue
        title = row.get("description") or row.get("category") or "流水变化"
        meta = f"{row.get('entry_type', '')} / {row.get('category', '')} / {row.get('amount', '')}"
        details.append(
            _detail_row(
                "ledger_entries",
                title,
                row.get("mood_hint", ""),
                meta,
                {"ledger_id": row.get("id", "")},
            )
        )

    for row in applied.get("consequences", []) or []:
        if not isinstance(row, dict):
            continue
        meta = f"强度 {row.get('intensity', '')} / 到期 {row.get('expires_at', '')}"
        details.append(
            _detail_row(
                "consequences",
                row.get("kind", "余韵"),
                row.get("text", ""),
                meta,
                {"consequence_id": row.get("id", "")},
            )
        )

    for row in applied.get("rest_recovery", []) or []:
        if not isinstance(row, dict):
            continue
        before = row.get("before", {}) if isinstance(row.get("before"), dict) else {}
        after = row.get("after", {}) if isinstance(row.get("after"), dict) else {}
        text = (
            f"疲劳 {before.get('work_fatigue', '')} -> {after.get('work_fatigue', '')}；"
            f"精力 {before.get('energy', '')} -> {after.get('energy', '')}；"
            f"休息债 {before.get('rest_debt', '')} -> {after.get('rest_debt', '')}"
        )
        meta = f"{row.get('reason', '')} / 质量 {row.get('rest_quality', '')} / 强制休息 {row.get('forced_rest', False)}"
        details.append(
            _detail_row(
                "rest_recovery", "休息恢复", text, meta, {"rest_id": row.get("id", "")}
            )
        )

    for key, label in (
        ("rumors", "传闻"),
        ("item_lore_updates", "物品故事"),
        ("direct_impacts_on_phrolova", "直接影响候选"),
        ("new_opportunities", "机会候选"),
    ):
        for row in changes.get(key, []) or []:
            if not isinstance(row, dict):
                continue
            title = row.get("title") or row.get("name") or label
            text = row.get("text") or row.get("description") or row.get("reason") or ""
            details.append(
                _detail_row(
                    key,
                    title,
                    text,
                    f"候选变更 / 重要度 {row.get('importance', row.get('impact_score', ''))}",
                )
            )

    rag_ids = [str(x) for x in (applied.get("rag_entries", []) or []) if x]
    if rag_ids:
        details.append(
            _detail_row(
                "rag_entries",
                "叙事记忆写入",
                f"写入 {len(rag_ids)} 条 RAG 记忆：{', '.join(rag_ids[:8])}",
                "超过 8 条时只显示前 8 个 ID",
            )
        )

    return details


def api_world_update_log(limit: int = 30):
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 30
    limit = max(1, min(limit, 200))
    history = _load_json(WORLD_DIR / "world_history.json") or []
    if not isinstance(history, list):
        return {"updates": [], "count": 0}
    rows = []
    for row in history[-limit:]:
        if not isinstance(row, dict):
            continue
        changes = row.get("changes", {}) if isinstance(row.get("changes"), dict) else {}
        applied = row.get("applied", {}) if isinstance(row.get("applied"), dict) else {}
        counts = {}
        for key in [
            "npc_updates",
            "npc_storylines",
            "market_changes",
            "location_changes",
            "network_changes",
            "goal_updates",
            "goal_lifecycle",
            "asset_updates",
            "opportunities",
            "opportunity_decisions",
            "consequences",
            "rest_recovery",
            "rag_entries",
            "ledger_entries",
        ]:
            value = applied.get(key, [])
            counts[key] = len(value) if isinstance(value, list) else (1 if value else 0)
        budget_lock = applied.get("goal_budget_lock")
        counts["goal_budget_lock"] = (
            1 if isinstance(budget_lock, dict) and any(budget_lock.values()) else 0
        )
        details = _world_update_details(changes, applied)
        rows.append(
            {
                "id": row.get("id", ""),
                "date": row.get("date", ""),
                "change_keys": [key for key, value in changes.items() if value],
                "counts": counts,
                "details": details,
                "summary_lines": [
                    f"{detail.get('title', '')}：{detail.get('text', '')}".strip("：")
                    for detail in details[:6]
                ],
                "changes": changes,
                "applied": applied,
            }
        )
    rows.reverse()
    return {"updates": rows, "count": len(rows)}


def api_world_rag(q: str = "", limit: int = 20, scope: str = "world"):
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 20
    limit = max(1, min(limit, 100))
    scope = str(scope or "world").strip() or "world"
    rag_store = RAGStore(JsonStore(WORLD_DIR))
    entries = [
        entry.to_dict() for entry in rag_store.search(q, limit=limit, scope=scope)
    ]

    # 2. If query matches an NPC name, also include NPC profile info
    npcs = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
    profiles = _load_json(WORLD_DIR / "npcs" / "profiles.json") or {}
    storylines = _load_json(WORLD_DIR / "npcs" / "storylines.json") or {}
    for npc in npcs if scope == "world" else []:
        name = npc.get("name", "")
        if q and q not in name:
            continue
        npc_id = npc.get("id", "")
        profile = profiles.get(npc_id, {})
        sl = storylines.get(npc_id, [])
        entry = {
            "id": f"npc_profile_{npc_id}",
            "date": "",
            "kind": "npc_profile",
            "title": f"{name} ({npc.get('role', '')})",
            "text": profile.get(
                "text", npc.get("current_state", profile.get("description", ""))
            ),
            "tags": [
                "npc",
                npc.get("sub_type", ""),
                npc.get("movement_type", ""),
                npc_id,
            ],
            "refs": {"npc_id": npc_id},
            "importance": 0.5,
            "extra": {
                "role": npc.get("role"),
                "home_grid": npc.get("home_grid"),
                "relationship": npc.get("relationship"),
                "trust": npc.get("trust"),
                "pressure": npc.get("pressure"),
                "recent_story": npc.get("recent_story", ""),
                "storyline_count": len(sl),
                "recent_storylines": sl[-3:] if isinstance(sl, list) else [],
            },
        }
        entries.append(entry)

    entries = entries[:limit]
    return {"entries": entries, "count": len(entries), "scope": scope}


# ==================== Missing frontend endpoints ====================


def _guess_temperature(weather: str, date_str: str = "") -> str:
    m = int(date_str.split("-")[1]) if date_str and "-" in date_str else 6
    base = {
        1: 3,
        2: 6,
        3: 12,
        4: 18,
        5: 24,
        6: 28,
        7: 32,
        8: 30,
        9: 25,
        10: 19,
        11: 11,
        12: 5,
    }.get(m, 20)
    mod = {
        "晴": 2,
        "多云": 0,
        "阴": -2,
        "小雨": -3,
        "中雨": -5,
        "大雨": -7,
        "暴雨": -9,
        "雷暴": -8,
        "冰雹": -6,
        "雪": -10,
        "大雪": -12,
        "雾": -1,
        "大风": -4,
        "闷热": 4,
    }.get(weather, 0)
    t = base + mod
    return f"{t}°C"


def _guess_wind(weather: str) -> str:
    return {
        "大风": "6级",
        "暴雨": "5级",
        "雷暴": "7级",
        "大雨": "3级",
        "中雨": "2级",
    }.get(weather, "微风")


def api_world_weather_today(date: str = ""):
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    from .life_core.weather import WeatherManager

    wm = WeatherManager()
    weather = wm.roll_weather(date)
    from .life_core.seasons import SeasonManager

    sm = SeasonManager()
    season = sm.season_for_date(date)
    return {
        "date": date,
        "weather": weather,
        "temperature": _guess_temperature(weather, date),
        "wind": _guess_wind(weather),
        "hint": wm.activity_hint(date),
        "mood_hint": wm.mood_hint(weather),
        "extreme": wm.is_extreme(weather),
        "season": season,
    }


def api_world_weather_forecast(days: int = 7):
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 7
    days = max(1, min(days, 14))
    from datetime import timedelta
    from .life_core.weather import WeatherManager

    wm = WeatherManager()
    today = datetime.now()
    result = []
    for i in range(days):
        d = (today + timedelta(days=i)).strftime("%Y-%m-%d")
        w = wm.roll_weather(d)
        result.append(
            {
                "date": d,
                "weather": w,
                "temperature": _guess_temperature(w, d),
                "extreme": wm.is_extreme(w),
                "hint": wm.activity_hint(d),
            }
        )
    return {"forecast": result, "count": len(result)}


def api_npc_map():
    grid = _load_json(WORLD_DIR / "grid_map" / "grid_map.json") or {}
    npcs = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
    cells = grid.get("cells", {})

    # Build per-cell NPC map using current_grid (fallback: home_grid)
    npc_map = {}
    for npc in npcs:
        cg = npc.get("current_grid", npc.get("home_grid", "")).strip()
        if not cg:
            continue
        entry = npc_map.setdefault(cg, {"important": [], "normal": []})
        target = (
            entry["important"]
            if npc.get("sub_type") == "important"
            else entry["normal"]
        )
        target.append(
            {
                "id": npc.get("id"),
                "name": npc.get("name"),
                "role": npc.get("role", ""),
                "movement_type": npc.get("movement_type", "fixed"),
                "current_state": npc.get("current_state", ""),
                "trust": npc.get("trust"),
                "pressure": npc.get("pressure"),
            }
        )
    # Legacy fields
    for npc in npcs:
        cg = npc.get("current_grid", npc.get("home_grid", "")).strip()
        if cg and cg in cells:
            cell = cells[cg]
            if isinstance(cell, dict):
                if "npc_ids" not in cell:
                    cell["npc_ids"] = []
                cell["npc_ids"].append(npc.get("id"))
                if npc.get("movement_type") == "roaming":
                    cell["owner_npc_id"] = npc.get("id")
    return {
        "cells": cells,
        "npc_map": npc_map,
        "npcs": npcs,
        "profiles": _load_json(WORLD_DIR / "npcs" / "profiles.json") or {},
    }


def api_npc_grid(coord: str = ""):
    grid = _load_json(WORLD_DIR / "grid_map" / "grid_map.json") or {}
    cells = grid.get("cells", {})
    if coord and coord in cells:
        cell = dict(cells[coord])
        cell["coord"] = coord
        npcs = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
        cell["npc_ids"] = [n.get("id") for n in npcs if n.get("home_grid") == coord]
        locations = _load_json(WORLD_DIR / "locations" / "locations.json") or {}
        loc_cells = (
            locations.get("cells", locations) if isinstance(locations, dict) else {}
        )
        if coord in loc_cells:
            loc = loc_cells[coord]
            if isinstance(loc, dict):
                for k in (
                    "size_estimate",
                    "temperature",
                    "economy",
                    "population_density",
                    "buildings",
                    "walk_time",
                ):
                    if k in loc and k not in cell:
                        cell[k] = loc[k]
        return cell
    return cells.get(coord, {"name": coord, "coord": coord}) if coord else grid


def api_npc_important_list():
    rows = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
    important = [r for r in rows if r.get("sub_type") == "important"]
    profiles = _load_json(WORLD_DIR / "npcs" / "profiles.json") or {}
    return {"npcs": important, "profiles": profiles, "count": len(important)}


def api_npc_important_add(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("id", "")).strip()
    name = str(body.get("name", "")).strip()
    if not npc_id or not name:
        return {"ok": False, "error": "missing id or name"}
    data_path = WORLD_DIR / "npcs" / "npcs.json"
    rows = _load_json(data_path) or []
    if any(r.get("id") == npc_id for r in rows):
        return {"ok": False, "error": "npc_id_exists"}
    entry = {
        "id": npc_id,
        "name": name,
        "role": str(body.get("role", "")).strip(),
        "sub_type": "important",
        "movement_type": str(body.get("movement_type", "fixed")).strip(),
        "home_grid": str(body.get("home_grid", "")).strip(),
        "relationship": 0.5,
        "trust": 0.5,
        "pressure": 0.0,
        "current_state": "",
        "recent_story": "",
        "next_possible_events": [],
    }
    rows.append(entry)
    _save_json(data_path, rows)
    return {"ok": True, "npc": entry}


def api_diary_prompt_list():
    rows = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
    important = [r for r in rows if r.get("sub_type") == "important"]
    npc_items = []
    for npc in important:
        npc_id = str(npc.get("id", "")).strip()
        fp = _npc_prompt_path(npc_id)
        npc_items.append(
            {
                "id": npc_id,
                "name": npc.get("name") or npc_id,
                "has_prompt": bool(fp and fp.exists()),
                "path": f"prompts/npc/{npc_id}_diary.txt" if npc_id else "",
            }
        )
    phrolova_items = [
        {
            "key": key,
            "label": {
                "writer": "写作任务 diary_writer.txt",
                "core": "核心人设 phrolova_core.txt",
                "phrases": "好句参考 phrases_reference.txt",
            }.get(key, filename),
            "path": f"prompts/{filename}",
            "active_in_diary": True,
        }
        for key, filename in PHROLOVA_DIARY_PROMPT_FILES.items()
    ]
    return {"ok": True, "phrolova": phrolova_items, "npcs": npc_items}


def api_diary_prompt_get(kind: str = "phrolova", key: str = "writer", npc_id: str = ""):
    kind = str(kind or "phrolova").strip()
    if kind == "npc":
        fp = _npc_prompt_path(npc_id)
        if fp is None:
            return {"ok": False, "error": "invalid npc_id"}
        content = fp.read_text(encoding="utf-8") if fp.exists() else ""
        return {
            "ok": True,
            "kind": "npc",
            "npc_id": npc_id,
            "path": f"prompts/npc/{npc_id}_diary.txt",
            "exists": fp.exists(),
            "content": content,
        }
    key = str(key or "writer").strip()
    filename = PHROLOVA_DIARY_PROMPT_FILES.get(key)
    if not filename:
        return {"ok": False, "error": "invalid prompt key"}
    fp = PROMPTS_DIR / filename
    content = fp.read_text(encoding="utf-8") if fp.exists() else ""
    return {
        "ok": True,
        "kind": "phrolova",
        "key": key,
        "path": f"prompts/{filename}",
        "exists": fp.exists(),
        "content": content,
    }


def api_diary_prompt_save(body: dict | None = None):
    body = body or {}
    kind = str(body.get("kind") or "phrolova").strip()
    content = _safe_prompt_text(body.get("content", ""))
    if kind == "npc":
        npc_id = str(body.get("npc_id", "")).strip()
        fp = _npc_prompt_path(npc_id)
        if fp is None:
            return {"ok": False, "error": "invalid npc_id"}
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
        return {
            "ok": True,
            "kind": "npc",
            "npc_id": npc_id,
            "path": f"prompts/npc/{npc_id}_diary.txt",
            "length": len(content),
        }
    key = str(body.get("key") or "writer").strip()
    filename = PHROLOVA_DIARY_PROMPT_FILES.get(key)
    if not filename:
        return {"ok": False, "error": "invalid prompt key"}
    fp = PROMPTS_DIR / filename
    fp.write_text(content, encoding="utf-8")
    return {
        "ok": True,
        "kind": "phrolova",
        "key": key,
        "path": f"prompts/{filename}",
        "length": len(content),
    }


def api_npc_outline_set(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("npc_id", "")).strip()
    slot = str(body.get("slot", "today")).strip()
    text = str(body.get("text", "")).strip()
    grid = str(body.get("grid", "")).strip()
    if not npc_id or not text:
        return {"ok": False, "error": "missing npc_id or text"}
    outlines = _load_json(WORLD_DIR / "npcs" / "outlines.json") or {}
    outlines.setdefault(npc_id, {})[slot] = text
    _save_json(WORLD_DIR / "npcs" / "outlines.json", outlines)
    # If grid specified, teleport NPC to that grid
    if grid:
        npc_path = WORLD_DIR / "npcs" / "npcs.json"
        npcs = _load_json(npc_path) or []
        for n in npcs:
            if n.get("id") == npc_id:
                n["current_grid"] = grid
                _save_json(npc_path, npcs)
                return {"ok": True, "teleported": grid}
    return {"ok": True}


def api_npc_outline_get(npc_id: str = ""):
    outlines = _load_json(WORLD_DIR / "npcs" / "outlines.json") or {}
    return {"npc_id": npc_id, "outlines": outlines.get(npc_id.strip(), {})}


def api_npc_outline_clear(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("npc_id", "")).strip()
    slot = str(body.get("slot", "all")).strip()
    outlines = _load_json(WORLD_DIR / "npcs" / "outlines.json") or {}
    if npc_id not in outlines:
        return {"ok": False, "error": "npc_not_found"}
    if slot == "all":
        del outlines[npc_id]
    else:
        outlines[npc_id].pop(slot, None)
    _save_json(WORLD_DIR / "npcs" / "outlines.json", outlines)
    return {"ok": True}


def api_npc_outline_set_joint(body: dict | None = None):
    body = body or {}
    targets_raw = str(body.get("targets", "")).strip()
    text = str(body.get("text", "")).strip()
    if not targets_raw or not text:
        return {"ok": False, "error": "missing targets or text"}
    targets = [t.strip() for t in targets_raw.split(",") if t.strip()]
    outlines = _load_json(WORLD_DIR / "npcs" / "outlines.json") or {}
    rows = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
    for name in targets:
        match = next((r for r in rows if r.get("name") == name), None)
        if not match:
            continue
        outlines.setdefault(match["id"], {})["today"] = text
    _save_json(WORLD_DIR / "npcs" / "outlines.json", outlines)
    return {"ok": True, "targets": targets}


def api_npc_add_building(body: dict | None = None):
    body = body or {}
    coord = str(body.get("coord", "")).strip()
    name = str(body.get("name", "")).strip()
    if not coord or not name:
        return {"ok": False, "error": "missing coord or name"}
    grid = _load_json(WORLD_DIR / "grid_map" / "grid_map.json") or {}
    cells = grid.setdefault("cells", {})
    existing = cells.get(coord, {})
    cells[coord] = {
        **(existing if isinstance(existing, dict) else {}),
        "name": name,
        "kind": str(body.get("kind", "building")).strip() or "building",
        "description": str(body.get("description", "")).strip(),
        "purpose": str(body.get("purpose", "")).strip(),
    }
    if "row" not in cells[coord] and "," in coord:
        parts = coord.split(",")
        if len(parts) == 2:
            cells[coord]["row"] = int(parts[0])
            cells[coord]["col"] = int(parts[1])
    _save_json(WORLD_DIR / "grid_map" / "grid_map.json", grid)
    return {"ok": True, "cell": cells[coord]}


def api_npc_diary_read(npc_id: str = "", date: str = ""):
    if not npc_id or not date:
        return {"ok": False, "error": "missing npc_id or date"}
    fp = WORLD_DIR / "npc_diary" / npc_id / f"{date}.json"
    if not fp.exists():
        return {"ok": False, "error": "diary not found"}
    entry = _load_json(fp)
    return {
        "ok": True,
        "date": date,
        "npc_id": npc_id,
        "content": entry.get("content", ""),
        "entry": entry,
    }


def api_npc_diary_dates(npc_id: str = ""):
    if not npc_id:
        return {"ok": False, "dates": [], "count": 0}
    npc_dir = WORLD_DIR / "npc_diary" / npc_id
    if not npc_dir.exists():
        return {"ok": True, "dates": [], "count": 0, "npc_id": npc_id}
    dates = sorted(
        [f.replace(".json", "") for f in os.listdir(npc_dir) if f.endswith(".json")],
        reverse=True,
    )
    return {"ok": True, "dates": dates, "count": len(dates), "npc_id": npc_id}


def api_npc_diary_save(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("npc_id", "")).strip()
    date = str(body.get("date", "")).strip()
    content = str(body.get("content", "")).strip()
    if not npc_id or not date:
        return {"ok": False, "error": "missing npc_id or date"}
    npc_dir = WORLD_DIR / "npc_diary" / npc_id
    npc_dir.mkdir(parents=True, exist_ok=True)
    fp = npc_dir / f"{date}.json"
    existing = _load_json(fp) if fp.exists() else {}
    existing["date"] = date
    existing["content"] = content
    existing["npc_id"] = npc_id
    _save_json(fp, existing)
    return {"ok": True}


def api_npc_diary_delete(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("npc_id", "")).strip()
    date = str(body.get("date", "")).strip()
    if not npc_id or not date:
        return {"ok": False, "error": "missing npc_id or date"}
    fp = WORLD_DIR / "npc_diary" / npc_id / f"{date}.json"
    if not fp.exists():
        return {"ok": False, "error": "diary not found"}
    os.remove(str(fp))
    return {"ok": True}


def api_npc_event_lib(npc_id: str = "", category: str = ""):
    if npc_id:
        events_dir = WORLD_DIR / "npc_events"
        all_events = []
        for pattern in [
            f"npc_{npc_id}_events.json",
            f"npc_{npc_id.replace('npc_', '')}_events.json",
        ]:
            fp = events_dir / pattern
            if fp.exists():
                data = _load_json(fp) or {}
                if isinstance(data, list):
                    # 旧版扁平列表
                    all_events.extend(data)
                elif isinstance(data, dict):
                    # NPCEventLibrary 格式：从 categories 中提取
                    for cat_name, cat_data in data.get("categories", {}).items():
                        for tpl in cat_data.get("templates", []):
                            tpl["category"] = tpl.get("category", cat_name)
                            all_events.append(tpl)
                else:
                    items = data.get("events", data.get("templates", []))
                    all_events.extend(items)
        if category:
            all_events = [e for e in all_events if e.get("category") == category]
        return {"events": all_events, "npc_id": npc_id, "count": len(all_events)}
    return {"npc_events": {}, "npc_id": ""}


def api_npc_event_lib_save(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("npc_id", "")).strip()
    if not npc_id:
        return {"ok": False, "error": "missing npc_id"}
    fp = WORLD_DIR / "npc_events" / f"npc_{npc_id}_events.json"
    # 保持 NPCEventLibrary 的 dict 格式（含 categories）
    raw = _load_json(fp) or {}
    if isinstance(raw, list):
        raw = _empty_event_lib(npc_id)
    data = raw if isinstance(raw, dict) else _empty_event_lib(npc_id)
    cat_key = str(body.get("category", "workday")).strip()
    if cat_key not in data.get("categories", {}):
        data.setdefault("categories", {})[cat_key] = {"label": cat_key, "templates": []}
    tpl_id = str(body.get("tpl_id", "")).strip()
    # 前端把模板数据放在 body.template 里，兼容旧版直接传平字段
    tpl_entry = (
        body.get("template", body) if isinstance(body.get("template"), dict) else body
    )
    templates = data["categories"][cat_key].setdefault("templates", [])
    if tpl_id:
        for i, item in enumerate(templates):
            if item.get("id") == tpl_id:
                templates[i] = {**item, **tpl_entry}
                break
        else:
            templates.append(tpl_entry)
    else:
        templates.append(tpl_entry)
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    _save_json(fp, data)
    return {"ok": True}


def api_npc_event_lib_delete(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("npc_id", "")).strip()
    tpl_id = str(body.get("tpl_id", "")).strip()
    if not npc_id or not tpl_id:
        return {"ok": False, "error": "missing npc_id or tpl_id"}
    fp = WORLD_DIR / "npc_events" / f"npc_{npc_id}_events.json"
    raw = _load_json(fp) or {}
    if isinstance(raw, list):
        raw = _empty_event_lib(npc_id)
    data = raw if isinstance(raw, dict) else _empty_event_lib(npc_id)
    for cat in data.get("categories", {}).values():
        templates = cat.get("templates", [])
        cat["templates"] = [t for t in templates if t.get("id") != tpl_id]
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    _save_json(fp, data)
    return {"ok": True}


def api_activity_lib(category: str = "weekday"):
    data = _load_json(WORLD_DIR / "daily_activity_library.json") or {}
    if category:
        return data.get(category, {"label": category, "templates": []})
    return data


def api_activity_lib_save(body: dict | None = None):
    body = body or {}
    cat = str(body.get("category", "weekday")).strip()
    data = _load_json(WORLD_DIR / "daily_activity_library.json") or {}
    cat_data = data.setdefault(cat, {"label": cat, "templates": []})
    tpl_id = str(body.get("tpl_id", "")).strip()
    templates = cat_data.get("templates", [])
    if tpl_id:
        for i, tpl in enumerate(templates):
            if tpl.get("id") == tpl_id:
                templates[i] = {**tpl, **body}
                break
        else:
            templates.append(body)
    else:
        templates.append(body)
    _save_json(WORLD_DIR / "daily_activity_library.json", data)
    return {"ok": True}


def api_activity_lib_delete(body: dict | None = None):
    body = body or {}
    cat = str(body.get("category", "weekday")).strip()
    tpl_id = str(body.get("tpl_id", "")).strip()
    if not tpl_id:
        return {"ok": False, "error": "missing tpl_id"}
    data = _load_json(WORLD_DIR / "daily_activity_library.json") or {}
    cat_data = data.setdefault(cat, {"label": cat, "templates": []})
    cat_data["templates"] = [
        t for t in cat_data.get("templates", []) if t.get("id") != tpl_id
    ]
    _save_json(WORLD_DIR / "daily_activity_library.json", data)
    return {"ok": True}


def api_npc_important_toggle(body: dict | None = None):
    body = body or {}
    npc_id = str(body.get("npc_id", "")).strip()
    if not npc_id:
        return {"ok": False, "error": "missing npc_id"}
    rows = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
    for row in rows:
        if row.get("id") == npc_id:
            row["sub_type"] = (
                "normal" if row.get("sub_type") == "important" else "important"
            )
            _save_json(WORLD_DIR / "npcs" / "npcs.json", rows)
            return {"ok": True, "id": npc_id, "sub_type": row["sub_type"]}
    return {"ok": False, "error": "npc_not_found"}


# ==================== Register all ====================

PLUGIN_NAME = "phrolova_life_sim"
PAGE_API_PREFIX = f"/{PLUGIN_NAME}"


def api_world_diary_style():
    fp = DATA_DIR / "diary_style.json"
    if not fp.exists():
        return {"ok": False, "error": "no diary_style data"}
    return {"ok": True, "diary_style": _load_json(fp)}


def register_all_api(plugin, logger=None):
    """注册所有 API 到 AstrBot Pages 系统。

    使用 plugin.context.register_web_api(path, handler, methods, description)。
    路径前缀 /phrolova_life_sim/page/<route>。
    """
    global _plugin_ref
    _plugin_ref = plugin
    register = plugin.context.register_web_api

    def _life_core():
        core = getattr(plugin, "life_core", None)
        if core is None:
            return None
        try:
            core.ensure_defaults()
        except Exception as e:
            if logger:
                logger.warning(
                    f"[phrolova_life_sim] life_core.ensure_defaults() failed: {e}"
                )
        return core

    def _ensure_npc_diary_generator(core) -> bool:
        if core is None or getattr(core, "npc_diary", None) is None:
            return False
        if getattr(core.npc_diary, "diary_gen", None) is not None:
            return True
        diary_generator = getattr(plugin, "diary_generator", None)
        if diary_generator is None:
            return False
        core.npc_diary.diary_gen = diary_generator
        return True

    def _runtime_config() -> dict:
        getter = getattr(plugin, "get_runtime_config", None)
        if callable(getter):
            try:
                return normalize_config(getter())
            except Exception:
                pass
        return normalize_config({})

    def _nickname_manager():
        manager = getattr(plugin, "nickname_manager", None)
        if manager is not None and hasattr(manager, "apply_config"):
            try:
                manager.apply_config(_runtime_config())
            except Exception as exc:
                if logger:
                    logger.warning(
                        f"[phrolova_life_sim] nickname apply_config failed: {exc}"
                    )
        return manager

    def _world_actions_allowed() -> bool:
        return bool(get_path(_runtime_config(), "pages.allow_world_actions", True))

    def _blocked_world_action() -> dict:
        return {
            "ok": False,
            "error": "world_actions_disabled",
            "message": "前端写入世界已在配置中关闭",
        }

    def _schedule_manager():
        return getattr(plugin, "schedule_manager", None)

    def api_schedule_list_action():
        manager = _schedule_manager()
        if manager is None or not hasattr(manager, "get_all_schedules"):
            return api_schedule_list()
        return {"schedules": [item.to_dict() for item in manager.get_all_schedules()]}

    def api_schedule_detail_action(event_id: str = ""):
        manager = _schedule_manager()
        if manager is None or not hasattr(manager, "get_schedule"):
            return api_schedule_detail(event_id=event_id)
        entry = manager.get_schedule(event_id)
        if not entry:
            return {"ok": False, "error": "not found"}
        return {"ok": True, "schedule": entry.to_dict()}

    def api_schedule_delete_action(event_id: str = ""):
        if not _world_actions_allowed():
            return _blocked_world_action()
        manager = _schedule_manager()
        if manager is None or not hasattr(manager, "delete_schedule"):
            return api_schedule_delete(event_id=event_id)
        ok = manager.delete_schedule(event_id)
        if not ok:
            return {"ok": False, "error": "not found or delete failed"}
        return {"ok": True}

    def api_config_runtime(body: dict | None = None):
        if body:
            updater = getattr(plugin, "update_runtime_config", None)
            if not callable(updater):
                return {"ok": False, "error": "config_update_not_available"}
            try:
                return {"ok": True, "config": normalize_config(updater(body))}
            except Exception as exc:
                return {
                    "ok": False,
                    "error": "config_update_failed",
                    "message": str(exc),
                }
        return {"ok": True, "config": _runtime_config()}

    def _proactivity_loop():
        return getattr(plugin, "proactivity_loop", None)

    def api_proactivity_status():
        loop = _proactivity_loop()
        if loop is not None and hasattr(loop, "status"):
            return loop.status()
        core = getattr(plugin, "life_core", None)
        if core is None:
            return {"ok": False, "error": "life_core_not_available"}
        state = core.store.read_json("proactivity_state.json", default={})
        log = core.store.read_json("proactivity_log.json", default=[])
        notifications = core.store.read_json("notification_log.json", default=[])
        return {
            "ok": True,
            "running": False,
            "enabled": get_path(
                _runtime_config(), "proactivity.enable_heartbeat", True
            ),
            "last_tick_at": state.get("last_tick_at", "")
            if isinstance(state, dict)
            else "",
            "last_tick_result": state.get("last_tick_result", {})
            if isinstance(state, dict)
            else {},
            "pending_notifications": state.get("pending_notifications", [])
            if isinstance(state, dict)
            and isinstance(state.get("pending_notifications", []), list)
            else [],
            "recent_log": log[-12:][::-1] if isinstance(log, list) else [],
            "notifications": notifications[-8:][::-1]
            if isinstance(notifications, list)
            else [],
        }

    async def api_proactivity_toggle(body: dict | None = None):
        body = body or {}
        enabled = bool(body.get("enabled", True))
        updater = getattr(plugin, "update_runtime_config", None)
        if callable(updater):
            updater({"proactivity": {"enable_heartbeat": enabled}})
        if not enabled:
            loop = _proactivity_loop()
            if loop is not None and hasattr(loop, "stop"):
                await loop.stop()
            plugin.proactivity_loop = None
            return api_proactivity_status()
        if getattr(plugin, "life_core", None) is None:
            return {"ok": False, "error": "life_core_not_available"}
        loop = _proactivity_loop()
        if loop is None:
            from .life_core.proactivity_loop import ProactivityLoop

            loop = ProactivityLoop(
                life_core=plugin.life_core,
                plugin=plugin,
                config_value_fn=plugin.config_value,
            )
            plugin.proactivity_loop = loop
        if hasattr(loop, "start"):
            await loop.start()
        return loop.status()

    async def api_proactivity_tick(body: dict | None = None):
        loop = _proactivity_loop()
        if loop is None:
            if getattr(plugin, "life_core", None) is None:
                return {"ok": False, "error": "life_core_not_available"}
            from .life_core.proactivity_loop import ProactivityLoop

            loop = ProactivityLoop(
                life_core=plugin.life_core,
                plugin=plugin,
                config_value_fn=plugin.config_value,
            )
            plugin.proactivity_loop = loop
        result = await loop.tick_once()
        return {"ok": True, "result": result, "status": loop.status()}

    def api_thinking_status():
        getter = getattr(plugin, "thinking_status", None)
        if callable(getter):
            try:
                return getter()
            except Exception as exc:
                return {
                    "ok": False,
                    "error": "thinking_status_failed",
                    "message": str(exc),
                }
        return {
            "ok": True,
            "running": bool(getattr(plugin, "thinking_mode", False)),
            "remaining_seconds": 0,
            "has_report": bool(getattr(plugin, "_last_thinking_report", None)),
        }

    async def api_thinking_run(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        starter = getattr(plugin, "start_thinking_time", None)
        if not callable(starter):
            return {"ok": False, "error": "thinking_not_available"}
        try:
            return starter()
        except Exception as exc:
            return {
                "ok": False,
                "error": "thinking_start_failed",
                "message": str(exc),
            }

    def api_music_skills_action():
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        return {"ok": True, "skills": core.music.skills()}

    def api_music_repertoire_action():
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        return {"ok": True, "repertoire": core.music.repertoire()}

    def api_world_events(
        date: str = "",
        source: str = "",
        entity_id: str = "",
        min_importance: float = 0.0,
        limit: int = 100,
        role: str = "owner",
    ):
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        min_value = min_importance if min_importance > 0 else None
        events = core.world_events.list_events(
            date=_clean_date(date) or "",
            source=str(source or ""),
            entity_id=str(entity_id or ""),
            min_importance=min_value,
            role=str(role or "owner"),
            limit=max(1, min(int(limit or 100), 500)),
        )
        return {"ok": True, "events": events, "count": len(events)}

    def api_world_timeline(
        date: str = "",
        q: str = "",
        role: str = "owner",
        limit: int = 80,
    ):
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        date = _clean_date(date) or ""
        limit_i = max(1, min(int(limit or 80), 300))
        if q:
            items = core.self_timeline.query(
                str(q or ""),
                date=date,
                role=str(role or "owner"),
                limit=limit_i,
            )
        else:
            items = core.self_timeline.build_for_date(
                date or datetime.now().strftime("%Y-%m-%d"),
                force=False,
            )
            items = [
                item
                for item in items
                if core.world_events.is_visible(
                    {
                        "sensitivity": item.get("sensitivity", "normal"),
                        "visibility": item.get("visibility", {}),
                    },
                    str(role or "owner"),
                )
            ][:limit_i]
        return {"ok": True, "date": date, "items": items, "count": len(items)}

    def api_world_proactive_candidates(
        status: str = "",
        include_inactive: bool = False,
        limit: int = 80,
    ):
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        items = core.proactive_candidates.list(
            status=str(status or ""),
            include_inactive=bool(include_inactive),
            limit=max(1, min(int(limit or 80), 300)),
        )
        return {"ok": True, "candidates": items, "count": len(items)}

    def api_world_proactive_candidate_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        body = body or {}
        candidate_id = str(body.get("candidate_id") or body.get("id") or "").strip()
        action = str(body.get("action") or "").strip()
        reason = str(body.get("reason") or "manual").strip()
        if not candidate_id or action not in {"approve", "defer", "drop", "review"}:
            return {"ok": False, "error": "bad_candidate_action"}
        rows = core.proactive_candidates.list(limit=500, include_inactive=True)
        candidate = next((row for row in rows if row.get("id") == candidate_id), None)
        if not candidate:
            return {"ok": False, "error": "candidate_not_found"}
        decision = core.proactive_reviewer.review(candidate)
        if action == "review":
            updated = core.proactive_candidates.update_status(
                candidate_id,
                "pending",
                reason=decision.get("reason", ""),
                review=decision,
            )
            core.proactive_audit.record(
                candidate=updated or candidate,
                action="reviewed",
                decision=decision,
                reason=reason,
            )
        else:
            status_map = {"approve": "approved", "defer": "deferred", "drop": "dropped"}
            updated = core.proactive_candidates.update_status(
                candidate_id,
                status_map[action],
                reason=reason,
                review=decision,
            )
            core.proactive_audit.record(
                candidate=updated or candidate,
                action=f"manual_{action}",
                decision=decision,
                reason=reason,
            )
        return {"ok": True, "candidate": updated or candidate, "decision": decision}

    def api_world_proactive_audit(limit: int = 80):
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        return {
            "ok": True,
            "items": core.proactive_audit.recent(max(1, min(int(limit or 80), 200))),
        }

    def api_world_token_usage(days: int = 7):
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        return core.token_budget.summary(days=max(1, min(int(days or 7), 60)))

    def api_world_diagnostics():
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core_not_available"}
        report = core.diagnostics.report()
        if hasattr(core, "rag"):
            try:
                report["rag_backend"] = core.rag.backend_status()
            except Exception as exc:
                report["rag_backend"] = {
                    "enabled": False,
                    "backend": "jsonl",
                    "error": str(exc),
                }
        return report

    def api_nickname_status_action():
        manager = _nickname_manager()
        if manager is not None and hasattr(manager, "status"):
            return manager.status()
        return api_nickname_status()

    def api_nickname_candidates_action(limit: int = 10, date: str = ""):
        manager = _nickname_manager()
        if manager is None or not hasattr(manager, "generate_candidates"):
            return {
                "ok": False,
                "error": "nickname_manager_not_available",
                "message": "群名片管理器不可用",
            }
        date = _clean_date(date) or datetime.now().strftime("%Y-%m-%d")
        try:
            limit_i = max(1, min(50, int(limit or 10)))
        except (TypeError, ValueError):
            limit_i = 10
        return {
            "ok": True,
            "date": date,
            "candidates": manager.generate_candidates(today=date, limit=limit_i),
        }

    async def api_nickname_apply_action(body: dict | None = None):
        body = body or {}
        manager = _nickname_manager()
        if manager is None or not hasattr(manager, "apply_nickname"):
            return {
                "ok": False,
                "error": "nickname_manager_not_available",
                "message": "群名片管理器不可用",
            }
        nickname = str(body.get("nickname") or body.get("card") or "").strip()
        group_id = str(body.get("group_id") or "").strip() or None
        platform_id = str(body.get("platform_id") or "").strip() or None
        return await manager.apply_nickname(
            nickname,
            group_id=group_id,
            platform_id=platform_id,
            source="manual",
        )

    async def api_nickname_auto_action(body: dict | None = None):
        manager = _nickname_manager()
        if manager is None or not hasattr(manager, "update_nickname"):
            return {
                "ok": False,
                "error": "nickname_manager_not_available",
                "message": "群名片管理器不可用",
            }
        return await manager.update_nickname()

    def _interesting_highlights_manager():
        return getattr(plugin, "interesting_highlights", None)

    def api_interesting_highlights_list(limit: int = 60):
        manager = _interesting_highlights_manager()
        if manager is None or not hasattr(manager, "list_records"):
            return {"ok": False, "error": "interesting_highlights_not_available"}
        try:
            limit_i = max(1, min(365, int(limit or 60)))
        except (TypeError, ValueError):
            limit_i = 60
        items = manager.list_records(limit=limit_i)
        return {"ok": True, "items": items, "count": len(items)}

    def api_interesting_highlights_read(date: str = ""):
        manager = _interesting_highlights_manager()
        if manager is None or not hasattr(manager, "get"):
            return {"ok": False, "error": "interesting_highlights_not_available"}
        date = _clean_date(date) or datetime.now().strftime("%Y-%m-%d")
        item = manager.get(date)
        if not item:
            return {"ok": False, "error": "highlight_not_found", "date": date}
        return {"ok": True, "date": date, "item": item}

    async def api_interesting_highlights_generate(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        body = body or {}
        date = _clean_date(body.get("date")) or datetime.now().strftime("%Y-%m-%d")
        diary_generator = getattr(plugin, "diary_generator", None)
        if diary_generator is None:
            return {"ok": False, "error": "diary_generator_not_available"}
        entry = diary_generator.get_entry(date)
        if not entry:
            return {"ok": False, "error": "diary_not_found", "date": date}
        core = _life_core()
        snapshot = None
        if core is not None:
            try:
                snapshot = core.simulator.run(date)
            except Exception:
                snapshot = None
        generator = getattr(plugin, "_generate_interesting_highlights_for_entry", None)
        if not callable(generator):
            return {
                "ok": False,
                "error": "interesting_highlights_generator_not_available",
            }
        item = await generator(entry, date, snapshot)
        if item is None:
            return {
                "ok": False,
                "error": "interesting_highlights_disabled",
                "date": date,
            }
        return {"ok": True, "date": date, "item": item}

    def _npc_soulmap_manager():
        return getattr(plugin, "npc_soulmap", None)

    def _runtime_npc_soulmap_limits() -> tuple[int, float]:
        cfg = _runtime_config()
        max_items = as_int(get_path(cfg, "npc_soulmap.max_items_per_npc", 24), 24)
        min_score = as_float(get_path(cfg, "npc_soulmap.min_score", 0.55), 0.55)
        return max(1, min(200, max_items)), max(0.0, min(1.0, min_score))

    def _resolve_npc_for_soulmap(npc_id: str) -> dict | object | None:
        npc_id = str(npc_id or "").strip()
        if not npc_id:
            return None
        core = _life_core()
        if core is not None and hasattr(core, "npcs"):
            try:
                npc = core.npcs.get(npc_id)
                if npc:
                    return npc
            except Exception:
                pass
        rows = _load_json(WORLD_DIR / "npcs" / "npcs.json") or []
        for row in rows:
            if isinstance(row, dict) and row.get("id") == npc_id:
                return row
        profiles = _load_json(WORLD_DIR / "npcs" / "profiles.json") or {}
        if isinstance(profiles, dict) and isinstance(profiles.get(npc_id), dict):
            return profiles[npc_id]
        return None

    def api_npc_soulmap_list():
        manager = _npc_soulmap_manager()
        if manager is None or not hasattr(manager, "list_profiles"):
            return {"ok": False, "error": "npc_soulmap_not_available"}
        return {"ok": True, "profiles": manager.list_profiles()}

    def api_npc_soulmap_get(npc_id: str = ""):
        manager = _npc_soulmap_manager()
        if manager is None or not hasattr(manager, "get_profile"):
            return {"ok": False, "error": "npc_soulmap_not_available"}
        npc_id = str(npc_id or "").strip()
        if not npc_id:
            return {"ok": False, "error": "missing_npc_id"}
        max_items, min_score = _runtime_npc_soulmap_limits()
        profile = manager.get_profile(npc_id)
        profile.setdefault("npc_id", npc_id)
        profile.setdefault("max_items", max_items)
        return {
            "ok": True,
            "profile": profile,
            "max_items": max_items,
            "min_score": min_score,
        }

    def api_npc_soulmap_save(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        body = body or {}
        manager = _npc_soulmap_manager()
        if manager is None or not hasattr(manager, "upsert_item"):
            return {"ok": False, "error": "npc_soulmap_not_available"}
        npc_id = str(body.get("npc_id", "") or "").strip()
        npc = _resolve_npc_for_soulmap(npc_id)
        if not npc:
            return {"ok": False, "error": "npc_not_found", "npc_id": npc_id}
        default_max, _ = _runtime_npc_soulmap_limits()
        max_items = as_int(body.get("max_items", default_max), default_max)
        item = body.get("item") if isinstance(body.get("item"), dict) else body
        return manager.upsert_item(
            npc,
            item,
            max_items=max(1, min(200, max_items)),
            manual=True,
        )

    def api_npc_soulmap_delete(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        body = body or {}
        manager = _npc_soulmap_manager()
        if manager is None or not hasattr(manager, "delete_item"):
            return {"ok": False, "error": "npc_soulmap_not_available"}
        npc_id = str(body.get("npc_id", "") or "").strip()
        item_id = str(body.get("item_id", "") or body.get("id", "")).strip()
        if not npc_id or not item_id:
            return {"ok": False, "error": "missing_npc_id_or_item_id"}
        return manager.delete_item(npc_id, item_id)

    def api_npc_soulmap_clear(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        body = body or {}
        manager = _npc_soulmap_manager()
        if manager is None or not hasattr(manager, "clear_profile"):
            return {"ok": False, "error": "npc_soulmap_not_available"}
        npc_id = str(body.get("npc_id", "") or "").strip()
        if not npc_id:
            return {"ok": False, "error": "missing_npc_id"}
        return manager.clear_profile(npc_id)

    def api_npc_soulmap_limit(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        body = body or {}
        manager = _npc_soulmap_manager()
        if manager is None or not hasattr(manager, "set_limit"):
            return {"ok": False, "error": "npc_soulmap_not_available"}
        npc_id = str(body.get("npc_id", "") or "").strip()
        if not npc_id:
            return {"ok": False, "error": "missing_npc_id"}
        default_max, _ = _runtime_npc_soulmap_limits()
        max_items = as_int(body.get("max_items", default_max), default_max)
        return manager.set_limit(npc_id, max_items=max(1, min(200, max_items)))

    async def api_diary_generate_action(body: dict | None = None):
        body = body or {}
        date = str(body.get("date", "") or datetime.now().strftime("%Y-%m-%d")).strip()
        overwrite = bool(body.get("overwrite", False))
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return {
                "ok": False,
                "error": "invalid_date",
                "message": "日期格式必须是 YYYY-MM-DD",
            }

        diary_generator = getattr(plugin, "diary_generator", None)
        existing = (
            diary_generator.get_entry(date) if diary_generator is not None else None
        )
        if existing and not overwrite:
            return {
                "ok": True,
                "date": date,
                "existing": True,
                "generated": False,
                "content": existing.content,
                "metadata": getattr(existing, "metadata", {}),
            }

        generator = getattr(plugin, "_generate_diary_entry", None)
        if callable(generator):
            try:
                entry = await generator(date, overwrite_world_snapshot=overwrite)
            except Exception as exc:
                return {
                    "ok": False,
                    "error": "diary_generation_failed",
                    "message": str(exc),
                    "date": date,
                }
        else:
            return {
                "ok": False,
                "error": "world_diary_generator_not_available",
                "message": "旧随机日记生成器已删除，日记必须通过 v3 世界快照生成。",
            }
        content = getattr(entry, "content", "") if entry is not None else ""
        if not str(content or "").strip():
            return {
                "ok": False,
                "error": "empty_diary_content",
                "message": "日记生成完成但内容为空，请检查当前 LLM Provider 是否可用。",
                "date": date,
            }

        return {
            "ok": True,
            "date": date,
            "existing": False,
            "generated": True,
            "content": content,
            "metadata": getattr(entry, "metadata", {}),
        }

    def api_world_opportunity_action(body: dict):
        if not _world_actions_allowed():
            return _blocked_world_action()
        core = _life_core()
        if core is None:
            return {"ok": False, "error": "life_core_not_available"}
        body = body or {}
        action = str(body.get("action", "")).strip()
        opportunity_id = str(
            body.get("id", "") or body.get("opportunity_id", "")
        ).strip()
        note = str(body.get("note", "") or "")
        date = str(body.get("date", "") or "") or None
        if not opportunity_id:
            return {"ok": False, "error": "missing_opportunity_id"}
        if action == "accept":
            return core.accept_opportunity(opportunity_id, date=date, note=note)
        if action == "decline":
            return core.decline_opportunity(opportunity_id, date=date, note=note)
        return {"ok": False, "error": "unknown_action"}

    def api_world_choice_resolve(body: dict):
        if not _world_actions_allowed():
            return _blocked_world_action()
        core = _life_core()
        if core is None:
            return {"ok": False, "error": "life_core_not_available"}
        body = body or {}
        choice_id = str(body.get("choice_id", "") or body.get("id", "")).strip()
        option_id = str(body.get("option_id", "")).strip()
        date = str(body.get("date", "") or "") or None
        if not choice_id or not option_id:
            return {"ok": False, "error": "missing_choice_or_option"}
        return core.resolve_event_choice(choice_id, option_id, date=date)

    async def api_world_tick_action(body: dict):
        if not _world_actions_allowed():
            return _blocked_world_action()
        core = _life_core()
        if core is None:
            return {"ok": False, "error": "life_core_not_available"}
        body = body or {}
        date = str(body.get("date", "") or "") or None
        force = bool(body.get("force", False))
        mode = str(body.get("mode") or "non-llm").strip().lower()
        try:
            core.npcs.move_roamers()
            raw = ""
            if mode == "llm":
                context = getattr(plugin, "context", None)
                provider_getter = getattr(context, "get_using_provider", None)
                if not callable(provider_getter):
                    return {
                        "ok": False,
                        "error": "provider_not_available",
                        "message": "当前 AstrBot Provider 不可用，无法执行 LLM 世界推进。可先用非 LLM 推进，或在聊天中使用 世界LLM推进。",
                    }
                provider = provider_getter()
                tick, snapshot, raw = await core.tick_with_llm(
                    provider,
                    date=date,
                    force=force,
                    force_simulation=True,
                )
            else:
                tick, snapshot = core.tick_and_simulate(date, force_simulation=force)
        except Exception as exc:
            logger.exception("world tick failed")
            return {
                "ok": False,
                "error": "world_tick_failed",
                "message": str(exc),
                "mode": mode,
                "date": date,
            }
        return {
            "ok": True,
            "mode": "llm" if mode == "llm" else "non-llm",
            "tick": tick,
            "raw": raw[:2000] if raw else "",
            "snapshot": {
                "date": snapshot.date,
                "timeline_count": len(snapshot.timeline),
                "events_count": len(snapshot.events),
                "money_changes_count": len(snapshot.money_changes),
                "mood": snapshot.mood_state.to_dict(),
            },
        }

    def api_world_maintain_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        core = _life_core()
        if core is None:
            return {"ok": False, "error": "life_core_not_available"}
        body = body or {}
        date = str(body.get("date", "") or "") or None
        core.npcs.move_roamers()
        result = core.maintain_world(date=date)
        result["ok"] = True
        return result

    def api_world_health(body: dict | None = None, repair: bool = False):
        body = body or {}
        repair = bool(body.get("repair", repair))
        if repair and not _world_actions_allowed():
            return _blocked_world_action()
        core = getattr(plugin, "life_core", None)
        if core is None:
            return {"ok": False, "error": "life_core_not_available"}
        if not hasattr(core, "health_check"):
            return {"ok": False, "error": "health_check_not_available"}
        result = core.health_check(repair=repair)
        result["ok"] = bool(result.get("ok"))
        return result

    def api_world_backups(
        body: dict | None = None, create: bool = False, limit: int = 30
    ):
        body = body or {}
        create = bool(body.get("create", create))
        try:
            limit = max(1, min(100, int(body.get("limit", limit))))
        except (TypeError, ValueError):
            limit = 30
        core = getattr(plugin, "life_core", None)
        if core is None:
            return {"ok": False, "error": "life_core_not_available"}
        if create:
            if not _world_actions_allowed():
                return _blocked_world_action()
            note = str(body.get("note", "") or "")
            if not hasattr(core, "create_backup"):
                return {"ok": False, "error": "backup_not_available"}
            return core.create_backup(note=note)
        if not hasattr(core, "list_backups"):
            return {"ok": False, "error": "backup_list_not_available"}
        return core.list_backups(limit=limit)

    def api_world_npc_update_action(body: dict):
        if not _world_actions_allowed():
            return _blocked_world_action()
        body = body or {}
        core = _life_core()
        if core is not None and hasattr(core, "rename_npc"):
            npc_id = str(body.get("id", "") or body.get("npc_id", "")).strip()
            name = str(body.get("name", "")).strip()
            result = core.rename_npc(npc_id, name)
            if isinstance(result, dict) and "ok" in result:
                return result
            if isinstance(result, dict):
                return {"ok": True, **result}
            return {"ok": bool(result), "result": result}
        return api_world_npc_update(body)

    def api_world_event_template_save_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        return api_world_event_template_save(body)

    def api_world_event_template_delete_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        return api_world_event_template_delete(body)

    def api_world_work_template_save_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        return api_world_work_template_save(body)

    def api_world_work_template_delete_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        return api_world_work_template_delete(body)

    def api_world_goal_template_save_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        return api_world_goal_template_save(body)

    def api_world_goal_template_delete_action(body: dict | None = None):
        if not _world_actions_allowed():
            return _blocked_world_action()
        return api_world_goal_template_delete(body)

    async def api_npc_diary_generate(body: dict | None = None):
        body = body or {}
        npc_id = str(body.get("npc_id", "")).strip()
        date = str(body.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()
        if not npc_id:
            return {"ok": False, "error": "missing npc_id"}
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core not available"}
        if not _ensure_npc_diary_generator(core):
            return {"ok": False, "error": "npc_diary_generator_not_available"}
        try:
            npc = next((n for n in core.npcs.npcs() if n.id == npc_id), None)
            if not npc:
                return {"ok": False, "error": f"npc {npc_id} not found"}
            result = await core.npc_diary.generate_single_diary(npc, date)
            if not result or not str(result.get("content", "") or "").strip():
                return {
                    "ok": False,
                    "error": "npc_diary_generation_failed",
                    "message": "NPC 日记未生成内容，可能缺少该 NPC 的日记 Prompt 或 LLM Provider 不可用。",
                    "date": date,
                    "npc_id": npc_id,
                }
            return {
                "ok": True,
                "date": date,
                "npc_id": npc_id,
                "preview": str(result.get("content", ""))[:200],
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    async def api_npc_diary_generate_all(body: dict | None = None):
        body = body or {}
        date = str(body.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()
        core = _life_core()
        if not core:
            return {"ok": False, "error": "life_core not available"}
        if not _ensure_npc_diary_generator(core):
            return {"ok": False, "error": "npc_diary_generator_not_available"}
        try:
            result = await core.npc_diary.generate_daily_diaries(date)
            return {
                "ok": True,
                "date": date,
                "generated": len(result.get("generated", [])),
                "skipped": len(result.get("skipped", [])),
                "errors": len(result.get("errors", [])),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    async def api_chat_cmd(body: dict | None = None):
        body = body or {}
        cmd = str(body.get("cmd", "")).strip()
        if not cmd:
            return {"ok": False, "error": "missing cmd"}
        try:
            lines = []
            cmd_lower = cmd.lower().strip()
            if cmd_lower.startswith(("世界状态", "wszt")):
                core = _life_core()
                if core:
                    s = core.economy.load_state()
                    lines.append(f"余额: {s.balance:.2f}")
                    lines.append(f"疲劳: {(s.work_fatigue or 0) * 100:.0f}%")
                    lines.append(f"能量: {(s.energy or 0) * 100:.0f}%")
                    lines.append(f"声誉: {(s.reputation or 0) * 100:.0f}%")
            else:
                lines.append("命令已接收: " + cmd)
            return {"ok": True, "output": "\n".join(lines) or "ok"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    api_map = [
        # (route, handler, methods, description)
        ("diary/dates", api_diary_dates, ["GET"], "列出所有日记日期"),
        ("diary/read", api_diary_read, ["GET"], "读取指定日期日记"),
        ("diary/save", api_diary_save, ["POST"], "保存日记"),
        ("diary/delete", api_diary_delete, ["GET"], "删除日记"),
        ("diary/search", api_diary_search, ["GET"], "搜索日记"),
        ("diary/delete", api_diary_delete, ["GET", "POST"], "删除日记"),
        ("diary/delete_many", api_diary_delete_many, ["POST"], "批量删除日记"),
        ("diary/clear", api_diary_clear, ["POST"], "清空所有日记"),
        ("diary/generate", api_diary_generate_action, ["POST"], "生成日记"),
        ("diary_prompt/list", api_diary_prompt_list, ["GET"], "日记 Prompt 列表"),
        ("diary_prompt/get", api_diary_prompt_get, ["GET"], "读取日记 Prompt"),
        ("diary_prompt/save", api_diary_prompt_save, ["POST"], "保存日记 Prompt"),
        (
            "interesting_highlights/list",
            api_interesting_highlights_list,
            ["GET"],
            "日记高亮历史",
        ),
        (
            "interesting_highlights/read",
            api_interesting_highlights_read,
            ["GET"],
            "读取日记高亮",
        ),
        (
            "interesting_highlights/generate",
            api_interesting_highlights_generate,
            ["POST"],
            "生成日记高亮",
        ),
        ("varlibs", api_varlibs_list, ["GET"], "列出变量库"),
        ("varlibs/view", api_varlibs_view, ["GET"], "查看变量库内容"),
        ("varlibs/manage", api_varlibs_manage, ["GET", "POST"], "管理变量库"),
        ("calendar/view", api_calendar_view, ["GET"], "查看日历事件"),
        ("calendar/manage", api_calendar_manage, ["GET", "POST"], "管理日历"),
        ("calendar/clear", api_calendar_clear, ["POST"], "清空日历"),
        (
            "calendar/delete_many",
            api_calendar_delete_many,
            ["POST"],
            "批量删除日历日期",
        ),
        ("schedule/list", api_schedule_list_action, ["GET"], "列出日程"),
        ("schedule/detail", api_schedule_detail_action, ["GET"], "查看日程详情"),
        ("schedule/delete", api_schedule_delete_action, ["GET", "POST"], "删除日程"),
        ("events/templates", api_events_templates, ["GET"], "事件模板库"),
        (
            "world/event_templates",
            api_world_event_templates,
            ["GET"],
            "v3 世界事件模板库",
        ),
        (
            "world/event_template_save",
            api_world_event_template_save_action,
            ["POST"],
            "v3 世界事件模板保存",
        ),
        (
            "world/event_template_delete",
            api_world_event_template_delete_action,
            ["POST"],
            "v3 世界事件模板删除",
        ),
        (
            "world/work_templates",
            api_world_work_templates,
            ["GET"],
            "v3 工作机会模板库",
        ),
        (
            "world/work_template_save",
            api_world_work_template_save_action,
            ["POST"],
            "v3 工作机会模板保存",
        ),
        (
            "world/work_template_delete",
            api_world_work_template_delete_action,
            ["POST"],
            "v3 工作机会模板删除",
        ),
        (
            "world/goal_templates",
            api_world_goal_templates,
            ["GET"],
            "v3 高价值目标模板库",
        ),
        (
            "world/goal_template_save",
            api_world_goal_template_save_action,
            ["POST"],
            "v3 高价值目标模板保存",
        ),
        (
            "world/goal_template_delete",
            api_world_goal_template_delete_action,
            ["POST"],
            "v3 高价值目标模板删除",
        ),
        ("nickname/status", api_nickname_status_action, ["GET"], "群名片状态"),
        ("nickname/candidates", api_nickname_candidates_action, ["GET"], "群名片候选"),
        ("nickname/apply", api_nickname_apply_action, ["POST"], "立即修改群名片"),
        ("nickname/auto", api_nickname_auto_action, ["POST"], "按推荐修改群名片"),
        ("proactivity/status", api_proactivity_status, ["GET"], "主动性心跳状态"),
        ("proactivity/toggle", api_proactivity_toggle, ["POST"], "主动性心跳开关"),
        ("proactivity/tick", api_proactivity_tick, ["POST"], "主动性心跳立即执行"),
        ("thinking/status", api_thinking_status, ["GET"], "思考时间状态"),
        ("thinking/run", api_thinking_run, ["POST"], "启动思考时间"),
        ("world/events", api_world_events, ["GET"], "世界事件日志"),
        ("world/timeline", api_world_timeline, ["GET"], "自我时间线"),
        (
            "world/proactive_candidates",
            api_world_proactive_candidates,
            ["GET"],
            "主动候选池",
        ),
        (
            "world/proactive_candidate_action",
            api_world_proactive_candidate_action,
            ["POST"],
            "主动候选操作",
        ),
        ("world/proactive_audit", api_world_proactive_audit, ["GET"], "主动审计日志"),
        ("world/token_usage", api_world_token_usage, ["GET"], "Token 消耗统计"),
        ("world/diagnostics", api_world_diagnostics, ["GET"], "世界表层诊断"),
        ("music/skills", api_music_skills_action, ["GET"], "音乐技能"),
        ("music/repertoire", api_music_repertoire_action, ["GET"], "曲目库"),
        ("world/diary_style", api_world_diary_style, ["GET"], "日记风格演化"),
        ("config/runtime", api_config_runtime, ["GET", "POST"], "运行配置读取与保存"),
        ("world/state", api_world_state, ["GET"], "v3 世界状态"),
        ("world/current", api_world_current, ["GET"], "v3 当前状态"),
        ("world/snapshot", api_world_snapshot, ["GET"], "v3 每日快照"),
        ("world/snapshot_dates", api_world_snapshot_dates, ["GET"], "v3 每日快照日期"),
        ("world/ledger", api_world_ledger, ["GET"], "v3 财富流水"),
        ("world/goals", api_world_goals, ["GET"], "v3 目标列表"),
        ("world/goal_lifecycle", api_world_goal_lifecycle, ["GET"], "v3 目标生命周期"),
        ("world/assets", api_world_assets, ["GET"], "v3 重要物品"),
        ("world/npcs", api_world_npcs, ["GET"], "v3 NPC 状态"),
        ("world/npc_update", api_world_npc_update_action, ["POST"], "v3 NPC 修改"),
        ("world/npc_profile", api_world_npc_profile, ["GET"], "v3 NPC 档案"),
        (
            "world/npc_storylines",
            api_world_npc_storylines,
            ["GET"],
            "v3 NPC 独立故事线",
        ),
        ("world/fatigue", api_world_fatigue, ["GET"], "v3 长期疲劳与休息"),
        ("world/opportunities", api_world_opportunities, ["GET"], "v3 限时机会"),
        ("world/choices", api_world_choices, ["GET"], "v3 待处理世界选择"),
        ("world/summary", api_world_summary, ["GET"], "v3 世界总结"),
        ("world/update_log", api_world_update_log, ["GET"], "v3 世界更新日志"),
        ("world/rag", api_world_rag, ["GET"], "v3 叙事记忆"),
        (
            "world/opportunity_action",
            api_world_opportunity_action,
            ["POST"],
            "v3 机会操作",
        ),
        ("world/choice_resolve", api_world_choice_resolve, ["POST"], "v3 世界选择处理"),
        ("world/tick", api_world_tick_action, ["POST"], "v3 非 LLM 世界推进"),
        ("world/maintain", api_world_maintain_action, ["GET", "POST"], "v3 世界维护"),
        ("world/health", api_world_health, ["GET", "POST"], "v3 世界数据健康检查"),
        ("world/backups", api_world_backups, ["GET", "POST"], "v3 世界备份"),
        ("world/weather_today", api_world_weather_today, ["GET"], "天气-今日"),
        ("world/weather_forecast", api_world_weather_forecast, ["GET"], "天气-预报"),
        ("npc/map", api_npc_map, ["GET"], "NPC 地图"),
        ("npc/grid", api_npc_grid, ["GET"], "NPC 格子"),
        ("npc/important_list", api_npc_important_list, ["GET"], "重要NPC列表"),
        ("npc/important_add", api_npc_important_add, ["POST"], "添加重要NPC"),
        ("npc/soulmap_list", api_npc_soulmap_list, ["GET"], "NPC SoulMap 列表"),
        ("npc/soulmap_get", api_npc_soulmap_get, ["GET"], "NPC SoulMap 详情"),
        ("npc/soulmap_save", api_npc_soulmap_save, ["POST"], "保存 NPC SoulMap 条目"),
        (
            "npc/soulmap_delete",
            api_npc_soulmap_delete,
            ["POST"],
            "删除 NPC SoulMap 条目",
        ),
        ("npc/soulmap_clear", api_npc_soulmap_clear, ["POST"], "清空 NPC SoulMap"),
        ("npc/soulmap_limit", api_npc_soulmap_limit, ["POST"], "设置 NPC SoulMap 上限"),
        ("npc/outline_set", api_npc_outline_set, ["POST"], "设置NPC大纲"),
        ("npc/outline_get", api_npc_outline_get, ["GET"], "读取NPC大纲"),
        ("npc/outline_clear", api_npc_outline_clear, ["POST"], "清除NPC大纲"),
        ("npc/outline_set_joint", api_npc_outline_set_joint, ["POST"], "设置联合大纲"),
        ("npc/add_building", api_npc_add_building, ["POST"], "添加建筑"),
        ("npc/diary_read", api_npc_diary_read, ["GET"], "NPC日记读取"),
        ("npc/diary_dates", api_npc_diary_dates, ["GET"], "NPC日记日期列表"),
        ("npc/diary_save", api_npc_diary_save, ["POST"], "NPC日记保存"),
        ("npc/diary_delete", api_npc_diary_delete, ["POST"], "NPC日记删除"),
        ("npc/diary_generate", api_npc_diary_generate, ["POST"], "NPC日记生成"),
        (
            "npc/diary_generate_all",
            api_npc_diary_generate_all,
            ["POST"],
            "NPC日记批量生成",
        ),
        ("npc/event_lib", api_npc_event_lib, ["GET"], "NPC事件库"),
        ("npc/event_lib_save", api_npc_event_lib_save, ["POST"], "保存NPC事件模板"),
        ("npc/event_lib_delete", api_npc_event_lib_delete, ["POST"], "删除NPC事件模板"),
        ("npc/important_toggle", api_npc_important_toggle, ["POST"], "切换NPC重要性"),
        ("activity_lib", api_activity_lib, ["GET"], "活动库"),
        ("activity_lib_save", api_activity_lib_save, ["POST"], "保存活动模板"),
        ("activity_lib_delete", api_activity_lib_delete, ["POST"], "删除活动模板"),
        ("chat/cmd", api_chat_cmd, ["POST"], "命令行"),
    ]

    def _wrap_handler(handler):
        async def wrapped_handler(**path_values):
            from quart import request

            query_values = request.args.to_dict(flat=True)
            values = {**query_values, **path_values}
            body = None
            if request.method.upper() in {"POST", "PUT", "PATCH"}:
                body = await request.get_json(silent=True)
                if body is None:
                    body = {}
            return await _invoke_page_handler(handler, values=values, body=body)

        wrapped_handler.__name__ = getattr(handler, "__name__", "wrapped_page_api")
        return wrapped_handler

    for route, handler, methods, desc in api_map:
        path = f"{PAGE_API_PREFIX}/{route}"
        try:
            register(path, _wrap_handler(handler), methods, desc)
            if logger:
                logger.info(f"[phrolova_life_sim] Registered API: {path}")
        except Exception as exc:
            if logger:
                logger.warning(f"[phrolova_life_sim] Failed to register {path}: {exc}")
