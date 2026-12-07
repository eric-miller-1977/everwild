"""Generation and routing for the arctic, desert, marsh and capital regions."""
import math
from heapq import heapify, heappop, heappush

from config import (
    DESERT_ROCK, DIRT, DOOR, DUNE, FARMLAND, FENCE, FENCE_GATE, FLOOR, FURNITURE,
    GRASS, HOUSE, CITY_WALL, CITY_TOWER, ICE, MUD, REGION_GATE,
    REEDS, ROAD, ROCK, SAND, SNOW, SNOW_TREE, SWAMP_TREE, SWAMP_WATER, TREE,
    SIGHT, WALKABLE, WATER, WORLD_H, WORLD_W, RNG,
)
from entities import Level, spawn
from mechanics import compute_visible
from village_constants import CITY_GUARD_PROFESSIONS
from capital_layout import (
    BUILDINGS as CORE_BUILDINGS, CAPITAL_START, CORE_BUILDING_CLEARANCE,
    CORE_ORIGIN, CORE_ROAD_CELLS, CORE_SIZE, MARKET_STALLS, PLAZA_NPC_CELLS,
    build_capital_core,
)
from city_life import prepare_city_life
from city_plan import (
    carve_link, carve_river_cells, core_bounds, free_ground, grow_blocks,
    grow_streets, paint_shoulders,
)
from medieval_city import (
    CHURCH_H, CHURCH_W, CHURCH_X, CHURCH_Y, TEMPLE_ROOM_LAYOUTS,
    add_block_alleys, add_church, add_gatehouse, add_kitchen_gardens,
    add_town_trees,
    add_wall_towers, place_medieval_props,
)


