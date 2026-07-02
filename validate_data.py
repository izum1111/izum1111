"""
World data validation tool.

Usage: python validate_data.py

Checks:
- JSON/JSONL validity
- NPC name consistency across all files
- Diary chronological order and basic quality
- Template ID uniqueness
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent / "data" / "world"
DIARY_DIR = Path(__file__).resolve().parent / "data" / "diary"

errors: list[str] = []
warnings: list[str] = []

# 1. NPC name consistency
npcs_path = BASE / "npcs" / "npcs.json"
profiles_path = BASE / "npcs" / "profiles.json"
if npcs_path.exists() and profiles_path.exists():
    npcs = json.load(open(npcs_path, "r", encoding="utf-8"))
    profiles = json.load(open(profiles_path, "r", encoding="utf-8"))
    npc_names = {n["id"]: n["name"] for n in npcs if "id" in n}
    for nid, name in npc_names.items():
        if nid in profiles:
            pname = profiles[nid].get("name", "")
            if pname and name != pname:
                errors.append(
                    f"NPC name mismatch: {nid}: npcs.json={name} vs profiles.json={pname}"
                )

# 2. Template ID uniqueness across all template files
all_ids = Counter()
for sub in ("events", "work", "goals"):
    tpath = BASE / sub / "templates.json"
    if tpath.exists():
        templates = json.load(open(tpath, "r", encoding="utf-8"))
        for t in templates:
            all_ids[t.get("id", "MISSING_ID")] += 1

for tid, count in all_ids.items():
    if count > 1:
        errors.append(f"Duplicate template ID: {tid} (appears {count} times)")

# 3. Diary chronological order and empty content check
if DIARY_DIR.exists():
    diary_files = sorted([f for f in DIARY_DIR.iterdir() if f.suffix == ".json"])
    dates = []
    for df in diary_files:
        try:
            entry = json.load(open(df, "r", encoding="utf-8"))
            content = entry.get("content", "")
            if not content or len(content) < 50:
                warnings.append(f"Short diary entry: {df.name} ({len(content)} chars)")
            dates.append(entry.get("date", df.stem))
        except Exception as e:
            warnings.append(f"Diary parse error: {df.name}: {e}")

    for i in range(1, len(dates)):
        if dates[i] < dates[i - 1]:
            warnings.append(f"Diary out of order: {dates[i - 1]} -> {dates[i]}")

# 4. Check for corrupted NPC references in RAG entries
from .life_core.rag_store import RAGStore
from .life_core.storage import JsonStore

rag_store = RAGStore(JsonStore(BASE))
entries = rag_store.entries(scope=None)  # all scopes
npc_ids_in_use = set(npc_names.keys())
for entry in entries:
    refs = entry.refs or {}
    for ref_key, ref_val in refs.items():
        if isinstance(ref_val, str) and ref_val.startswith("npc_"):
            if ref_val not in npc_ids_in_use:
                warnings.append(
                    f"RAG entry references unknown NPC: {ref_val} in {entry.id}"
                )

print(f"\n=== Validation Results ===")
print(f"Errors:   {len(errors)}")
print(f"Warnings: {len(warnings)}")
if errors:
    print("\nErrors:")
    for e in errors:
        print(f"  [ERR] {e}")
if warnings:
    print("\nWarnings:")
    for w in warnings:
        print(f"  [WARN] {w}")
if not errors and not warnings:
    print("All clean!")

sys.exit(1 if errors else 0)
