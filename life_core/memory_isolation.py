PHROLOVA_PRIVATE_KINDS = frozenset({"dream_residue", "diary_seed", "private_thought"})

PRIVATE_SENSITIVITY = frozenset({"private", "secret", "unsafe"})


def is_phrolova_private(entry: dict) -> bool:
    """Check whether a RAG entry is Phrolova's private memory.

    An entry is considered private when any of the following match:
    - The ``kind`` field is in ``PHROLOVA_PRIVATE_KINDS``.
    - The ``sensitivity`` field is in ``PRIVATE_SENSITIVITY``.
    - The ``tags`` list contains any value in ``PRIVATE_SENSITIVITY``.

    Args:
        entry: A dict representing a RAG entry. Expected keys include
            ``kind`` (str), ``sensitivity`` (str | None), and ``tags``
            (list[str] | None).

    Returns:
        True if the entry should be treated as private.
    """
    kind = entry.get("kind") if isinstance(entry, dict) else None
    if isinstance(kind, str) and kind in PHROLOVA_PRIVATE_KINDS:
        return True

    sensitivity = entry.get("sensitivity") if isinstance(entry, dict) else None
    if isinstance(sensitivity, str) and sensitivity in PRIVATE_SENSITIVITY:
        return True

    tags = entry.get("tags") if isinstance(entry, dict) else None
    if isinstance(tags, list):
        for tag in tags:
            if isinstance(tag, str) and tag in PRIVATE_SENSITIVITY:
                return True

    return False


def should_write_to_npc(
    event: dict,
    npc_id: str,
    npc_activity_areas: list[str],
    npc_current_grid: tuple | None = None,
    npc_relationships: dict | None = None,
) -> bool:
    """Decide whether a world event should be mirrored into an NPC scope.

    Rules are evaluated in order (first match short-circuits):

    0. **Privacy guard** — if ``is_phrolova_private(event)`` returns True
       the function immediately returns False. Private events never leak
       into any NPC scope.

    1. **Direct involvement** — if the ``entities`` list in *event*
       contains *npc_id*, the event visibly involves this NPC.

    2. **Activity-area match** — if *event* carries a ``location`` or
       ``location_id`` string that appears in *npc_activity_areas*, the
       event happens in a place the NPC frequents.

    3. **Grid proximity** — if *event* contains a ``grid`` tuple and
       *npc_current_grid* is provided, the event is mirrored when the
       Manhattan distance between the two grids is ≤ 1 (same cell or
       direct neighbour).

    Args:
        event: A dict describing the world event. May include keys such
            as ``entities``, ``location`` / ``location_id``, and
            ``grid``.
        npc_id: The NPC identifier to test against.
        npc_activity_areas: List of location strings the NPC frequents.
        npc_current_grid: The NPC's current (x, y) grid position, or
            None when not available.
        npc_relationships: Reserved for future relationship-based
            filtering; currently unused.

    Returns:
        True if the event should be written into the NPC's memory scope.
    """
    if not isinstance(event, dict):
        return False

    # Rule 0
    if is_phrolova_private(event):
        return False

    # Rule 1
    entities = event.get("entities")
    if isinstance(entities, list):
        for entity in entities:
            if isinstance(entity, dict) and entity.get("id") == npc_id:
                return True
            if entity == npc_id:
                return True

    # Rule 2
    location = event.get("location") or event.get("location_id")
    if isinstance(location, str) and location in npc_activity_areas:
        return True

    # Rule 3
    event_grid = event.get("grid")
    if isinstance(event_grid, str):
        try:
            event_grid = tuple(int(x) for x in event_grid.split(","))
        except (ValueError, AttributeError):
            event_grid = None
    if isinstance(npc_current_grid, str):
        try:
            npc_current_grid = tuple(int(x) for x in npc_current_grid.split(","))
        except (ValueError, AttributeError):
            npc_current_grid = None
    if isinstance(event_grid, (list, tuple)) and len(event_grid) == 2 and npc_current_grid is not None:
        if isinstance(npc_current_grid, (list, tuple)) and len(npc_current_grid) == 2:
            dx = abs(npc_current_grid[0] - event_grid[0])
            dy = abs(npc_current_grid[1] - event_grid[1])
            if dx + dy <= 1:
                return True

    return False
