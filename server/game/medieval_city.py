"""Deterministic architectural pass for Esterholm."""

from __future__ import annotations

from collections import deque

from capital_layout import CORE_ORIGIN
from config import (
    CITY_TOWER, CITY_WALL, DIRT, FARMLAND, FENCE, FENCE_GATE, GRASS,
    HOUSE, ROAD, TREE, WALKABLE, WATER, WORLD_H, WORLD_W,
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

DOOR_PROPS = {
    "tavern": (("barrel", -2), ("bench", 2)),
    "forge": (("woodpile", -2), ("cart", 2)),
    "town_hall": (("lamp_post", -3), ("lamp_post", 3)),
    "barracks": (("crate", -2), ("barrel", 2)),
    "guild_merchants": (("barrel", -2), ("notice_board", 2)),
    "guild_craftsmen": (("woodpile", -2), ("cart", 2)),
    "guild_scribes": (("bench", -2), ("notice_board", 2)),
}


def _fill(grid, x0, y0, x1, y1, tile):
    height, width = len(grid), len(grid[0])
    for y in range(max(0, y0), min(height - 1, y1) + 1):
        for x in range(max(0, x0), min(width - 1, x1) + 1):
            grid[y][x] = tile


def _tower_block(grid, x0, y0, x1, y1):
    """Create a stone tower footprint with a clearly marked central keep tile."""
    _fill(grid, x0, y0, x1, y1, CITY_WALL)
    center_x = (x0 + x1) // 2
    center_y = (y0 + y1) // 2
    grid[center_y][center_x] = CITY_TOWER


def add_wall_towers(grid, gate):
    """Place corner and intermediate towers without narrowing the eastern gate."""
    height, width = len(grid), len(grid[0])
    for x0 in (0, width - TOWER_SIZE):
        for y0 in (0, height - TOWER_SIZE):
            _tower_block(
                grid, x0, y0, x0 + TOWER_SIZE - 1,
                y0 + TOWER_SIZE - 1,
            )

    _gate_x, gate_y = gate
    for center in MID_TOWER_CENTERS:
        lo, hi = center - 1, center + 1
        _tower_block(grid, lo, 0, hi, TOWER_SIZE - 1)
        _tower_block(grid, lo, height - TOWER_SIZE, hi, height - 1)
        _tower_block(grid, 0, lo, TOWER_SIZE - 1, hi)
        if abs(center - gate_y) > 8:
            _tower_block(grid, width - TOWER_SIZE, lo, width - 1, hi)


def add_gatehouse(grid, gate):
    """Two gate towers flank the eastern road, leaving its approach open."""
    gate_x, gate_y = gate
    _tower_block(grid, gate_x - 2, gate_y - 6, gate_x, gate_y - 3)
    _tower_block(grid, gate_x - 2, gate_y + 3, gate_x, gate_y + 6)


def add_block_alleys(grid, building_records):
    """Carve deterministic bent one-cell lanes and short dead-end service spurs."""
    blocks = {}
    for record in building_records:
        block_id = record.get("block_id")
        if block_id is not None:
            blocks.setdefault(block_id, []).append(record)

    for block_id in sorted(blocks):
        records = blocks[block_id]
        x0, y0, x1, y1 = records[0]["block_bounds"]
        row, column = block_id
        if (row + column) % 2:
            continue

        building_cells = {
            (x, y)
            for record in records
            for y in range(record["y"], record["y"] + record["height"])
            for x in range(record["x"], record["x"] + record["width"])
        }
        center_x, center_y = (x0 + x1) // 2, (y0 + y1) // 2
        court = {
            (x, y)
            for y in range(center_y - 1, center_y + 2)
            for x in range(center_x - 2, center_x + 3)
        } - building_cells

        side = (row + 2 * column) % 4
        if side == 0:
            start = (x0, center_y - 2)
        elif side == 1:
            start = (center_x + 2, y0)
        elif side == 2:
            start = (x1, center_y + 2)
        else:
            start = (center_x - 2, y1)

        if (
            start in building_cells
            or grid[start[1]][start[0]] not in (ROAD, DIRT, GRASS)
        ):
            starts = (
                [(x0, y) for y in range(y0 + 2, y1 - 1)]
                if side == 0 else
                [(x, y0) for x in range(x0 + 2, x1 - 1)]
                if side == 1 else
                [(x1, y) for y in range(y0 + 2, y1 - 1)]
                if side == 2 else
                [(x, y1) for x in range(x0 + 2, x1 - 1)]
            )
            starts = [
                cell for cell in starts
                if cell not in building_cells
                and grid[cell[1]][cell[0]] in (ROAD, DIRT, GRASS)
            ]
            if not starts:
                continue
            start = min(starts, key=lambda cell: (
                abs(cell[0] - center_x) + abs(cell[1] - center_y),
                cell[1], cell[0],
            ))

        queue = deque([start])
        parent = {start: None}
        goal = None
        directions = (
            ((1, 0), (0, 1), (-1, 0), (0, -1))
            if (row + column) % 4 in (0, 1)
            else ((0, -1), (-1, 0), (0, 1), (1, 0))
        )
        while queue:
            current = queue.popleft()
            if current in court:
                goal = current
                break
            for dx, dy in directions:
                nxt = (current[0] + dx, current[1] + dy)
                nx, ny = nxt
                if nxt in parent or not (x0 <= nx <= x1 and y0 <= ny <= y1):
                    continue
                if nxt in building_cells or grid[ny][nx] not in (ROAD, DIRT, GRASS):
                    continue
                parent[nxt] = current
                queue.append(nxt)

        if goal is None:
            continue
        path = []
        cell = goal
        while cell is not None:
            path.append(cell)
            cell = parent[cell]
        path.reverse()
        for x, y in path:
            if x not in (x0, x1) and y not in (y0, y1):
                grid[y][x] = DIRT

        if len(path) >= 5:
            px, py = path[len(path) // 2]
            perpendicular = (
                ((0, 1), (0, -1))
                if side in (0, 2) else ((1, 0), (-1, 0))
            )
            spur = None
            for dx, dy in perpendicular:
                candidate = [
                    (px + dx * step, py + dy * step)
                    for step in (1, 2, 3)
                ]
                if all(
                    x0 < x < x1 and y0 < y < y1
                    and (x, y) not in building_cells
                    and grid[y][x] in (GRASS, DIRT)
                    for x, y in candidate
                ):
                    spur = candidate
                    break
            if spur:
                for x, y in spur:
                    grid[y][x] = DIRT


def add_church(grid, building_records, city_building):
    """Build the northern church, its terrace and a tree-lined processional way."""
    record = city_building(
        grid, CHURCH_X, CHURCH_Y, CHURCH_W, CHURCH_H, "south",
        building_records=building_records, building_type="temple",
    )
    if record is None:
        return None

    door_x, door_y = record["door"]
    _fill(grid, door_x - 1, record["y"] - 3, door_x + 1, record["y"] - 1, HOUSE)
    _fill(grid, door_x - 4, door_y + 1, door_x + 4, door_y + 3, ROAD)
    _fill(grid, door_x - 1, door_y + 1, door_x + 1, 35, ROAD)
    for tree_y in (door_y + 6, door_y + 9, door_y + 12):
        for tree_x in (door_x - 3, door_x + 3):
            if 0 <= tree_y < len(grid) and 0 <= tree_x < len(grid[0]):
                if grid[tree_y][tree_x] == GRASS:
                    grid[tree_y][tree_x] = TREE

    record["object_id"] = "church"
    record["landmark"] = "church"
    record["props"] = (
        ("well", door_x - 3, door_y + 2),
        ("bench", door_x + 3, door_y + 2),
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
    """Place fenced garden plots in courtyards, clear of houses and door routes."""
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
            (x + dx, y + dy)
            for x, y in keep_clear
            for dx in range(-2, 3)
            for dy in range(-2, 3)
        }
        want = 2 if records[0]["district"] in ("poor", "artisan", "mixed") else 1
        spots = [
            (x, y)
            for y in range(y0 + 3, y1 - 6)
            for x in range(x0 + 3, x1 - 7)
            if all(
                grid[yy][xx] == GRASS and (xx, yy) not in halo
                for yy in range(y - 1, y + 5)
                for xx in range(x - 1, x + 6)
            )
        ]
        spots.sort(key=lambda point: (
            (point[0] * 17 + point[1] * 31) % 97, point[1], point[0],
        ))
        chosen = []
        for x, y in spots:
            if all(max(abs(x - ax), abs(y - ay)) >= 8 for ax, ay in chosen):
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
    step = {
        "north": (0, -1), "south": (0, 1),
        "east": (1, 0), "west": (-1, 0),
    }
    dx, dy = step[record["door_side"]]
    px, py = -dy, dx
    return door_x + dx + px * offset, door_y + dy + py * offset


def _put(level, used, kind, x, y, district, allowed_tiles=OPEN_TILES):
    grid = level.grid
    height, width = len(grid), len(grid[0])
    if not (1 <= x < width - 1 and 1 <= y < height - 1):
        return False
    if (x, y) in used or grid[y][x] not in allowed_tiles:
        return False
    level.city_furniture.append({
        "type": kind, "x": x, "y": y, "building_id": None, "room_id": -1,
        "blocking": False, "outdoor": True, "district": district,
        "medieval": True,
    })
    used.add((x, y))
    return True


def _put_near(level, used, kind, anchor, district, allowed_tiles, radius=7):
    ax, ay = anchor
    candidates = [
        (x, y)
        for y in range(max(1, ay - radius), min(len(level.grid) - 1, ay + radius + 1))
        for x in range(max(1, ax - radius), min(len(level.grid[0]) - 1, ax + radius + 1))
        if (x, y) not in used and level.grid[y][x] in allowed_tiles
    ]
    candidates.sort(key=lambda cell: (
        abs(cell[0] - ax) + abs(cell[1] - ay),
        max(abs(cell[0] - ax), abs(cell[1] - ay)),
        cell[1], cell[0],
    ))
    for x, y in candidates:
        if _put(level, used, kind, x, y, district, allowed_tiles):
            return True
    return False


def _add_river_bridge(level, used):
    """Find a vacant green strip, paint a short winding stream and bridge it."""
    grid = level.grid
    height, width = len(grid), len(grid[0])
    buildings = set()
    paths = set()
    for record in level.city_buildings:
        buildings |= _cells(record)
        paths |= set(record.get("street_path", ()))

    # Precompute exclusion halos once. Testing each candidate against every
    # building/path cell made generation unnecessarily expensive.
    building_halo = {
        (x + dx, y + dy)
        for x, y in buildings
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
    }
    path_halo = {
        (x + dx, y + dy)
        for x, y in paths
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
    }
    offsets = (0, 0, 0, 1, 1, 1, 0, 0, 0)
    found = None

    # Prefer a southern yard; fall back to the rest of the city if necessary.
    for orientation in ("vertical", "horizontal"):
        for y in range(150, height - 17):
            for x in range(8, width - 17):
                if orientation == "vertical":
                    path = [(x + delta, y + index) for index, delta in enumerate(offsets)]
                    banks = (
                        [(px + 1, py) for px, py in path]
                        + [(px - 1, py) for px, py in path]
                    )
                else:
                    path = [(x + index, y + delta) for index, delta in enumerate(offsets)]
                    banks = (
                        [(px, py + 1) for px, py in path]
                        + [(px, py - 1) for px, py in path]
                    )
                if any(
                    grid[py][px] != GRASS
                    or (px, py) in used
                    or (px, py) in building_halo
                    or (px, py) in path_halo
                    for px, py in path
                ):
                    continue
                found = (path, banks)
                break
            if found:
                break
        if found:
            break

    if not found:
        # A small green strip may be absent in unusually dense layouts.
        # Do not damage a house or its path just to force a water feature.
        return False

    path, banks = found
    middle = len(path) // 2
    bridge_x, bridge_y = path[middle]
    for index, (x, y) in enumerate(path):
        grid[y][x] = ROAD if index == middle else WATER
    for x, y in banks:
        if grid[y][x] == GRASS:
            grid[y][x] = DIRT
    _put(level, used, "bridge", bridge_x, bridge_y, "river", (ROAD,))
    return True

def _place_gate_guards(level, gate):
    guards = [
        entity for entity in level.entities
        if entity.hp > 0 and entity.profession == "city_gate_guard"
    ]
    if len(guards) < 2:
        return

    guard_set = set(guards)
    occupied = {
        (entity.x, entity.y)
        for entity in level.entities
        if entity.hp > 0 and entity not in guard_set
    }
    gate_x, gate_y = gate
    targets = ((gate_x - 5, gate_y - 2), (gate_x - 5, gate_y + 2))
    for guard, target in zip(guards[:2], targets):
        tx, ty = target
        candidates = [
            (x, y)
            for y in range(max(1, ty - 3), min(len(level.grid) - 1, ty + 4))
            for x in range(max(1, tx - 3), min(len(level.grid[0]) - 1, tx + 4))
            if level.grid[y][x] == ROAD and (x, y) not in occupied
        ]
        if not candidates:
            continue
        x, y = min(candidates, key=lambda cell: (
            abs(cell[0] - tx) + abs(cell[1] - ty), cell[1], cell[0],
        ))
        guard.x, guard.y = x, y
        guard.home_pos = guard.work_pos = guard.schedule_target = (x, y)
        patrol = [
            cell for cell in (
                (x, y), (x - 1, y), (x + 1, y),
                (x, y - 1), (x, y + 1),
            )
            if 1 <= cell[0] < len(level.grid[0]) - 1
            and 1 <= cell[1] < len(level.grid) - 1
            and level.grid[cell[1]][cell[0]] == ROAD
            and (cell == (x, y) or cell not in occupied)
        ]
        guard.patrol_route = patrol[:4] or [(x, y)]
        occupied.add((x, y))


def place_medieval_props(level, gate, spacing=14):
    """Place street lamps, guild/landmark props and courtyard details by rules."""
    grid = level.grid
    height, width = len(grid), len(grid[0])
    used = {
        (item["x"], item["y"])
        for item in level.city_furniture
        if isinstance(item.get("x"), int) and isinstance(item.get("y"), int)
    }
    used.update((entity.x, entity.y) for entity in level.entities if entity.hp > 0)

    for record in level.city_buildings:
        for kind, x, y in record.get("props", ()):
            _put(level, used, kind, x, y, "civic")
        for kind, offset in DOOR_PROPS.get(record.get("object_id"), ()):
            x, y = _outside(record, offset)
            _put(level, used, kind, x, y, "civic")

    def road_side(x, y):
        return any(
            grid[y + dy][x + dx] == ROAD
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        )

    for line in STREET_LINES:
        for index, pos in enumerate(range(10, width - 10, spacing)):
            side = -1 if index % 2 == 0 else 1
            for shift in (2, 3):
                y = line + side * shift
                if grid[y][pos] == DIRT and road_side(pos, y):
                    _put(level, used, "lamp_post", pos, y, "street")
                    break
            for shift in (2, 3):
                x = line + side * shift
                if grid[pos][x] == DIRT and road_side(x, pos):
                    _put(level, used, "lamp_post", x, pos, "street")
                    break

    palettes = {
        "poor": ("barrel", "crate", "woodpile", "notice_board"),
        "artisan": ("cart", "woodpile", "barrel", "crate", "bench"),
        "wealthy": ("lamp_post", "flower_bed", "bench", "plant"),
        "residential": ("well", "flower_bed", "bench", "plant"),
        "mixed": ("notice_board", "barrel", "bench", "plant"),
        "civic": ("lamp_post", "flower_bed", "bench", "notice_board"),
    }
    groups = {}
    for record in level.city_buildings:
        block_id = record.get("block_id")
        if block_id is not None:
            groups.setdefault(block_id, []).append(record)

    for block_id in sorted(groups):
        records = groups[block_id]
        x0, y0, x1, y1 = records[0]["block_bounds"]
        district = records[0].get("district", "mixed")
        building_cells = {
            (x, y)
            for record in records
            for y in range(record["y"], record["y"] + record["height"])
            for x in range(record["x"], record["x"] + record["width"])
        }
        path_cells = {
            cell for record in records for cell in record.get("street_path", ())
        }
        candidates = [
            (x, y)
            for y in range(y0 + 1, y1)
            for x in range(x0 + 1, x1)
            if grid[y][x] in (GRASS, DIRT)
            and (x, y) not in building_cells
            and (x, y) not in path_cells
            and (x, y) not in used
        ]
        candidates.sort(key=lambda cell: (
            (cell[0] * 17 + cell[1] * 31) % 97,
            cell[1], cell[0],
        ))
        placed = []
        for kind in palettes.get(district, palettes["mixed"]):
            cell = next((
                candidate for candidate in candidates
                if all(
                    max(abs(candidate[0] - other[0]), abs(candidate[1] - other[1])) >= 4
                    for other in placed
                )
            ), None)
            if cell is None:
                continue
            if _put(level, used, kind, cell[0], cell[1], district, (GRASS, DIRT)):
                placed.append(cell)
            if len(placed) >= 3:
                break

    # Square landmarks and an industrial landmark give the districts clear anchors.
    _put_near(
        level, used, "market_cross",
        (CORE_ORIGIN.x + 30, CORE_ORIGIN.y + 22), "civic",
        (ROAD, GRASS), radius=5,
    )
    _put_near(
        level, used, "pillory",
        (CORE_ORIGIN.x + 38, CORE_ORIGIN.y + 37), "civic",
        (ROAD, GRASS), radius=7,
    )
    _put_near(
        level, used, "windmill",
        (WORLD_W - 42, WORLD_H - 15), "artisan",
        (GRASS,), radius=9,
    )

    _add_river_bridge(level, used)

    gate_x, gate_y = gate
    for kind, dx, dy in (
        ("lamp_post", -7, -2), ("lamp_post", -7, 2),
        ("notice_board", -6, 2), ("crate", -6, -2),
        ("barrel", -8, -2), ("cart", -8, 2),
    ):
        _put(level, used, kind, gate_x + dx, gate_y + dy, "gate")

    _place_gate_guards(level, gate)