REGIONS = {
    "frostlands": {
        "name": "Северные пустоши",
        "ground": SNOW,
        "gate": (WORLD_W // 2, WORLD_H - 1),
        "entry": (WORLD_W // 2, WORLD_H - 2),
        "home_entry": (WORLD_W // 2, 1),
    },
    "desert": {
        "name": "Пылающие пески",
        "ground": SAND,
        "gate": (0, WORLD_H // 2),
        "entry": (1, WORLD_H // 2),
        "home_entry": (WORLD_W - 2, WORLD_H // 2),
    },
    "swamp": {
        "name": "Топкие болота",
        "ground": MUD,
        "gate": (WORLD_W // 2, 0),
        "entry": (WORLD_W // 2, 1),
        "home_entry": (WORLD_W // 2, WORLD_H - 2),
    },
    "capital": {
        "name": "Эстерхольм",
        "ground": GRASS,
        "gate": (WORLD_W - 1, WORLD_H // 2),
        "entry": (WORLD_W - 2, WORLD_H // 2),
        "home_entry": (1, WORLD_H // 2),
    },
}


def _ellipse(grid, cx, cy, rx, ry, tile):
    """Paint a soft-edged terrain patch without touching the map border."""
    for y in range(max(2, cy - ry), min(WORLD_H - 2, cy + ry + 1)):
        for x in range(max(2, cx - rx), min(WORLD_W - 2, cx + rx + 1)):
            if ((x - cx) / max(1, rx)) ** 2 + ((y - cy) / max(1, ry)) ** 2 <= 1:
                grid[y][x] = tile



def _city_building(grid, x, y, width, height, door_side="south",
                   building_records=None, building_type="residential"):
    """Lay out a city building and retain its entrance/interior metadata."""
    if width < 5 or height < 6:
        return None
    margin = CORE_BUILDING_CLEARANCE
    core_left = CORE_ORIGIN.x - margin
    core_top = CORE_ORIGIN.y - margin
    core_right = CORE_ORIGIN.x + CORE_SIZE - 1 + margin
    core_bottom = CORE_ORIGIN.y + CORE_SIZE - 1 + margin
    if (x <= core_right and x + width - 1 >= core_left
            and y <= core_bottom and y + height - 1 >= core_top):
        return None
    for py in range(y, y + height):
        for px in range(x, x + width):
            boundary = (px in (x, x + width - 1)
                        or py in (y, y + height - 1))
            grid[py][px] = HOUSE if boundary else FLOOR
    if door_side == "south":
        door_x, door_y = x + width // 2, y + height - 1
    elif door_side == "north":
        door_x, door_y = x + width // 2, y
    elif door_side == "east":
        door_x, door_y = x + width - 1, y + height // 2
    else:
        door_x, door_y = x, y + height // 2
    grid[door_y][door_x] = DOOR

    record = {
        "id": len(building_records) if building_records is not None else 0,
        "kind": building_type,
        "x": x, "y": y, "width": width, "height": height,
        "door": (door_x, door_y), "door_side": door_side,
        "home_cells": [],
    }
    if building_records is not None:
        building_records.append(record)
    return record



def _append_core_building_records(building_records):
    """Expose authored core buildings to the city-interior generator."""
    kinds = {
        "town_hall": "civic",
        "barracks": "barracks",
        "tavern": "tavern",
        "forge": "workshop",
    }
    for spec in CORE_BUILDINGS:
        x = CORE_ORIGIN.x + spec.bounds.left
        y = CORE_ORIGIN.y + spec.bounds.top
        width, height = spec.bounds.width, spec.bounds.height
        door_x = CORE_ORIGIN.x + spec.entrance_cell.x
        door_y = CORE_ORIGIN.y + spec.entrance_cell.y
        if door_y == y:
            door_side = "north"
        elif door_y == y + height - 1:
            door_side = "south"
        elif door_x == x:
            door_side = "west"
        else:
            door_side = "east"

        building_records.append({
            "id": len(building_records),
            "object_id": spec.object_id,
            "kind": kinds[spec.object_id],
            "x": x, "y": y, "width": width, "height": height,
            "door": (door_x, door_y),
            "door_side": door_side,
            "home_cells": [],
            "protected_cells": tuple(
                (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y)
                for cell in (spec.interact_npc_cell, spec.interaction_access_cell)
                if cell is not None
            ),
        })


def _add_interior_rooms(grid, building, entry):
    """Create connected, named room zones with internal door openings."""
    x, y = building["x"], building["y"]
    width, height = building["width"], building["height"]
    x1, x2 = x + 1, x + width - 2
    y1, y2 = y + 1, y + height - 2
    kind = building["kind"]
    object_id = building.get("object_id")
    three_room_kinds = {"residential", "civic", "barracks", "tavern"}
    # Compact 5×6–7×7 town houses keep two usable rooms; larger footprints
    # can support a third room without creating sliver corridors.
    make_three = (
        (kind in three_room_kinds and min(width, height) >= 8)
        or (kind == "workshop" and width >= 12 and height >= 12)
    )
    make_two = kind in {
        "residential", "shop", "workshop", "civic", "barracks", "tavern",
    }
    doors = []

    def paint_partition(axis, line, start, end, opening):
        for value in range(start, end + 1):
            cell = (line, value) if axis == "vertical" else (value, line)
            # Authored NPC and interaction cells are sacred: never turn them
            # into walls or door tiles. A protected opening remains walkable.
            if cell in set(building.get("protected_cells", ())):
                continue
            grid[cell[1]][cell[0]] = DOOR if value == opening else HOUSE
            if value == opening:
                doors.append(cell)

    if not make_two:
        rooms = [{
            "id": 0, "name": "Общее помещение",
            "bounds": (x1, y1, x2, y2), "access": entry,
        }]
    elif object_id == "town_hall":
        # Keep the clerk and the public interaction tile together in the
        # entrance-side reception instead of cutting them off with a wall.
        divider_y = y + height // 2
        divider_x = x + width // 2
        # The reception door is deliberately off the entrance axis.  The
        # archive/council opening is farther inside, creating a dog-leg rather
        # than a visually awkward straight chain of doorways.
        reception_door_x = max(x1 + 2, min(x2 - 2, entry[0] + 3))
        upper_door_y = max(y1 + 1, divider_y - 3)
        paint_partition("horizontal", divider_y, x1, x2, reception_door_x)
        paint_partition(
            "vertical", divider_x, y1, divider_y - 1, upper_door_y,
        )
        rooms = [
            {
                "id": 0, "name": "Приёмная",
                "bounds": (x1, divider_y + 1, x2, y2),
                "access": (reception_door_x, divider_y + 1),
            },
            {
                "id": 1, "name": "Зал совета",
                "bounds": (x1, y1, divider_x - 1, divider_y - 1),
                "access": (divider_x - 1, upper_door_y),
            },
            {
                "id": 2, "name": "Архив",
                "bounds": (divider_x + 1, y1, x2, divider_y - 1),
                "access": (divider_x + 1, upper_door_y),
            },
        ]
    elif object_id == "tavern":
        # The tavern keeper stays beside the north entrance; the bar and
        # kitchen occupy separate sides of the upper floor.
        divider_y = y + height // 2
        divider_x = x + width // 2 + 2
        # Guests enter the common room off-axis; the kitchen door is set
        # deeper along the partition so the openings do not form a doorway row.
        guest_door_x = max(x1 + 2, min(x2 - 2, entry[0] - 3))
        kitchen_door_y = max(y1 + 1, divider_y - 3)
        paint_partition("horizontal", divider_y, x1, x2, guest_door_x)
        paint_partition(
            "vertical", divider_x, y1, divider_y - 1, kitchen_door_y,
        )
        rooms = [
            {
                "id": 0, "name": "Общий зал",
                "bounds": (x1, y1, divider_x - 1, divider_y - 1),
                "access": (divider_x - 1, kitchen_door_y),
            },
            {
                "id": 1, "name": "Кухня",
                "bounds": (divider_x + 1, y1, x2, divider_y - 1),
                "access": (divider_x + 1, kitchen_door_y),
            },
            {
                "id": 2, "name": "Комнаты постояльцев",
                "bounds": (x1, divider_y + 1, x2, y2),
                "access": (guest_door_x, divider_y + 1),
            },
        ]
    elif building["door_side"] in ("north", "south") and width == 5 and make_two:
        # Very narrow five-cell houses use a front/back split. A lateral
        # internal doorway keeps it at least three steps from the street door
        # without placing a wall directly in the entrance cell.
        divider_y = y + height // 2
        internal_door_x = x + 1
        paint_partition(
            "horizontal", divider_y, x1, x2, internal_door_x,
        )
        if building["door_side"] == "north":
            rooms = [
                {
                    "id": 0, "name": "Передняя комната",
                    "bounds": (x1, y1, x2, divider_y - 1),
                    "access": entry,
                },
                {
                    "id": 1, "name": "Задняя комната",
                    "bounds": (x1, divider_y + 1, x2, y2),
                    "access": (internal_door_x, divider_y + 1),
                },
            ]
        else:
            rooms = [
                {
                    "id": 0, "name": "Передняя комната",
                    "bounds": (x1, divider_y + 1, x2, y2),
                    "access": entry,
                },
                {
                    "id": 1, "name": "Задняя комната",
                    "bounds": (x1, y1, x2, divider_y - 1),
                    "access": (internal_door_x, divider_y - 1),
                },
            ]
    elif building["door_side"] in ("north", "south"):
        # Bias the partition one tile off the exterior door's centerline.
        # The offset creates a small foyer turn before the first room.
        divider_x = x + max(2, width // 2 - 1)
        # Keep the first interior door one tile beyond the entrance tile;
        # the second opening is displaced both horizontally and vertically.
        main_door_y = (
            min(y2 - 1, entry[1] + 1)
            if building["door_side"] == "north"
            else max(y1 + 1, entry[1] - 1)
        )
        paint_partition("vertical", divider_x, y1, y2, main_door_y)
        left_access = (divider_x - 1, main_door_y)
        right_access = (divider_x + 1, main_door_y)
        if make_three:
            divider_y = y + height // 2
            second_door_x = min(x2 - 1, divider_x + 3)
            paint_partition(
                "horizontal", divider_y, divider_x + 1, x2,
                second_door_x,
            )
            rooms = [
                {
                    "id": 0,
                    "name": (
                        "Спальня" if kind == "residential" else
                        "Рабочий зал" if kind == "workshop" else
                        "Казарма" if kind == "barracks" else
                        "Основной зал"
                    ),
                    "bounds": (x1, y1, divider_x - 1, y2),
                    "access": left_access,
                },
                {
                    "id": 1,
                    "name": (
                        "Кухня" if kind == "residential" else
                        "Склад" if kind == "workshop" else
                        "Оружейная" if kind == "barracks" else
                        "Подсобное помещение"
                    ),
                    "bounds": (divider_x + 1, y1, x2, divider_y - 1),
                    "access": (second_door_x, divider_y - 1),
                },
                {
                    "id": 2,
                    "name": (
                        "Гостиная" if kind == "residential" else
                        "Отделка и сборка" if kind == "workshop" else
                        "Комната отдыха" if kind == "barracks" else
                        "Внутреннее помещение"
                    ),
                    "bounds": (divider_x + 1, divider_y + 1, x2, y2),
                    "access": (second_door_x, divider_y + 1),
                },
            ]
        else:
            rooms = [
                {
                    "id": 0, "name": "Торговый зал",
                    "bounds": (x1, y1, divider_x - 1, y2),
                    "access": left_access,
                },
                {
                    "id": 1, "name": "Подсобка",
                    "bounds": (divider_x + 1, y1, x2, y2),
                    "access": right_access,
                },
            ]
    else:
        divider_y = y + height // 2
        divider_x = x + width // 2
        # Put the entrance to the main hall opposite the side entrance, then
        # offset the lower-room door to force a visible turn through the hall.
        main_door_x = (
            max(x1, divider_x - 2)
            if building["door_side"] == "east"
            else min(x2, divider_x + 2)
        )
        paint_partition("horizontal", divider_y, x1, x2, main_door_x)
        top_access = (main_door_x, divider_y - 1)
        if make_three:
            second_door_y = min(y2 - 1, divider_y + 2)
            paint_partition(
                "vertical", divider_x, divider_y + 1, y2,
                second_door_y,
            )
            rooms = [
                {
                    "id": 0,
                    "name": (
                        "Главный зал" if kind != "workshop" else "Кузница"
                    ),
                    "bounds": (x1, y1, x2, divider_y - 1),
                    "access": top_access,
                },
                {
                    "id": 1,
                    "name": (
                        "Кабинет" if kind == "civic" else
                        "Мастерская" if kind == "workshop" else
                        "Помещение персонала"
                    ),
                    "bounds": (x1, divider_y + 1, divider_x - 1, y2),
                    "access": (divider_x - 1, second_door_y),
                },
                {
                    "id": 2,
                    "name": (
                        "Хранилище" if kind in {"civic", "workshop"} else
                        "Запасная комната"
                    ),
                    "bounds": (divider_x + 1, divider_y + 1, x2, y2),
                    "access": (divider_x + 1, second_door_y),
                },
            ]
        else:
            rooms = [
                {
                    "id": 0, "name": "Торговый зал",
                    "bounds": (x1, y1, x2, divider_y - 1),
                    "access": top_access,
                },
                {
                    "id": 1, "name": "Склад",
                    "bounds": (x1, divider_y + 1, x2, y2),
                    "access": (main_door_x, divider_y + 1),
                },
            ]

    building["rooms"] = rooms
    building["room_count"] = len(rooms)
    building["internal_doors"] = tuple(doors)
    building["walkable_room_access"] = tuple(
        room["access"] for room in rooms
    )

    # Reserve shortest floor corridors from the outer entrance to every room
    # so furnishing never seals a doorway or strands an NPC.
    walkways = set()
    for room in rooms:
        goal = room["access"]
        queue = [entry]
        parents = {entry: None}
        index = 0
        while index < len(queue) and goal not in parents:
            cx, cy = queue[index]
            index += 1
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nxt = (cx + dx, cy + dy)
                nx, ny = nxt
                if nxt in parents:
                    continue
                if not (x < nx < x + width - 1 and y < ny < y + height - 1):
                    continue
                if grid[ny][nx] not in (FLOOR, DOOR):
                    continue
                parents[nxt] = (cx, cy)
                queue.append(nxt)
        if goal not in parents:
            raise ValueError(
                f"Unreachable room {room['name']} in city building {building['id']}"
            )
        cell = goal
        while cell is not None:
            walkways.add(cell)
            cell = parents[cell]
    building["walkway_cells"] = tuple(walkways)


def _furnish_city_building(grid, building):
    """Furnish each room by purpose; keep doorways and a walking lane clear."""
    x, y = building["x"], building["y"]
    width, height = building["width"], building["height"]
    door_x, door_y = building["door"]
    side = building["door_side"]
    entry = {
        "south": (door_x, door_y - 1),
        "north": (door_x, door_y + 1),
        "east": (door_x - 1, door_y),
        "west": (door_x + 1, door_y),
    }[side]
    _add_interior_rooms(grid, building, entry)

    layouts = {
        "residential": (
            (("bed", True), ("bed", True), ("wardrobe", True),
             ("bookcase", True), ("rug", False)),
            (("hearth", True), ("counter", True), ("barrel", True),
             ("mat", False)),
            (("table", True), ("chair", True), ("plant", True),
             ("rug", False)),
        ),
        "shop": (
            (("counter", True), ("shelf", True), ("table", True),
             ("chair", True), ("rug", False)),
            (("bookcase", True), ("crate", True), ("barrel", True),
             ("shelf", True)),
        ),
        "workshop": (
            (("workbench", True), ("forge", True), ("bench", True),
             ("shelf", True), ("mat", False)),
            (("crate", True), ("barrel", True), ("bookcase", True),
             ("shelf", True)),
            (("table", True), ("chair", True), ("plant", True),
             ("rug", False)),
        ),
        "barracks": (
            (("bed", True), ("bed", True), ("bed", True),
             ("wardrobe", True), ("rug", False)),
            (("table", True), ("bench", True), ("chair", True),
             ("hearth", True), ("mat", False)),
            (("bookcase", True), ("shelf", True), ("crate", True),
             ("wardrobe", True)),
        ),
        "tavern": (
            (("table", True), ("chair", True), ("table", True),
             ("chair", True), ("rug", False)),
            (("hearth", True), ("counter", True), ("barrel", True),
             ("shelf", True), ("mat", False)),
            (("bed", True), ("bed", True), ("wardrobe", True),
             ("bookcase", True), ("rug", False)),
        ),
        "civic": (
            (("table", True), ("chair", True), ("bench", True),
             ("table", True), ("rug", False)),
            (("bookcase", True), ("bookcase", True), ("table", True),
             ("wardrobe", True), ("mat", False)),
            (("counter", True), ("table", True), ("chair", True),
             ("plant", True), ("rug", False)),
        ),
    }
    layouts["temple"] = TEMPLE_ROOM_LAYOUTS
    room_layouts = layouts.get(building["kind"], layouts["shop"])
    furniture = []
    protected = set(building.get("protected_cells", ()))

    for room in building.get("rooms", ()):
        room_id = room["id"]
        x1, y1, x2, y2 = room["bounds"]
        ax, ay = room["access"]
        candidates = [
            (fx, fy)
            for fy in range(y1, y2 + 1)
            for fx in range(x1, x2 + 1)
            if (fx, fy) not in protected
            and (fx, fy) != entry
            and (fx, fy) not in building.get("walkway_cells", ())
            and grid[fy][fx] == FLOOR
        ]
        if not candidates:
            # A one-tile-deep pantry leaves no floor outside the walking
            # lane; keep the doorway clear and furnish the rest of the room.
            candidates = [
                (fx, fy)
                for fy in range(y1, y2 + 1)
                for fx in range(x1, x2 + 1)
                if (fx, fy) != (ax, ay) and grid[fy][fx] == FLOOR
            ]
        # Put large furniture against the far wall, away from the room entrance.
        candidates.sort(
            key=lambda cell: (
                -abs(cell[0] - ax) - abs(cell[1] - ay),
                cell[1], cell[0],
            )
        )
        room_items = room_layouts[min(room_id, len(room_layouts) - 1)]
        blocking_limit = max(1, len(candidates) - 1)
        blocking_placed = 0

        for furniture_type, blocks_tile in room_items:
            if blocks_tile and blocking_placed >= blocking_limit:
                continue
            cell = next(
                (
                    candidate for candidate in candidates
                    if grid[candidate[1]][candidate[0]] == FLOOR
                    and not any(
                        item["x"] == candidate[0] and item["y"] == candidate[1]
                        for item in furniture
                    )
                ),
                None,
            )
            if cell is None:
                continue
            fx, fy = cell
            if blocks_tile:
                grid[fy][fx] = FURNITURE
                blocking_placed += 1
            furniture.append({
                "type": furniture_type, "x": fx, "y": fy,
                "building_id": building["id"],
                "room_id": room_id,
                "blocking": blocks_tile,
            })

    # Home cells are assigned only where the resident can actually walk.
    start_x, start_y = entry
    distances = {(start_x, start_y): 0}
    queue = [(start_x, start_y)]
    index = 0
    while index < len(queue):
        cx, cy = queue[index]
        index += 1
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            position = (nx, ny)
            if position in distances:
                continue
            if not (x < nx < x + width - 1 and y < ny < y + height - 1):
                continue
            if grid[ny][nx] not in (FLOOR, DOOR):
                continue
            distances[position] = distances[(cx, cy)] + 1
            queue.append(position)

    floor_cells = [
        cell for cell in distances
        if grid[cell[1]][cell[0]] == FLOOR
    ]
    building["home_cells"] = sorted(
        floor_cells, key=lambda cell: (-distances[cell], cell[1], cell[0]),
    )
    building["walkable_room_access"] = tuple(
        room["access"] for room in building.get("rooms", ())
    )
    return furniture


def _district_for_point(point, core):
    """Name a quarter by its ring and side around the market square.

    Medieval towns crowd their merchants and workshops close to the market
    and thin out into poorer, quieter lanes at the edge, so the districts
    radiate from the square instead of following a grid.
    """
    cx, cy = point
    core_cx = (core[0] + core[2]) / 2
    core_cy = (core[1] + core[3]) / 2
    dx, dy = cx - core_cx, cy - core_cy
    reach = max(abs(dx), abs(dy))
    if reach < 44:
        return "mixed"
    if reach < 66:
        return "wealthy"
    if reach < 96:
        return "artisan"
    return "residential" if dy < 0 else "poor"


FRONTAGE_STEP = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


def _consecutive(values):
    """Split a list of integers into runs of consecutive numbers."""
    ordered = sorted(values)
    runs = []
    current = []
    for value in ordered:
        if current and value != current[-1] + 1:
            runs.append(current)
            current = []
        current.append(value)
    if current:
        runs.append(current)
    return runs


def _frontage_runs(cells, streets):
    """Group the block cells that touch a street into facing runs."""
    runs = []
    for side, (dx, dy) in FRONTAGE_STEP.items():
        facing = [
            cell for cell in cells
            if (cell[0] + dx, cell[1] + dy) in streets
        ]
        if not facing:
            continue
        if side in ("north", "south"):
            rows = {}
            for x, y in facing:
                rows.setdefault(y, []).append(x)
            for y in sorted(rows):
                for run in _consecutive(rows[y]):
                    runs.append((side, [(x, y) for x in run]))
        else:
            columns = {}
            for x, y in facing:
                columns.setdefault(x, []).append(y)
            for x in sorted(columns):
                for run in _consecutive(columns[x]):
                    runs.append((side, [(x, y) for y in run]))
    return runs


def _house_rect(side, chunk, depth):
    """Return (x, y, width, height) for one plot built inward from a chunk."""
    xs = [cell[0] for cell in chunk]
    ys = [cell[1] for cell in chunk]
    if side in ("north", "south"):
        x0 = min(xs)
        width = max(xs) - x0 + 1
        if side == "north":
            return (x0, min(ys) + 1, width, depth)
        return (x0, min(ys) - depth, width, depth)
    y0 = min(ys)
    height = max(ys) - y0 + 1
    if side == "west":
        return (min(xs) + 1, y0, depth, height)
    return (min(xs) - depth, y0, depth, height)


def _pack_city(grid, blocks, buildable, roads, building_records, core):
    """Lay out the whole town instead of one territory at a time.

    Houses answer to the street, not to the bookkeeping borders of a quarter:
    every empty cell that touches a lane is a doorstep, and plots are filled
    in a shuffled order so neighbouring houses differ in width and depth.
    Wherever a hollow is left far from any street, a service lane is cut
    through it and the next round fills the new frontage.
    """
    owner = {}
    for block in blocks:
        for cell in block["cells"]:
            owner[cell] = block
    fallback = {
        "id": (-1,), "bounds": (0, 0, WORLD_W - 1, WORLD_H - 1),
        "cells": frozenset(),
    }

    streets = set(roads)
    walkways = set()
    placed = 0
    for _round in range(4):
        placed += _pack_frontages(
            grid, buildable, streets, walkways, owner, fallback,
            building_records, core,
        )
        lanes = _carve_lanes(grid, buildable, streets)
        if not lanes:
            break
        streets |= lanes
    return placed


def _pack_frontages(grid, buildable, streets, walkways, owner, fallback,
                    building_records, core):
    """Offer every street-facing empty cell as a doorstep once."""
    anchors = []
    for cell in buildable:
        sides = [
            side for side, (dx, dy) in FRONTAGE_STEP.items()
            if (cell[0] + dx, cell[1] + dy) in streets
        ]
        if sides:
            anchors.append((cell, sides))
    anchors.sort(key=lambda item: (
        RNG.random(), item[0][1], item[0][0],
    ))

    placed = 0
    cooldown = 0
    for cell, sides in anchors:
        if cooldown > 0:
            cooldown -= 1
            continue
        if cell not in buildable or cell in walkways:
            continue
        side = sides[0] if len(sides) == 1 else sides[RNG.randrange(len(sides))]
        block = owner.get(cell, fallback)
        district = block.get("district") or _district_for_point(cell, core)
        record = _try_house(
            grid, side, cell, buildable, buildable, walkways, streets, (),
            building_records, district, block["id"],
            block["bounds"], block.get("cells", fallback["cells"]),
        )
        if record is None:
            continue
        walkways.add(cell)
        cooldown = RNG.choice((0, 0, 1, 1, 2))
        placed += 1
    return placed


def _carve_lanes(grid, buildable, streets, threshold=8, budget=0.10):
    """Cut a few crooked service lanes into ground left far from any street.

    Distance is measured from the existing paved surface, so a lane always
    starts in the deepest hollow and runs back to the nearest street. Lanes
    are kept far apart: a town needs a handful of back lanes, not a mud
    field, and every carved tile is land a house cannot use.
    """
    from collections import deque

    steps = ((1, 0), (-1, 0), (0, 1), (0, -1))
    distances = {cell: 0 for cell in streets}
    queue = deque(streets)
    while queue:
        x, y = queue.popleft()
        for dx, dy in steps:
            nxt = (x + dx, y + dy)
            if nxt not in buildable or nxt in distances:
                continue
            distances[nxt] = distances[(x, y)] + 1
            queue.append(nxt)

    hollows = sorted(
        (cell for cell in buildable if distances.get(cell, 0) > threshold),
        key=lambda cell: (-distances[cell], cell[1], cell[0]),
    )
    lanes = set()
    blocked = set()
    ceiling = int(len(buildable) * budget)
    for hollow in hollows:
        if len(lanes) >= ceiling:
            break
        if hollow in blocked or hollow not in buildable:
            continue
        path = []
        cell = hollow
        while cell in buildable and cell not in streets and len(path) < 60:
            path.append(cell)
            x, y = cell
            best = None
            for dx, dy in steps:
                nxt = (x + dx, y + dy)
                if nxt not in distances:
                    continue
                if best is None or distances[nxt] < distances[best]:
                    best = nxt
            if best is None or distances[best] >= distances[cell]:
                break
            cell = best
        if len(path) < 3:
            continue
        for x, y in path:
            grid[y][x] = DIRT
            buildable.discard((x, y))
            lanes.add((x, y))
        for x, y in path:
            for dx in range(-4, 5):
                for dy in range(-4, 5):
                    blocked.add((x + dx, y + dy))
    return lanes


MIN_PLOT_FRONT = 5
PLOT_DEPTHS = (14, 12, 11, 10, 9, 8, 7, 6)
PLOT_WIDTHS = (7, 6, 6, 5, 5)


def _free_run(free, cell, step, limit):
    """Count how many free cells continue from a cell in one direction."""
    x, y = cell
    dx, dy = step
    count = 0
    while count < limit and (x + dx * (count + 1), y + dy * (count + 1)) in free:
        count += 1
    return count


def _plot_rect(free, doorstep, side, setback, width, depth):
    """Return an axis-aligned plot rectangle built inward from a doorstep."""
    if side in ("north", "south"):
        x = doorstep[0] - width // 2
        y = doorstep[1] + 1 + setback if side == "north" else doorstep[1] - depth - setback
        return x, y, width, depth
    if side == "west":
        return doorstep[0] + 1 + setback, doorstep[1] - width // 2, depth, width
    return doorstep[0] - depth - setback, doorstep[1] - width // 2, depth, width


def _try_house(grid, side, anchor, cells, free, walkways, streets, lanes,
               building_records, district, block_id, bounds, block_cells):
    """Place one plot near a doorstep if a rectangle still fits behind it.

    A bending street never offers a clean straight edge, so the plot may step
    sideways along the frontage and sit a little way back from it. Whatever
    gap is left over becomes the trodden path from the street to the door,
    which is what gives a medieval row its ragged, staggered facade.
    """
    step_x, step_y = FRONTAGE_STEP[side]
    if anchor in walkways:
        return None
    if (anchor[0] + step_x, anchor[1] + step_y) not in streets:
        return None
    if (anchor[0] - step_x, anchor[1] - step_y) not in free:
        return None

    along = (0, 1) if side in ("north", "south") else (1, 0)
    for setback in (0, 1, 2):
        for shift in (0, -1, 1, -2, 2):
            doorstep = (
                anchor[0] + along[0] * shift,
                anchor[1] + along[1] * shift,
            )
            if doorstep in walkways:
                continue
            if (doorstep[0] + step_x, doorstep[1] + step_y) not in streets:
                continue
            if (doorstep[0] - step_x, doorstep[1] - step_y) not in free:
                continue

            # Measure the pocket behind the doorstep once, then pick a plot
            # that fits it and leave the rest for the next anchor.
            mouth = (doorstep[0] - step_x, doorstep[1] - step_y)
            depth_room = 1 + _free_run(free, mouth, (-step_x, -step_y), 16)
            if side in ("north", "south"):
                row = min(
                    _free_run(free, doorstep, (-1, 0), 8),
                    _free_run(free, doorstep, (1, 0), 8),
                )
            else:
                row = min(
                    _free_run(free, doorstep, (0, -1), 8),
                    _free_run(free, doorstep, (0, 1), 8),
                )
            front_room = row * 2 + 1
            if front_room < 5 or depth_room < 6:
                continue

            widths = [w for w in PLOT_WIDTHS if w <= min(front_room, 7)]
            depths = [
                d for d in PLOT_DEPTHS
                if 6 <= d <= min(depth_room, 14)
            ]
            if not widths or not depths:
                continue
            for width in RNG.sample(widths, len(widths)):
                for depth in RNG.sample(depths, len(depths)):
                    x, y, w, h = _plot_rect(
                        free, doorstep, side, setback, width, depth,
                    )
                    if not all(
                        (px, py) in free
                        for py in range(y, y + h) for px in range(x, x + w)
                    ):
                        continue
                    record = _city_building(
                        grid, x, y, w, h, side,
                        building_records=building_records,
                    )
                    if record is None:
                        continue
                    door_x, door_y = record["door"]
                    if (door_x, door_y) != (
                        doorstep[0] if side in ("north", "south") else door_x,
                        doorstep[1] if side in ("west", "east") else door_y,
                    ):
                        for px in range(x, x + w):
                            for py in range(y, y + h):
                                grid[py][px] = GRASS
                        building_records.pop()
                        continue
                    approach = _doorstep_path(
                        doorstep, (door_x, door_y), grid, free,
                    )
                    if approach is None:
                        for px in range(x, x + w):
                            for py in range(y, y + h):
                                grid[py][px] = GRASS
                        building_records.pop()
                        continue
                    for px in range(x, x + w):
                        for py in range(y, y + h):
                            free.discard((px, py))
                    walkways.add(doorstep)
                    record["block_id"] = block_id
                    record["block_bounds"] = bounds
                    record["block_cells"] = block_cells
                    record["district"] = district
                    path = approach or (doorstep,)
                    record["street_path"] = path + (
                        (doorstep[0] + step_x, doorstep[1] + step_y),
                    )
                    record["facade"] = "residential"
                    return record
    return None


def _doorstep_path(doorstep, door, grid, free):
    """Pave the short gap between the street and a set-back house door."""
    if doorstep == door:
        return ()
    if doorstep[0] == door[0] or doorstep[1] == door[1]:
        cells = []
        dx = 0 if door[0] == doorstep[0] else (1 if door[0] > doorstep[0] else -1)
        dy = 0 if door[1] == doorstep[1] else (1 if door[1] > doorstep[1] else -1)
        x, y = doorstep
        while (x, y) != door:
            cells.append((x, y))
            x += dx
            y += dy
        for x, y in cells:
            if grid[y][x] == GRASS or grid[y][x] == DIRT:
                grid[y][x] = DIRT
                free.discard((x, y))
            elif (x, y) != doorstep:
                return None
        return tuple(cells)
    return None


def _populate_city_outdoor_furniture(level):
    """Place landmarks, street furniture and courtyard props by city rules."""
    place_medieval_props(level, REGIONS["capital"]["gate"])


def _connect_city_street_paths(grid, building_records, start):
    """Connect every generated building approach to the capital's road network.

    Existing roads and dirt lanes form the initial network. A multi-source
    Dijkstra pass then finds the cheapest safe connection for each detached
    street-path endpoint, preferring existing roads, then dirt, and finally
    open grass. Buildings, fences, water and walls are never crossed.
    """
    height, width = len(grid), len(grid[0])
    road_tiles = {ROAD, DIRT}
    open_tiles = road_tiles | {GRASS}

    sx, sy = start
    if not (0 <= sx < width and 0 <= sy < height) or grid[sy][sx] not in road_tiles:
        raise ValueError("city street-network origin must be on a road or dirt lane")

    connected = {(sx, sy)}
    queue = [(sx, sy)]
    cursor = 0
    while cursor < len(queue):
        x, y = queue[cursor]
        cursor += 1
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            cell = (nx, ny)
            if (
                0 <= nx < width and 0 <= ny < height
                and cell not in connected and grid[ny][nx] in road_tiles
            ):
                connected.add(cell)
                queue.append(cell)

    targets = []
    gate_x, gate_y = REGIONS["capital"]["gate"]
    # The eastern exit is also a network destination. The authored core and
    # its external approach must meet without a one-cell grass gap.
    targets.append((None, (gate_x - 1, gate_y)))
    for record in building_records:
        path = record.get("street_path")
        if path:
            targets.append((record, tuple(path[-1])))
    detached = [
        (record, cell) for record, cell in targets if cell not in connected
    ]
    if not detached:
        return 0

    # Multi-source Dijkstra gives every open tile a parent leading back to
    # the already connected street component. The weight favours paved routes.
    distances = {cell: 0 for cell in connected}
    parents = {cell: None for cell in connected}
    frontier = [(0, x, y) for x, y in connected]
    heapify(frontier)

    costs = {ROAD: 1, DIRT: 2, GRASS: 6}
    while frontier:
        cost, x, y = heappop(frontier)
        if cost != distances.get((x, y)):
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            tile = grid[ny][nx]
            if tile not in open_tiles:
                continue
            candidate = cost + costs[tile]
            cell = (nx, ny)
            if candidate >= distances.get(cell, float("inf")):
                continue
            distances[cell] = candidate
            parents[cell] = (x, y)
            heappush(frontier, (candidate, nx, ny))

    connected_count = 0
    for record, target in detached:
        # A later pass (garden fence, tree, wall) can cover the last tiles of an
        # approach; walk back along the path until it lands on open ground.
        if target not in parents and record is not None:
            path = list(record["street_path"])
            while path and tuple(path[-1]) not in parents:
                path.pop()
            record["street_path"] = tuple(path)
            if not path:
                continue
            target = tuple(path[-1])
        if target not in parents:
            continue
        cell = target
        while cell not in connected:
            x, y = cell
            if grid[y][x] == GRASS:
                grid[y][x] = DIRT
            parent = parents.get(cell)
            if parent is None:
                break
            cell = parent
        else:
            connected_count += 1
    return connected_count


def _approach_cells(grid, door_x, door_y, free):
    """Cells a public building can reserve as its walk to the street."""
    approach = []
    for step in range(1, 9):
        cell = (door_x, door_y + step)
        if not (0 <= cell[0] < WORLD_W and 0 <= cell[1] < WORLD_H):
            break
        if grid[cell[1]][cell[0]] == ROAD:
            approach.append(cell)
            break
        if free is not None and cell not in free:
            break
        approach.append(cell)
    return approach


def _place_civic_halls(grid, blocks, building_records, core, free=None):
    """Give the quarters nearest the square one guild hall each."""
    specs = (
        ("guild_merchants", "Торговая гильдия", 15, 12),
        ("guild_craftsmen", "Цеховая палата", 14, 13),
        ("guild_scribes", "Дом писцов", 13, 12),
    )
    core_cx = (core[0] + core[2]) / 2
    core_cy = (core[1] + core[3]) / 2
    ranked = sorted(
        blocks,
        key=lambda block: (
            abs(block["centroid"][0] - core_cx)
            + abs(block["centroid"][1] - core_cy)
        ),
    )
    for object_id, landmark, width, height in specs:
        placed = None
        for shrink in (0, 2):
            w = width - shrink
            h = height - shrink
            for block in ranked:
                cells = block["cells"]
                bounds = block["bounds"]
                spots = [
                    (x, y)
                    for y in range(bounds[1], bounds[3] - h + 2)
                    for x in range(bounds[0], bounds[2] - w + 2)
                    if all(
                        (px, py) in cells and (free is None or (px, py) in free)
                        for py in range(y, y + h)
                        for px in range(x, x + w)
                    )
                ]
                if not spots:
                    continue
                spots.sort(key=lambda point: (
                    abs(point[0] + w / 2 - block["centroid"][0])
                    + abs(point[1] + h / 2 - block["centroid"][1])
                ))
                # The hall needs a walk to the street; a spot without one would
                # wall the landmark in, so try the next position instead.
                for x, y in spots[:16]:
                    approach = _approach_cells(grid, x + w // 2, y + h - 1, free)
                    if len(approach) < 2:
                        continue
                    record = _city_building(
                        grid, x, y, w, h, "south",
                        building_records=building_records,
                        building_type="civic",
                    )
                    if record is None:
                        continue
                    placed = (record, block, x, y, w, h, approach)
                    break
                if placed is not None:
                    break
            if placed is not None:
                break
        if placed is None:
            continue
        record, block, x, y, w, h, approach = placed
        record["object_id"] = object_id
        record["landmark"] = landmark
        record["block_id"] = block["id"]
        record["block_bounds"] = block["bounds"]
        record["block_cells"] = frozenset(block["cells"])
        record["district"] = "civic"
        # Reserve a whole approach lane, not just two tiles: a public hall
        # that ends up walled in by its neighbours is a dead landmark.
        for cell in approach:
            if grid[cell[1]][cell[0]] != ROAD:
                grid[cell[1]][cell[0]] = DIRT
        record["street_path"] = tuple(approach)
        if free is not None:
            free -= set(approach)
            free -= {(px, py) for py in range(y, y + h) for px in range(x, x + w)}
        for py in range(y, y + h):
            for px in range(x, x + w):
                block["cells"].discard((px, py))
        block["district"] = "civic"


def _carve_river(grid, roads, water):
    """Paint the stream that crosses the southern quarters."""
    for x, y in sorted(water):
        if (x, y) in roads:
            continue
        if grid[y][x] == GRASS:
            grid[y][x] = WATER


def _apron_and_link(grid, door, roads):
    """Give a landmark a small forecourt and a walk to the nearest street."""
    door_x, door_y = door
    for x in range(door_x - 2, door_x + 3):
        for y in (door_y + 1, door_y + 2):
            if 0 <= x < WORLD_W and 0 <= y < WORLD_H and grid[y][x] == GRASS:
                grid[y][x] = DIRT
    path = carve_link(grid, roads, (door_x, door_y + 1))
    for index, (x, y) in enumerate(path):
        if grid[y][x] != GRASS:
            continue
        grid[y][x] = ROAD if index == len(path) - 1 else DIRT
        roads.add((x, y))
    return path


def _make_city_terrain(building_records=None):
    """Grow Esterholm from scratch: roads first, then the quarters around them."""
    if building_records is None:
        building_records = []
    grid = [[GRASS for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    core = core_bounds()

    # The church keeps its authored plot; everything else is grown around it.
    church_plot = {
        (x, y)
        for y in range(CHURCH_Y - 2, CHURCH_Y + CHURCH_H + 8)
        for x in range(CHURCH_X - 2, CHURCH_X + CHURCH_W + 3)
    }

    def forbidden(x, y):
        return (x, y) in church_plot

    roads = grow_streets(WORLD_W, WORLD_H, RNG, forbidden, core)

    # The gate approach is the one authored piece: a trunk avenue from the
    # square east to the wall, flaring into a forecourt at the gatehouse.
    gate_x, gate_y = REGIONS["capital"]["gate"]
    for x in range(core[2], gate_x + 1):
        half = 1 if x < gate_x - 8 else 2
        for dy in range(-half, half + 1):
            roads.add((x, gate_y + dy))

    water, _banks = carve_river_cells(WORLD_W, WORLD_H, roads, RNG)
    shoulders = paint_shoulders(roads, WORLD_W, WORLD_H, RNG, forbidden, core)
    shoulders -= water

    for x, y in roads:
        if 0 <= x < WORLD_W and 0 <= y < WORLD_H:
            grid[y][x] = ROAD
    for x, y in shoulders:
        if grid[y][x] == GRASS:
            grid[y][x] = DIRT
    _carve_river(grid, roads, water)
    # Keep the gate corridor open whatever the river decided.
    for x in range(WORLD_W - 9, WORLD_W - 1):
        for y in (gate_y - 2, gate_y - 1, gate_y, gate_y + 1, gate_y + 2):
            grid[y][x] = ROAD
            roads.add((x, y))

    free = free_ground(WORLD_W, WORLD_H, core, roads, shoulders, forbidden)
    free -= water
    blocks = grow_blocks(free, RNG)

    # Kerbs are trodden earth, not an obstacle: a plot may stand on them.
    buildable = {
        cell for cell in free
        if grid[cell[1]][cell[0]] in (GRASS, DIRT)
    }
    _place_civic_halls(grid, blocks, building_records, core, buildable)
    _pack_city(grid, blocks, buildable, roads, building_records, core)

    build_capital_core(grid, gate=REGIONS["capital"]["gate"])
    _append_core_building_records(building_records)

    for x in range(WORLD_W):
        grid[0][x] = grid[WORLD_H - 1][x] = CITY_WALL
    for y in range(WORLD_H):
        grid[y][0] = grid[y][WORLD_W - 1] = CITY_WALL

    add_wall_towers(grid, REGIONS["capital"]["gate"])
    add_gatehouse(grid, REGIONS["capital"]["gate"])
    add_block_alleys(grid, building_records)
    add_kitchen_gardens(grid, building_records)
    church_record = add_church(grid, building_records, _city_building)
    if church_record is not None:
        _apron_and_link(grid, church_record["door"], roads)

    street_origin = (
        CORE_ORIGIN.x + CAPITAL_START.x,
        CORE_ORIGIN.y + CAPITAL_START.y,
    )
    _connect_city_street_paths(grid, building_records, street_origin)
    add_town_trees(grid, building_records)
    return grid


def _populate_city(level):
    """Populate fixed market vendors and the remaining city population."""
    entry = REGIONS["capital"]["entry"]
    core_left, core_top = CORE_ORIGIN.x, CORE_ORIGIN.y
    core_right = core_left + CORE_SIZE
    core_bottom = core_top + CORE_SIZE
    candidates = [
        (x, y)
        for y in range(4, WORLD_H - 4)
        for x in range(4, WORLD_W - 4)
        if level.grid[y][x] == ROAD
        and max(abs(x - entry[0]), abs(y - entry[1])) > 12
        and not (core_left <= x < core_right and core_top <= y < core_bottom)
    ]
    RNG.shuffle(candidates)
    occupied = {entry, tuple(level.player_start)}
    reserved_core_spawns = {
        (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y)
        for cell in PLAZA_NPC_CELLS
    }
    reserved_vendor_spawns = {
        (CORE_ORIGIN.x + stall.vendor_cell.x,
         CORE_ORIGIN.y + stall.vendor_cell.y)
        for stall in MARKET_STALLS
    }
    core_activity_cells = [
        (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y)
        for cell in CORE_ROAD_CELLS
        if level.grid[CORE_ORIGIN.y + cell.y][CORE_ORIGIN.x + cell.x] == ROAD
        and (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y) not in occupied
        and (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y)
        not in reserved_core_spawns
        and (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y)
        not in reserved_vendor_spawns
    ]
    RNG.shuffle(core_activity_cells)

    def reserve_activity_cell(origin, min_distance=5, max_distance=22,
                              activity_cells=None):
        """Reserve a nearby road cell, optionally within a chosen district."""
        ox, oy = origin
        pool = candidates if activity_cells is None else activity_cells
        nearest = None
        for index, cell in enumerate(pool):
            distance = abs(cell[0] - ox) + abs(cell[1] - oy)
            if cell in occupied:
                continue
            if min_distance <= distance <= max_distance:
                destination = pool.pop(index)
                occupied.add(destination)
                return destination
            if nearest is None or distance < nearest[0]:
                nearest = (distance, index)
        # Blocks no longer carry their own ring road, so open road can be
        # further away than the preferred window; walk to the nearest free
        # tile rather than leaving the citizen without a destination.
        if nearest is not None:
            _, index = nearest
            destination = pool.pop(index)
            occupied.add(destination)
            return destination
        return origin

    def reserve_daily_destination(origin, min_distance, max_distance,
                                  activity_cells=None):
        """Use a local work tile when possible, else fall back to a free city road."""
        destination = reserve_activity_cell(
            origin, min_distance=min_distance, max_distance=max_distance,
            activity_cells=activity_cells,
        )
        if destination == origin and activity_cells is not None:
            destination = reserve_activity_cell(
                origin, min_distance=min_distance, max_distance=max_distance,
            )
        return destination

    def add(name, job, role, *, char="v", shop_category=None, elder=False,
            position=None, allow_indoor=False, activity_cells=None):
        if position is None:
            while candidates:
                x, y = candidates.pop()
                if (x, y) not in occupied:
                    break
            else:
                return None
        else:
            x, y = position
            tile = level.grid[y][x]
            valid_spawn_tile = tile == ROAD or (allow_indoor and tile == FLOOR)
            if position in occupied or not valid_spawn_tile:
                raise ValueError(f"Invalid fixed city NPC position for {name}: {position}")
        occupied.add((x, y))
        entity = spawn(x, y, char)
        entity.name = name
        entity.profession = job
        entity.profession_name = role
        entity.village = 2
        spawn_position = (x, y)
        if job in CITY_GUARD_PROFESSIONS:
            route = []
            for _ in range(3):
                waypoint = reserve_activity_cell(
                    spawn_position, min_distance=4, max_distance=12,
                    activity_cells=activity_cells,
                )
                if waypoint == spawn_position:
                    waypoint = reserve_activity_cell(
                        spawn_position, min_distance=4, max_distance=12,
                    )
                if waypoint != spawn_position and waypoint not in route:
                    route.append(waypoint)
            entity.patrol_route = route or [spawn_position]
            entity.home_pos = spawn_position
            entity.work_pos = entity.patrol_route[0]
        elif shop_category:
            # Vendors remain at their stalls during business hours.
            entity.home_pos = reserve_daily_destination(
                spawn_position, min_distance=5, max_distance=24,
                activity_cells=core_activity_cells,
            )
            entity.work_pos = spawn_position
        else:
            entity.home_pos = spawn_position
            entity.work_pos = reserve_daily_destination(
                spawn_position, min_distance=6, max_distance=24,
                activity_cells=activity_cells,
            )
        entity.schedule_target = spawn_position
        if shop_category:
            entity.current_task = "торгует на рынке"
        elif job in {"city_guard", "city_captain", "city_gate_guard"}:
            entity.current_task = "несёт городскую службу"
        elif job in {"city_clerk", "city_magistrate", "city_scribe"}:
            entity.current_task = "работает в канцелярии"
        elif job.startswith("city_"):
            entity.current_task = "занят ремеслом"
        else:
            entity.current_task = "гуляет по городу"
        entity.shop_category = shop_category
        entity.elder = elder
        if activity_cells is not None:
            entity.city_district = "plaza"
        level.entities.append(entity)
        return entity

    merchants = (
        ("city_weapon_merchant", "Оружейник", "weapons", (
            "Гаррет, мастер клинков", "Ринальд, торговец оружием",
            "Селия, хозяйка оружейной лавки",
        )),
        ("city_armor_merchant", "Доспешник", "armor", (
            "Бруно, бронник", "Эльза, мастер кольчуг",
            "Торен, торговец доспехами",
        )),
        ("city_food_merchant", "Торговец провизией", "food", (
            "Марта, хозяйка съестной лавки", "Оскар, мясник",
            "Лина, торговка выпечкой", "Феликс, кладовщик трактира",
        )),
        ("city_material_merchant", "Торговец материалами", "materials", (
            "Берен, складской торговец", "Ирма, продавец руды",
            "Валд, торговец древесиной",
        )),
        ("city_tool_merchant", "Инструментальщик", "tools", (
            "Хельга, продавец инструментов", "Рудольф, мастер снабжения",
        )),
        ("city_general_merchant", "Лавочник", "general", (
            "Милена, хозяйка лавки", "Томас, городской купец",
        )),
    )
    for (job, role, category, names), stall in zip(merchants, MARKET_STALLS):
        if stall.vendor_profession != job:
            raise ValueError(
                f"{stall.object_id} expects {stall.vendor_profession}, got {job}"
            )
        vendor_pos = (
            CORE_ORIGIN.x + stall.vendor_cell.x,
            CORE_ORIGIN.y + stall.vendor_cell.y,
        )
        add(names[0], job, role, shop_category=category, position=vendor_pos)
        # Keep population size stable; former duplicate shopkeepers become ambient helpers.
        for name in names[1:]:
            add(name, "resident", "Помощник торговца")

    # The capital core was excluded from the world-wide random spawn pool.
    # Seed the plaza deliberately so the player arrives among visible citizens.
    plaza_spawn_positions = [
        (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y)
        for cell in PLAZA_NPC_CELLS
        if level.grid[CORE_ORIGIN.y + cell.y][CORE_ORIGIN.x + cell.x] == ROAD
        and (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y) not in occupied
    ]
    reserved_plaza_spawns = set(plaza_spawn_positions)
    plaza_activity_cells = [
        (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y)
        for cell in CORE_ROAD_CELLS
        if level.grid[CORE_ORIGIN.y + cell.y][CORE_ORIGIN.x + cell.x] == ROAD
        and (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y) not in occupied
        and (CORE_ORIGIN.x + cell.x, CORE_ORIGIN.y + cell.y) not in reserved_plaza_spawns
    ]
    RNG.shuffle(plaza_activity_cells)

    plaza_guard_names = ("Арно", "Борис", "Кай", "Леон")
    for name in plaza_guard_names:
        position = plaza_spawn_positions.pop(0)
        add(
            name, "city_guard", "Городской стражник",
            position=position, activity_cells=plaza_activity_cells,
        )
    for name in ("Марек", "Свен"):
        add(name, "city_guard", "Городской стражник")
    for name in ("Капитан Эдрик", "Капитан Вальтер"):
        add(name, "city_captain", "Капитан городской стражи")
    for name in ("Стражник северных ворот", "Стражник рыночной площади",
                 "Стражник восточной стены", "Стражник ратуши"):
        add(name, "city_gate_guard", "Стражник ворот")

    for name in ("Аделард, чиновник", "Мирена, регистратор", "Писарь Дорн"):
        add(name, "city_clerk", "Чиновник канцелярии")
    add("Магистрат Ровен", "city_magistrate", "Городской магистрат")
    add("Элина, городской писарь", "city_scribe", "Городской писарь")

    craftsmen = (
        ("city_blacksmith", "Городской кузнец",
         ("Бром, кузнец", "Хильда, оружейный мастер")),
        ("city_carpenter", "Плотник",
         ("Эдвард, плотник", "Мира, столяр")),
        ("city_leatherworker", "Кожевник",
         ("Рагна, кожевница", "Освальд, дубильщик")),
        ("city_alchemist", "Алхимик",
         ("Сера, алхимик", "Мастер Фарен")),
    )
    for job, role, names in craftsmen:
        for name in names:
            add(name, job, role)

    for name in ("Лея", "Тибальд", "Роза", "Никлас",
                 "Яна", "Эйлин", "Густав", "Ирена"):
        position = plaza_spawn_positions.pop(0)
        add(
            name, "resident", "Горожанин",
            position=position, activity_cells=plaza_activity_cells,
        )
    for name in ("Вильгельм", "Марта", "Павел", "София", "Давен",
                 "Рената", "Каспар", "Лотта", "Эмиль", "Нора"):
        add(name, "resident", "Горожанин")
    for name in ("Фермер Ансельм", "Ольга", "Петер"):
        add(name, "crop_farmer", "Городской фермер", char="f")
    for name in ("Йонас, скотник", "Бригитта, торговка шерстью"):
        add(name, "herder", "Скотник")
    add("Старейшина городского совета", "elder", "Городской советник",
        elder=True)

    # Each residential building receives one or two named household members.
    first_names = (
        "Агата", "Альрик", "Беатриса", "Виллем", "Грета", "Дитрих",
        "Ева", "Жан", "Злата", "Ивар", "Клара", "Лотар", "Магда",
        "Нильс", "Одетта", "Павел", "Руна", "Сигурд", "Тильда",
        "Ульрих", "Фрида", "Хельмут", "Целина", "Эдгар", "Ютта",
        "Яромир", "Бруно", "Вера", "Густав", "Дана", "Емельян",
        "Жозефина", "Ильза", "Каспар", "Леон", "Марта", "Нора",
    )
    family_names = (
        "Альден", "Берген", "Вальд", "Грей", "Дорн", "Ельм",
        "Жарден", "Зиммер", "Ирвин", "Крамер", "Линд", "Морен",
        "Норд", "Ольсен", "Рот", "Седер", "Таль", "Ульман",
        "Фальк", "Хольм", "Циммер", "Штайн", "Эбер", "Ярвик",
    )
    resident_index = 0
    pet_index = 0
    cat_names = ("Мурка", "Рыжик", "Плюша", "Барсик", "Тиша", "Ириска")
    dog_names = ("Бим", "Дружок", "Рекс", "Лада", "Шарик", "Гром")
    residential_buildings = [
        building for building in level.city_buildings
        if building["kind"] == "residential" and building["home_cells"]
    ]
    for building_index, building in enumerate(residential_buildings):
        home_cells = list(building["home_cells"])
        # Narrow burgage houses keep small households: the city grows by
        # adding plots along the street, not by packing more people into
        # every single house.
        household_size = 1 + int(RNG.random() < 0.25)
        for _member_index in range(household_size):
            first = first_names[resident_index % len(first_names)]
            family = family_names[
                (resident_index // len(first_names)) % len(family_names)
            ]
            resident_index += 1
            home_cell = next(
                (cell for cell in home_cells if cell not in occupied), None,
            )
            if home_cell is None:
                break
            resident = add(
                f"{first} {family}", "resident", "Горожанин",
                position=home_cell, allow_indoor=True,
            )
            if resident is not None:
                resident.home_building_id = building["id"]
                resident.household_id = building["id"]

        if building_index % 3 != 0:
            continue
        pet_home = next(
            (cell for cell in home_cells if cell not in occupied
             and level.grid[cell[1]][cell[0]] == FLOOR),
            None,
        )
        if pet_home is None:
            continue
        occupied.add(pet_home)
        center = (
            building["x"] + building["width"] // 2,
            building["y"] + building["height"] // 2,
        )
        local_roads = [
            cell for cell in candidates
            if 2 <= abs(cell[0] - center[0]) + abs(cell[1] - center[1]) <= 12
            and cell not in occupied
        ]
        RNG.shuffle(local_roads)
        route = []
        for _ in range(3):
            waypoint = reserve_activity_cell(
                center, min_distance=2, max_distance=12,
                activity_cells=local_roads,
            )
            if waypoint != center and waypoint not in route:
                route.append(waypoint)
        if len(route) < 2:
            continue

        is_cat = pet_index % 2 == 0
        pet_index += 1
        pet_char = "m" if is_cat else "j"
        pet = spawn(route[0][0], route[0][1], pet_char)
        pet.name = (
            cat_names[(pet_index // 2) % len(cat_names)]
            if is_cat else dog_names[(pet_index // 2) % len(dog_names)]
        )
        pet.profession = "city_pet"
        if is_cat:
            pet.coat_variant = RNG.randrange(8)
        pet.pet_affection = 0
        pet.profession_name = "Домашняя кошка" if is_cat else "Домашняя собака"
        pet.village = 2
        pet.home_pos = pet_home
        pet.work_pos = route[0]
        pet.patrol_route = route
        pet.schedule_target = route[0]
        pet.current_task = "гуляет по городу"
        pet.home_building_id = building["id"]
        pet.household_id = building["id"]
        pet.city_district = "residential"
        level.entities.append(pet)

    # Put a visible group of city animals around the starting square.
    # Household pets elsewhere in town are not enough: a new arrival must
    # encounter cats and dogs without having to search distant districts.
    visible_cells = compute_visible(
        level.grid, level.player_start[0], level.player_start[1], SIGHT,
    )
    px, py = level.player_start
    plaza_pet_candidates = [
        (x, y) for x, y in visible_cells
        if level.grid[y][x] == ROAD
        and (x, y) not in occupied
        and 2 <= max(abs(x - px), abs(y - py)) <= 7
    ]
    plaza_pet_candidates.sort(
        key=lambda cell: (
            abs(cell[0] - px) + abs(cell[1] - py),
            cell[1], cell[0],
        )
    )
    plaza_pet_positions = []
    while plaza_pet_candidates and len(plaza_pet_positions) < 4:
        if not plaza_pet_positions:
            chosen = plaza_pet_candidates[0]
        else:
            spaced = [
                cell for cell in plaza_pet_candidates
                if min(
                    max(abs(cell[0] - other[0]), abs(cell[1] - other[1]))
                    for other in plaza_pet_positions
                ) >= 3
            ]
            if not spaced:
                spaced = [
                    cell for cell in plaza_pet_candidates
                    if min(
                        max(abs(cell[0] - other[0]), abs(cell[1] - other[1]))
                        for other in plaza_pet_positions
                    ) >= 2
                ]
            pool = spaced or plaza_pet_candidates
            chosen = max(
                pool,
                key=lambda cell: (
                    min(
                        max(abs(cell[0] - other[0]), abs(cell[1] - other[1]))
                        for other in plaza_pet_positions
                    ),
                    -(abs(cell[0] - px) + abs(cell[1] - py)),
                    -cell[1], -cell[0],
                ),
            )
        plaza_pet_positions.append(chosen)
        plaza_pet_candidates.remove(chosen)
    if len(plaza_pet_positions) < 4:
        raise ValueError(
            "Esterholm's starting square has too few free visible cells for city pets"
        )

    # Reserve every spawn cell before building patrol routes so one pet
    # never chooses another pet's starting tile as a waypoint.
    occupied.update(plaza_pet_positions)
    plaza_roads = sorted(
        (
            (x, y) for x, y in visible_cells
            if level.grid[y][x] == ROAD and (x, y) not in occupied
        ),
        key=lambda cell: (cell[1], cell[0]),
    )
    for index, position in enumerate(plaza_pet_positions):
        is_cat = index % 2 == 0
        pet_char = "m" if is_cat else "j"
        route = [position]
        for _ in range(2):
            free = [cell for cell in plaza_roads if cell not in occupied]

            def stride(cell):
                return abs(cell[0] - position[0]) + abs(cell[1] - position[1])

            def spaced(cell):
                return all(
                    max(abs(cell[0] - used[0]), abs(cell[1] - used[1])) >= 2
                    for used in route
                )

            # A densely built town can crowd the square, so the waypoint rules
            # relax in stages instead of leaving a pet without a route.
            choices = next(
                (
                    tier for tier in (
                        [c for c in free if 2 <= stride(c) <= 5 and spaced(c)],
                        [c for c in free if 2 <= stride(c) <= 5],
                        [c for c in free if 2 <= stride(c)],
                        [c for c in free if c not in route],
                        [
                            (x, y) for x, y in visible_cells
                            if level.grid[y][x] == ROAD and (x, y) not in route
                        ],
                    )
                    if tier
                ),
                [],
            )
            if not choices:
                break
            waypoint = min(choices, key=lambda cell: (stride(cell), not spaced(cell), cell[1], cell[0]))
            route.append(waypoint)
            occupied.add(waypoint)
        if len(route) < 2:
            # Every plaza tile is taken by props or other pets: keep the pet
            # stationary rather than failing the whole region.
            route.append(position)

        pet = spawn(position[0], position[1], pet_char)
        pet.name = (
            ("Мурка", "Рыжик", "Плюша", "Барсик")[index // 2]
            if is_cat else ("Бим", "Дружок", "Рекс", "Лада")[index // 2]
        )
        pet.profession = "city_pet"
        if is_cat:
            pet.coat_variant = RNG.randrange(8)
        pet.pet_affection = 0
        pet.profession_name = "Кошка города" if is_cat else "Городская собака"
        pet.village = 2
        pet.home_pos = route[-1]
        pet.work_pos = position
        pet.patrol_route = route
        pet.schedule_target = position
        pet.current_task = "гуляет по площади"
        pet.city_district = "plaza_pet"
        level.entities.append(pet)


def _make_terrain(region_id, building_records=None):
    if region_id == "capital":
        return _make_city_terrain(building_records)
    ground = REGIONS[region_id]["ground"]
    grid = [[ground for _ in range(WORLD_W)] for _ in range(WORLD_H)]

    if region_id == "frostlands":
        # Dense conifer groves alternate with broad snowfields and frozen lakes.
        for _ in range(34):
            _ellipse(grid, RNG.randint(12, WORLD_W - 13),
                     RNG.randint(12, WORLD_H - 13),
                     RNG.randint(4, 10), RNG.randint(5, 12), SNOW_TREE)
        for _ in range(8):
            _ellipse(grid, RNG.randint(18, WORLD_W - 19),
                     RNG.randint(18, WORLD_H - 19),
                     RNG.randint(3, 8), RNG.randint(3, 7), ICE)
        for _ in range(9):
            _ellipse(grid, RNG.randint(15, WORLD_W - 16),
                     RNG.randint(15, WORLD_H - 16),
                     RNG.randint(2, 5), RNG.randint(2, 5), ROCK)

    elif region_id == "desert":
        # Long dune fields, scattered mesas and a few rare oases.
        for _ in range(38):
            _ellipse(grid, RNG.randint(10, WORLD_W - 11),
                     RNG.randint(10, WORLD_H - 11),
                     RNG.randint(5, 15), RNG.randint(2, 6), DUNE)
        for _ in range(22):
            _ellipse(grid, RNG.randint(12, WORLD_W - 13),
                     RNG.randint(12, WORLD_H - 13),
                     RNG.randint(2, 5), RNG.randint(2, 5), DESERT_ROCK)
        for _ in range(4):
            cx, cy = RNG.randint(22, WORLD_W - 23), RNG.randint(22, WORLD_H - 23)
            _ellipse(grid, cx, cy, RNG.randint(3, 5), RNG.randint(3, 5), WATER)
            _ellipse(grid, cx, cy, 2, 2, GRASS)

    else:
        # Dark pools, reed beds and twisted trees make routes hard to read.
        for _ in range(34):
            _ellipse(grid, RNG.randint(12, WORLD_W - 13),
                     RNG.randint(12, WORLD_H - 13),
                     RNG.randint(3, 8), RNG.randint(3, 8), SWAMP_WATER)
        for _ in range(27):
            _ellipse(grid, RNG.randint(10, WORLD_W - 11),
                     RNG.randint(10, WORLD_H - 11),
                     RNG.randint(4, 9), RNG.randint(5, 10), SWAMP_TREE)
        # Reeds fringe many pools, but leave walkable muddy banks.
        for y in range(2, WORLD_H - 2):
            for x in range(2, WORLD_W - 2):
                if grid[y][x] == MUD and any(
                    grid[y + dy][x + dx] == SWAMP_WATER
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                ) and RNG.random() < 0.42:
                    grid[y][x] = REEDS

    for x in range(WORLD_W):
        grid[0][x] = grid[WORLD_H - 1][x] = ROCK
    for y in range(WORLD_H):
        grid[y][0] = grid[y][WORLD_W - 1] = ROCK
    return grid


def _open_approach(grid, region_id):
    """Keep the return gate and its inner approach clear of generated obstacles."""
    cfg = REGIONS[region_id]
    x, y = cfg["gate"]
    if region_id == "frostlands":
        for py in range(WORLD_H - 9, WORLD_H - 1):
            for px in range(x - 2, x + 3):
                grid[py][px] = SNOW
    elif region_id == "desert":
        for px in range(1, 9):
            for py in range(y - 2, y + 3):
                grid[py][px] = SAND
    elif region_id == "swamp":
        for py in range(1, 9):
            for px in range(x - 2, x + 3):
                grid[py][px] = MUD
    else:  # capital
        for px in range(WORLD_W - 9, WORLD_W - 1):
            for py in range(y - 2, y + 3):
                grid[py][px] = ROAD
    grid[y][x] = REGION_GATE


def _populate(level, region_id):
    entry = REGIONS[region_id]["entry"]
    occupied = {entry}
    candidates = [
        (x, y)
        for y in range(3, WORLD_H - 3)
        for x in range(3, WORLD_W - 3)
        if level.grid[y][x] in WALKABLE
        and max(abs(x - entry[0]), abs(y - entry[1])) > 18
    ]
    RNG.shuffle(candidates)

    def add(char, *, name=None, profession=None, profession_name=None):
        while candidates:
            x, y = candidates.pop()
            if (x, y) in occupied:
                continue
            occupied.add((x, y))
            entity = spawn(x, y, char)
            if name:
                entity.name = name
            if profession:
                entity.profession = profession
                entity.profession_name = profession_name
            if profession in {'north_trader', 'desert_trader'}:
                entity.village = 2
                entity.current_task = 'торгует на рынке'
                entity.schedule_target = (x, y)
            if region_id == 'swamp' and char in {'K', 'T', 'V', 'X'}:
                entity.concealed = RNG.random() < 0.72
            level.entities.append(entity)
            return entity
        return None

    if region_id == "frostlands":
        for char, count in (("B", 8), ("W", 24), ("F", 14), ("R", 12)):
            for _ in range(count):
                add(char)
        for char, job, role, name in (
            ("N", "north_hunter", "Северный охотник", "Эйрик, северный следопыт"),
            ("P", "north_trader", "Полярный торговец", "Ингрид, торговка мехами"),
            ("N", "north_hunter", "Северный охотник", "Северный дозорный"),
            ("P", "north_trader", "Полярный торговец", "Купец ледяного тракта"),
        ):
            add(char, name=name, profession=job, profession_name=role)
    elif region_id == "desert":
        for char, count in (("Q", 20), ("Y", 14), ("L", 12), ("A", 10),
                            ("I", 8), ("U", 5), ("H", 2)):
            for _ in range(count):
                add(char)
        for char, job, role, name in (
            ("D", "desert_guide", "Пустынный проводник", "Саид, проводник каравана"),
            ("J", "desert_trader", "Караванный торговец", "Зара, торговка из оазиса"),
            ("D", "desert_guide", "Пустынный проводник", "Смотритель колодца"),
            ("J", "desert_trader", "Караванный торговец", "Сборщик пошлин"),
        ):
            add(char, name=name, profession=job, profession_name=role)
    else:
        for char, count in (("K", 22), ("T", 14), ("V", 15), ("X", 8)):
            for _ in range(count):
                add(char)
        for char, job, role, name in (
            ("M", "swamp_herbalist", "Болотная травница", "Мара, болотная травница"),
            ("O", "swamp_fisher", "Болотный рыбак", "Старый рыбак"),
        ):
            add(char, name=name, profession=job, profession_name=role)


def generate_region(region_id):
    """Generate one persistent 240×240 region with its own wildlife and exit."""
    if region_id not in REGIONS:
        raise ValueError(f"Неизвестный регион: {region_id}")
    cfg = REGIONS[region_id]
    city_buildings = []
    grid = _make_terrain(region_id, city_buildings)
    _open_approach(grid, region_id)
    level = Level(cfg["name"], grid, region_id=region_id)
    level.city_buildings = city_buildings if region_id == "capital" else []
    level.city_furniture = []
    level.region_name = cfg["name"]
    level.player_start = (
        CORE_ORIGIN.x + CAPITAL_START.x,
        CORE_ORIGIN.y + CAPITAL_START.y,
    ) if region_id == "capital" else cfg["entry"]
    level.exits = {
        cfg["gate"]: ("heartlands", cfg["home_entry"]),
    }
    if region_id == "capital":
        for building in level.city_buildings:
            level.city_furniture.extend(
                _furnish_city_building(level.grid, building)
            )
        _populate_city(level)
        _populate_city_outdoor_furniture(level)
        # Give citizens a daily round of places so the streets have a rhythm.
        prepare_city_life(level)
    else:
        _populate(level, region_id)
    return level
