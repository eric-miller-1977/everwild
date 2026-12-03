"""Black-box invariants that can be checked from a normal client snapshot."""
from __future__ import annotations

from typing import Any


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_state(state: dict[str, Any]) -> list[str]:
    """Return human-readable violations; never assumes access to hidden server data."""
    violations: list[str] = []
    if not isinstance(state, dict) or state.get("t") != "state":
        return ["state: expected a state packet"]

    me = state.get("me")
    level = state.get("level")
    view = state.get("view")
    if not isinstance(me, dict):
        return ["state.me: missing player snapshot"]
    if not isinstance(level, dict):
        return ["state.level: missing level metadata"]
    if not isinstance(view, dict):
        return ["state.view: missing map view"]

    width, height = level.get("w"), level.get("h")
    if not (_is_int(width) and width > 0):
        violations.append("level.w: must be a positive integer")
    if not (_is_int(height) and height > 0):
        violations.append("level.h: must be a positive integer")

    x, y = me.get("x"), me.get("y")
    if not _is_int(x):
        violations.append("me.x: must be an integer")
    elif _is_int(width) and width > 0 and not 0 <= x < width:
        violations.append(f"me.x: {x} is outside level width {width}")
    if not _is_int(y):
        violations.append("me.y: must be an integer")
    elif _is_int(height) and height > 0 and not 0 <= y < height:
        violations.append(f"me.y: {y} is outside level height {height}")

    hp, maxhp = me.get("hp"), me.get("maxhp")
    if not _is_int(maxhp) or maxhp <= 0:
        violations.append("me.maxhp: must be a positive integer")
    if not _is_int(hp):
        violations.append("me.hp: must be an integer")
    elif _is_int(maxhp) and maxhp > 0 and not 0 <= hp <= maxhp:
        violations.append(f"me.hp: {hp} is outside 0..{maxhp}")

    gold = me.get("gold")
    if not _is_int(gold) or gold < 0:
        violations.append("me.gold: must be a non-negative integer")

    inventory = me.get("inventory")
    if not isinstance(inventory, list):
        violations.append("me.inventory: must be a list")
    else:
        for index, row in enumerate(inventory):
            if (
                not isinstance(row, (list, tuple))
                or len(row) != 2
                or not isinstance(row[0], str)
                or not _is_int(row[1])
                or row[1] <= 0
            ):
                violations.append(
                    f"me.inventory[{index}]: expected [item_id, positive_count]"
                )

    rows = view.get("rows")
    x0, y0 = view.get("x0"), view.get("y0")
    if not isinstance(rows, list) or not all(isinstance(row, str) for row in rows):
        violations.append("view.rows: expected a list of strings")
    elif _is_int(x0) and _is_int(y0):
        for row_index, row in enumerate(rows):
            if _is_int(width) and (x0 < 0 or x0 + len(row) > width):
                violations.append(f"view.rows[{row_index}]: horizontal range is outside level")
                break
            world_y = y0 + row_index
            if _is_int(height) and not 0 <= world_y < height:
                violations.append(f"view.rows[{row_index}]: vertical range is outside level")
                break
    else:
        violations.append("view.x0/view.y0: expected integer coordinates")

    for collection_name in ("entities", "players"):
        collection = state.get(collection_name, [])
        if not isinstance(collection, list):
            violations.append(f"{collection_name}: expected a list")
            continue
        for index, entity in enumerate(collection):
            if not isinstance(entity, dict):
                violations.append(f"{collection_name}[{index}]: expected an object")
                continue
            ex, ey = entity.get("x"), entity.get("y")
            if not _is_int(ex) or not _is_int(ey):
                violations.append(f"{collection_name}[{index}]: coordinates must be integers")
            elif (
                _is_int(width) and _is_int(height)
                and not (0 <= ex < width and 0 <= ey < height)
            ):
                violations.append(f"{collection_name}[{index}]: position is outside level")

            if collection_name == "entities":
                entity_hp = entity.get("hp")
                entity_maxhp = entity.get("maxhp")
                if (
                    not _is_int(entity_hp)
                    or not _is_int(entity_maxhp)
                    or entity_maxhp <= 0
                    or not 0 < entity_hp <= entity_maxhp
                ):
                    violations.append(f"entities[{index}]: invalid HP range")

    return violations
