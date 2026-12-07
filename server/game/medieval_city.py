"""Medieval character pass for Esterholm.

Adds towers, a gatehouse, a church with a processional road, fenced kitchen
gardens and rule-based street props on top of the existing city generator.
Only existing tile types are used and no RNG is consumed, so output is
deterministic for a given base city.
"""
from __future__ import annotations

from config import (
    DIRT, FARMLAND, FENCE, FENCE_GATE, GRASS, HOUSE, ROAD, TREE, WALKABLE,
)

STREET_LINES = (36, 80, 124, 168, 212)
TOWER_SIZE = 3
MID_TOWER_CENTERS = (58, 102, 146, 190)
CHURCH_X, CHURCH_Y, CHURCH_W, CHURCH_H = 108, 10, 11, 10
PROCESSION_END_Y = 35
OPEN_TILES = (ROAD, DIRT, GRASS)

TEMPLE_ROOM_LAYOUTS = (
    (("bench", True), ("bench", True), ("bench", True), ("bench", True),
     ("bench", True), ("bench", True), ("bookcase", True), ("rug", False)),
)


def _fill(grid, x0, y0, x1, y1, tile):
    height, width = len(grid), len(grid[0])
    for y in range(max(0, y0), min(height - 1, y1) + 1):
        for x in range(max(0, x0), min(width - 1, x1) + 1):
            grid[y][x] = tile


def add_wall_towers(grid, gate):
    """Solid 3x3 towers on the corners and between the street crossings."""
    height, width = len(grid), len(grid[0])
    size = TOWER_SIZE
    for x0 in (0, width - size):
        for y0 in (0, height - size):
            _fill(grid, x0, y0, x0 + size - 1, y0 + size - 1, HOUSE)
    gate_x, gate_y = gate
    for c in MID_TOWER_CENTERS:
        lo, hi = c - 1, c + 1
        _fill(grid, lo, 0, hi, size - 1, HOUSE)
        _fill(grid, lo, height - size, hi, height - 1, HOUSE)
        _fill(grid, 0, lo, size - 1, hi, HOUSE)
        if abs(c - gate_y) > 8:
            _fill(grid, width - size, lo, width - 1, hi, HOUSE)


def add_gatehouse(grid, gate):
    """Two towers flank the eastern gate; the five-wide approach stays open."""
    gate_x, gate_y = gate
    _fill(grid, gate_x - 2, gate_y - 6, gate_x, gate_y - 3, HOUSE)
    _fill(grid, gate_x - 2, gate_y + 3, gate_x, gate_y + 6, HOUSE)


def add_church(grid, building_records, city_building):
    """Church in the northern garden with a belfry, terrace and a road south."""
    record = city_building(
        grid, CHURCH_X, CHURCH_Y, CHURCH_W, CHURCH_H, "south",
        building_records=building_records, building_type="temple",
    )
    if record is None:
        return None
    door_x, door_y = record["door"]
    _fill(grid, door_x - 1, record["y"] - 3, door_x + 1, record["y"] - 1, HOUSE)
    _fill(grid, door_x - 4, door_y + 1, door_x + 4, door_y + 3, ROAD)
    _fill(grid, door_x - 1, door_y + 1, door_x + 1, PROCESSION_END_Y, ROAD)
    for ty in (door_y + 6, door_y + 9, door_y + 12):
        for tx in (door_x - 3, door_x + 3):
            if grid[ty][tx] == GRASS:
                grid[ty][tx] = TREE
    record["object_id"] = "church"
    record["landmark"] = "church"
    record["props"] = (
        ("well", door_x - 3, door_y + 2), ("bench", door_x + 3, door_y + 2),
        ("lamp_post", door_x - 4, door_y + 1),
        ("lamp_post", door_x + 4, door_y + 1),
    )
    return record


def _cells(record):
    return {
        (x, y)
        for y in range(record["y"], record["y"] + record["height"])
        for x in range(record["x"], record["x"] + record["width"])
    }


