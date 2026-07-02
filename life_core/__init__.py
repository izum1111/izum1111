"""
v3 life simulation core for phrolova_life_sim.

The package is intentionally independent from AstrBot.  Managers in this
package read and write local JSON state, then higher layers decide how to
inject the resulting snapshots into diary generation or chat prompts.
"""

from .models import (
    Asset,
    Consequence,
    CurrentSnapshot,
    Goal,
    LedgerEntry,
    LifeSnapshot,
    MoodState,
    NPC,
    Opportunity,
    TimelineBlock,
    WorldState,
)
from .affect import AffectManager
from .storage import JsonStore
from .system import LifeCoreSystem

__all__ = [
    "AffectManager",
    "Asset",
    "Consequence",
    "CurrentSnapshot",
    "Goal",
    "JsonStore",
    "LedgerEntry",
    "LifeCoreSystem",
    "LifeSnapshot",
    "MoodState",
    "NPC",
    "Opportunity",
    "TimelineBlock",
    "WorldState",
]
