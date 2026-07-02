"""Self-checks for scoped RAG isolation and local NPC visibility.

Run from the plugin root:

    python scripts/rag_self_test.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
PLUGINS_ROOT = PLUGIN_ROOT.parent
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))


def main() -> int:
    """Run scoped RAG smoke checks.

    Returns:
        Process exit code. ``0`` means all checks passed.
    """
    from phrolova_life_sim.life_core.grid_map import GridMapManager
    from phrolova_life_sim.life_core.rag_store import RAGStore
    from phrolova_life_sim.life_core.storage import JsonStore
    from phrolova_life_sim.life_core.world_tick import WorldTick

    with TemporaryDirectory(prefix="phrolova_rag_self_test_") as tmp:
        store = JsonStore(tmp)
        rag = RAGStore(store)
        grid = GridMapManager(store)
        grid.ensure_defaults()

        rag.add_entry(
            date="2026-07-02",
            kind="npc_story",
            title="Near NPC memory",
            text="Only the near NPC should see nearscopeunique.",
            tags=["npc"],
            refs={"npc_id": "npc_near", "grid": "3,1"},
            scope="npc:npc_near",
        )
        rag.add_entry(
            date="2026-07-02",
            kind="npc_story",
            title="Far NPC memory",
            text="Only the far NPC should see this.",
            tags=["npc"],
            refs={"npc_id": "npc_far", "grid": "5,5"},
            scope="npc:npc_far",
        )
        near_hits = rag.search("nearscopeunique", scope="npc:npc_near")
        far_hits = rag.search("nearscopeunique", scope="npc:npc_far")
        assert near_hits, "near NPC scope should find its own memory"
        assert not far_hits, "far NPC scope must not see near NPC memory"

        phrolova_area = set(grid.get_local_area_coords("3,0", size=2))
        assert phrolova_area == {
            "2,0",
            "2,1",
            "3,0",
            "3,1",
        }, "2x2 local area should match Phrolova default area"

        tick = WorldTick.__new__(WorldTick)
        tick.grid_map = grid
        tick.rag = rag
        tick.npcs = SimpleNamespace(
            npcs=lambda: [
                SimpleNamespace(
                    id="npc_near",
                    sub_type="important",
                    active=True,
                    current_grid="3,0",
                    home_grid="",
                ),
                SimpleNamespace(
                    id="npc_far",
                    sub_type="important",
                    active=True,
                    current_grid="5,5",
                    home_grid="",
                ),
            ]
        )
        mirrored = tick._mirror_world_entry_to_visible_npcs(
            date="2026-07-02",
            kind="location_change",
            title="Lane change",
            text="A local event happened in Nanxi Lane.",
            tags=["location"],
            refs={"location_id": "loc_nanxi_lane"},
            importance=0.5,
        )
        assert len(mirrored) == 1, "only the nearby NPC should receive the mirror row"
        near_local = rag.search("local event", scope="npc:npc_near")
        far_local = rag.search("local event", scope="npc:npc_far")
        assert near_local, "near NPC should receive local world memory"
        assert not far_local, "far NPC must not receive out-of-area world memory"

    print("RAG self-test passed: scoped memory, 2x2 area, local NPC mirror")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