def add_kitchen_gardens(grid, building_records):
    """Fenced vegetable plots in courtyards, clear of buildings and paths."""
    blocks = {}
    for record in building_records:
        if record.get("block_id") is not None and record.get("district") != "civic":
            blocks.setdefault(record["block_id"], []).append(record)
    made = 0
    for block_id in sorted(blocks):
        records = blocks[block_id]
        x0, y0, x1, y1 = records[0]["block_bounds"]
        keep_clear = set()
        for record in records:
            keep_clear |= _cells(record)
            keep_clear |= set(record.get("street_path", ()))
        halo = {
            (x + dx, y + dy) for x, y in keep_clear
            for dx in range(-2, 3) for dy in range(-2, 3)
        }
        want = 2 if records[0]["district"] in ("poor", "artisan", "mixed") else 1
        spots = [
            (x, y)
            for y in range(y0 + 3, y1 - 6) for x in range(x0 + 3, x1 - 7)
            if all(
                grid[yy][xx] == GRASS and (xx, yy) not in halo
                for yy in range(y - 1, y + 5) for xx in range(x - 1, x + 6)
            )
        ]
        spots.sort(key=lambda p: ((p[0] * 17 + p[1] * 31) % 97, p[1], p[0]))
        chosen = []
        for x, y in spots:
            if all(max(abs(x - a), abs(y - b)) >= 8 for a, b in chosen):
                chosen.append((x, y))
                if len(chosen) >= want:
                    break
        for x, y in chosen:
            _fill(grid, x, y, x + 4, y + 3, FENCE)
            _fill(grid, x + 1, y + 1, x + 3, y + 2, FARMLAND)
            grid[y + 3][x + 2] = FENCE_GATE
            made += 1
    return made


def _outside(record, offset):
    door_x, door_y = record["door"]
    step = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
    dx, dy = step[record["door_side"]]
    px, py = -dy, dx
    return (door_x + dx + px * offset, door_y + dy + py * offset)


DOOR_PROPS = {
    "tavern": (("barrel", -2), ("bench", 2)),
    "forge": (("woodpile", -2), ("cart", 2)),
    "town_hall": (("lamp_post", -3), ("lamp_post", 3)),
    "barracks": (("crate", -2), ("barrel", 2)),
}


def place_medieval_props(level, gate, spacing=14):
    """Lamps along streets, door-side props for landmarks, gate clutter."""
    grid = level.grid
    height, width = len(grid), len(grid[0])
    used = {
        (item["x"], item["y"]) for item in level.city_furniture
        if isinstance(item.get("x"), int) and isinstance(item.get("y"), int)
    }
    used.update((e.x, e.y) for e in level.entities if e.hp > 0)
    placed = 0

    def put(kind, x, y, district):
        nonlocal placed
        if not (1 <= x < width - 1 and 1 <= y < height - 1):
            return False
        if (x, y) in used or grid[y][x] not in OPEN_TILES:
            return False
        level.city_furniture.append({
            "type": kind, "x": x, "y": y, "building_id": None, "room_id": -1,
            "blocking": False, "outdoor": True, "district": district,
            "medieval": True,
        })
        used.add((x, y))
        placed += 1
        return True

    def road_side(x, y):
        return any(
            grid[y + dy][x + dx] == ROAD
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        )

    for line in STREET_LINES:
        for index, pos in enumerate(range(10, width - 10, spacing)):
            sides = (-1, 1) if index % 2 == 0 else (1, -1)
            for side in sides[:1]:
                for shift in (2, 3):
                    y = line + side * shift
                    if grid[y][pos] == DIRT and road_side(pos, y):
                        put("lamp_post", pos, y, "street")
                        break
                for shift in (2, 3):
                    x = line + side * shift
                    if grid[pos][x] == DIRT and road_side(x, pos):
                        put("lamp_post", x, pos, "street")
                        break

    for record in level.city_buildings:
        for kind, x, y in record.get("props", ()):
            put(kind, x, y, "civic")
        for kind, offset in DOOR_PROPS.get(record.get("object_id"), ()):
            x, y = _outside(record, offset)
            put(kind, x, y, "civic")

    gate_x, gate_y = gate
    for kind, dx, dy in (
        ("lamp_post", -2, -2), ("lamp_post", -2, 2), ("notice_board", -4, 2),
        ("crate", -5, -2), ("barrel", -6, -2), ("cart", -7, 2),
    ):
        put(kind, gate_x + dx, gate_y + dy, "gate")
    return placed
