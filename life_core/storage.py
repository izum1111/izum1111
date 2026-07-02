"""
Small JSON storage layer with atomic writes and idempotency helpers.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable


def stable_id(*parts: Any, length: int = 16) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:length]


class JsonStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    def ensure_dir(self, *parts: str) -> Path:
        p = self.path(*parts)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def read_json(self, *parts: str, default: Any = None) -> Any:
        p = self.path(*parts)
        if not p.exists():
            return default
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)

    def write_json(self, *parts: str, data: Any) -> None:
        p = self.path(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(str(tmp), str(p))

    def ensure_json(self, *parts: str, default: Any) -> Any:
        p = self.path(*parts)
        if p.exists():
            return self.read_json(*parts, default=default)
        self.write_json(*parts, data=default)
        return default

    def update_json(
        self,
        *parts: str,
        default: Any,
        updater: Callable[[Any], Any],
    ) -> Any:
        data = self.read_json(*parts, default=default)
        new_data = updater(data)
        self.write_json(*parts, data=new_data)
        return new_data

    def read_jsonl(self, *parts: str) -> list[dict]:
        p = self.path(*parts)
        if not p.exists():
            return []
        rows = []
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rows.append(json.loads(line))
        return rows

    def append_jsonl(self, *parts: str, row: dict) -> None:
        p = self.path(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def id_exists(self, *parts: str, item_id: str, key: str = "id") -> bool:
        data = self.read_json(*parts, default=[])
        if isinstance(data, dict):
            if item_id in data:
                return True
            data = data.get("items", [])
        return any(isinstance(x, dict) and x.get(key) == item_id for x in data)

    def upsert_list_item(self, *parts: str, item: dict, key: str = "id") -> None:
        data = self.read_json(*parts, default=[])
        if isinstance(data, dict):
            items = data.setdefault("items", [])
            wrapper = data
        else:
            items = data
            wrapper = None

        item_id = item.get(key)
        replaced = False
        for i, old in enumerate(items):
            if isinstance(old, dict) and old.get(key) == item_id:
                items[i] = item
                replaced = True
                break
        if not replaced:
            items.append(item)

        self.write_json(*parts, data=wrapper if wrapper is not None else items)

    def append_unique_list_item(self, *parts: str, item: dict, key: str = "id") -> bool:
        if self.id_exists(*parts, item_id=item.get(key), key=key):
            return False
        data = self.read_json(*parts, default=[])
        if not isinstance(data, list):
            data = []
        data.append(item)
        self.write_json(*parts, data=data)
        return True


def merge_templates(
    store: JsonStore,
    parts: list[str],
    defaults: list[dict],
    normalize_fn,
    corrupt_fn,
    skip_signatures: set | None = None,
) -> None:
    """Merge default templates into an existing JSON array, keeping user customizations.

    - Default entries whose id matches an existing entry overwrite it.
    - Existing entries with ids not in defaults are kept unless corrupt.
    - Entries matching skip_signatures (kind, title) are deduplicated.
    - Missing default entries are appended.
    """
    existing = store.ensure_json(*parts, default=defaults)
    if not isinstance(existing, list):
        existing = []

    defaults_by_id = {item["id"]: item for item in defaults}
    normalized: list[dict] = []
    seen: set[str] = set()
    for row in existing:
        if not isinstance(row, dict):
            continue
        item = normalize_fn(row)
        item_id = item.get("id", "")
        if item_id in defaults_by_id:
            normalized.append(dict(defaults_by_id[item_id]))
            seen.add(item_id)
        elif item_id and not corrupt_fn(item):
            if (
                skip_signatures
                and (item.get("kind"), item.get("title")) in skip_signatures
            ):
                continue
            normalized.append(item)
            seen.add(item_id)
    for item in defaults:
        if item["id"] not in seen:
            normalized.append(dict(item))

    if normalized != existing:
        store.write_json(*parts, data=normalized)
