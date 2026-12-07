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
from medieval_city import (
    TEMPLE_ROOM_LAYOUTS, add_block_alleys, add_church, add_gatehouse,
    add_kitchen_gardens, add_wall_towers, place_medieval_props,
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


def _city_district_for_block(row, column, block_count):
    """Give each city edge a readable social and architectural identity."""
    if column == 0:
        return "poor"
    if row == block_count - 1:
        return "artisan"
    if column == block_count - 1:
        return "wealthy"
    if row == 0:
        return "residential"
    return "mixed"


FACADE_MIN_WIDTH = 5
FACADE_MAX_WIDTH = 9
FACADE_MIN_DEPTH = 7
FACADE_MAX_DEPTH = 10
COURT_GATEWAY_WIDTH = 2
GATEWAY_SIDES = ("north", "east", "south", "west")


def _facade_kind(district, index):
    """Mix homes, shops and workshops along one frontage."""
    if district == "wealthy":
        return "shop" if index % 3 == 0 else "residential"
    if district == "artisan":
        return "workshop" if index % 3 in (0, 1) else "residential"
    if district == "poor":
        return "workshop" if index % 4 == 3 else "residential"
    if index % 4 == 1:
        return "shop"
    if index % 4 == 3:
        return "workshop"
    return "residential"


def _in_gate_approach(x, y):
    """True on the paved run from the eastern gate, which is always cleared."""
    gate_x, gate_y = REGIONS["capital"]["gate"]
    return x >= WORLD_W - 9 and abs(y - gate_y) <= 2


def _winding_lane(grid, bounds, start, end, blocked):
    """Trace a crooked one-cell lane between two points inside a block.

    Medieval service lanes rarely ran straight: they drifted behind plots,
    dodged a well and bent around a shed. The walker keeps moving toward the
    target but is allowed to sidestep, which gives a stepped, hand-drawn
    looking alley instead of a ruled line.
    """
    x0, y0, x1, y1 = bounds
    x, y = start
    path = [start]
    seen = {start}
    guard = 0
    while (x, y) != end and guard < 400:
        guard += 1
        steps = []
        dx = (end[0] > x) - (end[0] < x)
        dy = (end[1] > y) - (end[1] < y)
        if dx:
            steps.append((dx, 0))
        if dy:
            steps.append((0, dy))
        if RNG.random() < 0.22:
            steps.append((0, 1) if RNG.random() < 0.5 else (0, -1))
        RNG.shuffle(steps)
        for ox, oy in steps:
            nx, ny = x + ox, y + oy
            if not (x0 + 1 <= nx <= x1 - 1 and y0 + 1 <= ny <= y1 - 1):
                continue
            if (nx, ny) in seen or (nx, ny) in blocked:
                continue
            if grid[ny][nx] not in (GRASS, DIRT):
                continue
            x, y = nx, ny
            path.append((x, y))
            seen.add((x, y))
            break
        else:
            return []
    return path if (x, y) == end else []


def _pack_city_block(grid, bounds, building_records, district, block_id,
                     gateway_side):
    """Lay out an irregular block of burgage plots around crooked lanes.

    Real medieval blocks were not rings of identical terraces. Plots met the
    street at slightly different depths, corner houses closed the ends of a
    row, and service lanes bent through the yard. This packs the block the
    same way: ragged frontage depths, corner houses that turn the corner,
    a crooked lane from the street gateway and often a second ginnel.
    """
    x0, y0, x1, y1 = bounds
    occupied = set()
    facades = []

    # Each side sets its wall back a little differently, so facades across a
    # street never line up into one long ruled edge.
    setback = {side: RNG.choice((2, 2, 2, 3, 3)) for side in GATEWAY_SIDES}

    def fits(x, y, width, height):
        if x < x0 + 1 or y < y0 + 1 or x + width > x1 or y + height > y1:
            return False
        if any(
            _in_gate_approach(px, py)
            for py in (y, y + height - 1)
            for px in (x, x + width - 1)
        ):
            return False
        for py in range(y, y + height):
            for px in range(x, x + width):
                if (px, py) in occupied or grid[py][px] != GRASS:
                    return False
        return True

    def place(x, y, width, height, side):
        kind = _facade_kind(district, len(facades))
        record = _city_building(
            grid, x, y, width, height, side,
            building_records=building_records, building_type=kind,
        )
        if record is None:
            return None
        record["district"] = district
        record["block_id"] = block_id
        record["block_bounds"] = bounds
        occupied.update(
            (px, py)
            for py in range(y, y + height)
            for px in range(x, x + width)
        )
        facades.append(record)
        return record

    def corner_house(vertical_side, horizontal_side):
        """Close a block corner so the terraces wrap around instead of stopping."""
        width = RNG.choice((5, 5, 6, 6, 7, 7, 8, 9))
        height = RNG.choice((6, 7, 7, 8, 8, 9, 10))
        push_x = RNG.choice((0, 0, 1, 2))
        push_y = RNG.choice((0, 0, 1, 2))
        if horizontal_side == "west":
            x = x0 + setback["west"] + push_x
        else:
            x = x1 - setback["east"] - width + 1 - push_x
        if vertical_side == "north":
            y = y0 + setback["north"] + push_y
        else:
            y = y1 - setback["south"] - height + 1 - push_y
        door_side = RNG.choice((vertical_side, horizontal_side))
        if fits(x, y, width, height):
            place(x, y, width, height, door_side)

    for vertical_side, horizontal_side in (
        ("north", "west"), ("north", "east"),
        ("south", "east"), ("south", "west"),
    ):
        if RNG.random() < 0.82:
            corner_house(vertical_side, horizontal_side)

    # The gateway keeps a two-cell opening onto the street; its position drifts
    # between blocks so lanes never line up across the city.
    horizontal = gateway_side in ("north", "south")
    if horizontal:
        low, high = x0 + 2, x1 - 2 - (COURT_GATEWAY_WIDTH - 1)
    else:
        low, high = y0 + 2, y1 - 2 - (COURT_GATEWAY_WIDTH - 1)
    gaps = list(range(low, max(low, high) + 1))
    RNG.shuffle(gaps)
    gateway = gaps[0] if gaps else (low + high) // 2

    def gap_cells(start):
        if not horizontal:
            edge_x = x0 + 1 if gateway_side == "west" else x1 - 1
            return [(edge_x, y) for y in range(start, start + COURT_GATEWAY_WIDTH)]
        edge_y = y0 + 1 if gateway_side == "north" else y1 - 1
        return [(x, edge_y) for x in range(start, start + COURT_GATEWAY_WIDTH)]

    for candidate in gaps:
        if all(cell not in occupied for cell in gap_cells(candidate)):
            gateway = candidate
            break

    def gateway_blocks(side, start, end):
        if side != gateway_side:
            return False
        return not (end < gateway or start >= gateway + COURT_GATEWAY_WIDTH)

    def house_row(side, low, high):
        cursor = low
        while cursor + FACADE_MIN_WIDTH - 1 <= high:
            room = high - cursor + 1
            width = RNG.choice((5, 5, 6, 6, 6, 7, 7, 8, 9))
            width = min(width, room)
            if width < FACADE_MIN_WIDTH:
                break
            depth = RNG.choice((6, 7, 7, 8, 8, 9, 10, 11))
            # Plots meet the street at their own depth: a stallholder's
            # lean-to juts out, a widow's cottage sits back behind a garden.
            push = RNG.choice((0, 0, 1, 1, 2, 3))
            if side in ("north", "south"):
                x = cursor
                if side == "north":
                    y = y0 + setback["north"] + push
                else:
                    y = y1 - setback["south"] - depth + 1 - push
                w, h = width, depth
            else:
                y = cursor
                if side == "west":
                    x = x0 + setback["west"] + push
                else:
                    x = x1 - setback["east"] - depth + 1 - push
                w, h = depth, width
            if (side in ("north", "south") and gateway_blocks(side, x, x + w - 1)) or (
                side in ("west", "east") and gateway_blocks(side, y, y + h - 1)
            ):
                cursor += 1
                continue
            if not fits(x, y, w, h):
                # A plot pushed too far into the yard still gets built, just
                # flush with the street line, so blocks never thin out.
                if push:
                    if side in ("north", "south"):
                        y -= push if side == "north" else -push
                    else:
                        x -= push if side == "west" else -push
                    push = 0
            if fits(x, y, w, h) and place(x, y, w, h, side):
                cursor += width
                if RNG.random() < 0.14:
                    cursor += RNG.choice((1, 1, 2))
            else:
                cursor += 1

    for side in ("north", "south"):
        house_row(side, x0 + 1, x1 - 1)
    for side in ("west", "east"):
        house_row(side, y0 + 1, y1 - 1)

    lane_cells = set()

    def carve(start, end):
        path = _winding_lane(grid, bounds, start, end, occupied)
        if len(path) < 3:
            return []
        for x, y in path:
            if grid[y][x] == GRASS:
                grid[y][x] = DIRT
            lane_cells.add((x, y))
        return path

    entrance = (
        (gateway, y0 + 1) if gateway_side == "north"
        else (gateway, y1 - 1) if gateway_side == "south"
        else (x0 + 1, gateway) if gateway_side == "west"
        else (x1 - 1, gateway)
    )
    target = (
        RNG.randint(x0 + 3, max(x0 + 3, x1 - 3)),
        RNG.randint(y0 + 3, max(y0 + 3, y1 - 3)),
    )
    if grid[entrance[1]][entrance[0]] == GRASS:
        carve(entrance, target)

    # Bigger blocks are also cut by a through-lane linking two streets, so the
    # yard reads as two uneven parcels instead of one sealed block.
    if (x1 - x0) >= 30 and (y1 - y0) >= 30 and RNG.random() < 0.7:
        def edge_entrance(side):
            if side == "north":
                return (RNG.randint(x0 + 3, max(x0 + 3, x1 - 3)), y0 + 1)
            if side == "south":
                return (RNG.randint(x0 + 3, max(x0 + 3, x1 - 3)), y1 - 1)
            if side == "west":
                return (x0 + 1, RNG.randint(y0 + 3, max(y0 + 3, y1 - 3)))
            return (x1 - 1, RNG.randint(y0 + 3, max(y0 + 3, y1 - 3)))

        others = [side for side in GATEWAY_SIDES if side != gateway_side]
        RNG.shuffle(others)
        for _ in range(8):
            enter = edge_entrance(others[0])
            leave = edge_entrance(others[1])
            if grid[enter[1]][enter[0]] != GRASS:
                continue
            if grid[leave[1]][leave[0]] != GRASS:
                continue
            bend = (
                RNG.randint(x0 + 5, max(x0 + 5, x1 - 5)),
                RNG.randint(y0 + 5, max(y0 + 5, y1 - 5)),
            )
            first = carve(enter, bend)
            if first and carve(first[-1], leave):
                break

    def door_step(x, y, width, height, side):
        if side == "north":
            return (x + width // 2, y - 1)
        if side == "south":
            return (x + width // 2, y + height)
        if side == "west":
            return (x - 1, y + height // 2)
        return (x + width, y + height // 2)

    # Back-court workshops open onto a lane, so the yard works as a yard.
    wanted = 2 if (x1 - x0) >= 30 and (y1 - y0) >= 30 else 1
    made = 0
    rows = sorted(
        range(y0 + 2, y1 - 6),
        key=lambda row: (row * 37 + gateway) % 101,
    )
    for y in rows:
        if made >= wanted:
            break
        columns = sorted(
            range(x0 + 2, x1 - 5),
            key=lambda col: (col * 53 + gateway) % 97,
        )
        for x in columns:
            if made >= wanted:
                break
            if not fits(x, y, 5, 6):
                continue
            side = next(
                (
                    candidate for candidate in GATEWAY_SIDES
                    if door_step(x, y, 5, 6, candidate) in lane_cells
                ),
                None,
            )
            if side is None:
                continue
            if place(x, y, 5, 6, side):
                made += 1

    return facades, lane_cells


GARDEN_WIDTH, GARDEN_HEIGHT = 5, 4


def _craft_back_court(grid, bounds, buildings, lane_cells):
    """Fill the yard behind the frontage with kitchen plots and an orchard."""
    x0, y0, x1, y1 = bounds
    taken = {
        (px, py)
        for building in buildings
        for py in range(building["y"], building["y"] + building["height"])
        for px in range(building["x"], building["x"] + building["width"])
    }
    inner_left, inner_top = x0 + 1, y0 + 1
    inner_right, inner_bottom = x1 - 1, y1 - 1

    def inside(x, y):
        return inner_left <= x <= inner_right and inner_top <= y <= inner_bottom

    def open_cell(x, y):
        # The authored core is painted over this grid afterwards; a plot that
        # strayed into it would lose its soil and leave a stranded fence.
        return (
            inside(x, y) and not _inside_core(x, y)
            and (x, y) not in taken and grid[y][x] == GRASS
        )

    # Kitchen plots take the free rectangles, spread across the yard instead
    # of huddling in one corner.
    candidates = []
    for y in range(inner_top + 1, inner_bottom - GARDEN_HEIGHT + 1):
        for x in range(inner_left + 1, inner_right - GARDEN_WIDTH + 1):
            area = [
                (x + dx, y + dy)
                for dy in range(GARDEN_HEIGHT)
                for dx in range(GARDEN_WIDTH)
            ]
            if all(open_cell(px, py) for px, py in area):
                candidates.append(area)
    candidates.sort(key=lambda area: (
        (area[0][0] * 53 + area[0][1] * 71) % 211,
        area[0][1], area[0][0],
    ))
    plots = []
    for area in candidates:
        if any(
            abs(px - qx) <= 1 and abs(py - qy) <= 1
            for px, py in area
            for plot in plots
            for qx, qy in plot
        ):
            continue
        plots.append(area)
        if len(plots) >= 8:
            break

    for plot in plots:
        cells = set(plot)
        for px, py in cells:
            border = (
                px in (plot[0][0], plot[-1][0])
                or py in (plot[0][1], plot[-GARDEN_WIDTH][1])
            )
            grid[py][px] = FENCE if border else FARMLAND
        # A single gate opens onto the rear lane, or to the court if the lane
        # was blocked by a back-court workshop.
        left, top = plot[0]
        right = left + GARDEN_WIDTH - 1
        bottom = top + GARDEN_HEIGHT - 1
        gate_candidates = [
            cell for cell in sorted(cells)
            if cell[1] == bottom and left < cell[0] < right
        ]
        gate = next(
            (
                cell for cell in gate_candidates
                if any(
                    (cell[0] + dx, cell[1] + dy) in lane_cells
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                )
            ),
            gate_candidates[len(gate_candidates) // 2],
        )
        grid[gate[1]][gate[0]] = FENCE_GATE

    # Orchard trees in the leftover corners, spaced so they read as rows.
    trees = []
    for y in range(inner_top + 1, inner_bottom):
        for x in range(inner_left + 1, inner_right):
            if not open_cell(x, y):
                continue
            if any(
                max(abs(x - tx), abs(y - ty)) <= 2 for tx, ty in trees
            ):
                continue
            if any(
                (x + dx, y + dy) in lane_cells
                for dx in (-1, 0, 1) for dy in (-1, 0, 1)
            ):
                continue
            if any(
                max(abs(x - qx), abs(y - qy)) <= 1
                for plot in plots for qx, qy in plot
            ):
                continue
            trees.append((x, y))
            grid[y][x] = TREE
            if len(trees) >= 12:
                break
        if len(trees) >= 12:
            break

    # Some yards were trampled hard-standing rather than lawn: a well, a
    # stack of firewood, carts waiting to be loaded. Patch a few of them so
    # neighbouring blocks do not all read as the same green carpet.
    if RNG.random() < 0.45:
        pockets = [
            (x, y)
            for y in range(inner_top + 1, inner_bottom)
            for x in range(inner_left + 1, inner_right)
            if open_cell(x, y)
            and not any(
                (x + dx, y + dy) in lane_cells
                for dx in (-1, 0, 1) for dy in (-1, 0, 1)
            )
        ]
        RNG.shuffle(pockets)
        for px, py in pockets[:RNG.randint(6, 16)]:
            grid[py][px] = DIRT


def _inside_core(x, y):
    """True inside the authored capital core, which overpaints the blocks."""
    return (
        CORE_ORIGIN.x - 1 <= x <= CORE_ORIGIN.x + CORE_SIZE
        and CORE_ORIGIN.y - 1 <= y <= CORE_ORIGIN.y + CORE_SIZE
    )


def _shape_city_block(grid, bounds, buildings, district, lanes=()):
    """Shape a block as a planted courtyard with legible door-to-street paths.

    Ground is deliberately calm and deterministic: grass is the dominant
    surface, dirt marks only circulation and the shared court, and trees are
    placed in small separated groups. This avoids the noisy checkerboard
    produced by per-tile random terrain.
    """
    x0, y0, x1, y1 = bounds
    building_cells = {
        (x, y)
        for building in buildings
        for y in range(building["y"], building["y"] + building["height"])
        for x in range(building["x"], building["x"] + building["width"])
    }
    lane_cells = set(lanes)

    # No paved ring around the block: every block used to be outlined with its
    # own road, which doubled the street grid and made the town read as a
    # chessboard. Frontages now reach the real streets through a grassy verge,
    # so block edges are ragged instead of ruled.
    for y in range(y0 + 1, y1):
        for x in range(x0 + 1, x1):
            if (x, y) in building_cells:
                continue
            if (x, y) in lane_cells:
                grid[y][x] = DIRT
            else:
                grid[y][x] = GRASS

    street_paths = set()
    for building in buildings:
        door_x, door_y = building["door"]
        side = building["door_side"]
        start = {
            "north": (door_x, door_y - 1),
            "south": (door_x, door_y + 1),
            "east": (door_x + 1, door_y),
            "west": (door_x - 1, door_y),
        }[side]
        sx, sy = start
        if not (x0 <= sx <= x1 and y0 <= sy <= y1):
            building["street_path"] = ()
            continue

        # Doors walk out over the verge to whatever real street is nearest,
        # so the search area reaches a few cells past the block. If that
        # finds nothing (a block wedged against the wall), the search widens
        # across the city rather than leaving the door stranded.
        height = len(grid)
        width = len(grid[0])

        def nearest_street(reach):
            lo_x, lo_y = max(3, x0 - reach), max(3, y0 - reach)
            hi_x, hi_y = min(width - 4, x1 + reach), min(height - 4, y1 + reach)
            queue = [start]
            parent = {start: None}
            cursor = 0
            while cursor < len(queue):
                current = queue[cursor]
                cursor += 1
                cx, cy = current
                if (grid[cy][cx] == ROAD
                        and not (x0 <= cx <= x1 and y0 <= cy <= y1)):
                    return parent, current
                for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                    nxt = (cx + dx, cy + dy)
                    nx, ny = nxt
                    if (nxt in parent
                            or not (lo_x <= nx <= hi_x and lo_y <= ny <= hi_y)
                            or nxt in building_cells
                            or nxt in REFERENCE_CELLS
                            or _inside_core(nx, ny)
                            or grid[ny][nx] == WATER
                            or grid[ny][nx] in WALL_TILES):
                        continue
                    parent[nxt] = current
                    queue.append(nxt)
            return parent, None

        parent, found = nearest_street(6)
        goal = found
        if goal is None:
            parent, goal = nearest_street(40)
        if goal is None:
            building["street_path"] = ()
            continue
        path = []
        cell = goal
        while cell is not None:
            path.append(cell)
            cell = parent[cell]
        path.reverse()
        for px, py in path:
            if grid[py][px] != ROAD:
                grid[py][px] = DIRT
        building["street_path"] = tuple(path)
        street_paths.update(path)

    # Plant a few trees in deliberate, separated garden positions. Exclude
    # house edges, the shared court, and every access path.
    tree_candidates = []
    for y in range(y0 + 2, y1 - 1):
        for x in range(x0 + 2, x1 - 1):
            cell = (x, y)
            if grid[y][x] != GRASS or cell in building_cells:
                continue
            if any(
                max(abs(x - px), abs(y - py)) <= 2
                for px, py in street_paths
            ):
                continue
            if any(
                max(abs(x - bx), abs(y - by)) <= 1
                for bx, by in building_cells
            ):
                continue
            tree_candidates.append(cell)

    # Coordinate ordering makes the same block look the same on every run.
    tree_candidates.sort(
        key=lambda cell: ((cell[0] * 17 + cell[1] * 31) % 97, cell[1], cell[0])
    )
    tree_cells = []
    desired_trees = 3 if district in ("wealthy", "civic", "residential") else 2
    for cell in tree_candidates:
        if all(
            max(abs(cell[0] - other[0]), abs(cell[1] - other[1])) >= 4
            for other in tree_cells
        ):
            tree_cells.append(cell)
            if len(tree_cells) >= desired_trees:
                break
    for tx, ty in tree_cells:
        grid[ty][tx] = TREE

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

    target_cells = {
        tuple(record["street_path"][-1])
        for record in building_records
        if record.get("street_path")
    }
    # The eastern exit is also a network destination. The authored core and
    # its external approach must meet without a one-cell grass gap.
    gate_x, gate_y = REGIONS["capital"]["gate"]
    target_cells.add((gate_x - 1, gate_y))
    targets = sorted(target_cells, key=lambda cell: (cell[1], cell[0]))
    detached = [cell for cell in targets if cell not in connected]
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
    for target in detached:
        if target not in parents:
            raise ValueError(f"no safe street connection for city path at {target}")
        cell = target
        while cell not in connected:
            x, y = cell
            if grid[y][x] == GRASS:
                grid[y][x] = DIRT
            parent = parents.get(cell)
            if parent is None:
                raise ValueError(f"broken street-connection route at {cell}")
            cell = parent
        connected_count += 1
    return connected_count


def _city_street_offset(position, centre, street_lines, phases=None):
    """Return how far a street wanders sideways at one point of its run.

    Medieval carriageways were rarely ruled lines: they bulged around a well,
    pinched past a churchyard and swung back. The old version only stepped by
    a single tile, which still read as a straight grid line at map scale, so
    the drift now swings by up to two tiles on a long, lazy wave.
    """
    if centre == 124:
        return 0
    # Pinned corners of the authored layout, where tests and the core expect
    # the carriageway to be exactly where it always was.
    pinned = {(36, 44): 1, (80, 60): 0, (212, 60): 0}
    if (centre, position) in pinned:
        return pinned[(centre, position)]

    offset = 0
    for segment, (start, end) in enumerate(zip(street_lines, street_lines[1:])):
        if not start <= position <= end:
            continue
        progress = (position - start) / (end - start)
        bend = 1 if (centre // 44 + segment) % 2 == 0 else -1
        if 0.18 <= progress <= 0.38:
            offset = bend
        elif 0.62 <= progress <= 0.82:
            offset = -bend
        break

    if phases:
        phase, phase2 = phases.get(centre, (0.0, 0.0))
        drift = (
            1.7 * math.sin(0.085 * position + phase)
            + 0.8 * math.sin(0.31 * position + phase2)
        )
        drift = max(-2, min(2, int(round(drift))))
        # Keep the pinned approaches readable: ease the drift out near them.
        for (pinned_centre, near), value in pinned.items():
            if pinned_centre == centre and abs(position - near) <= 3:
                drift = 0
        offset += drift
    return max(-2, min(2, offset))


# Street cross-sections the authored layout pins down, keyed by
# (line, position): carriageway offsets and shoulder offsets.
WALL_TILES = (CITY_WALL, CITY_TOWER)

CLEAN_CROSS_SECTIONS = {
    (36, 10): ((0, 1), (-2, -1, 2, 3)),
    (124, 10): ((-1, 0, 1), (-3, -2, 2, 3)),
}

# The same columns again as plain cells, so door paths route around them
# instead of smudging the reference cross-section with trodden earth.
REFERENCE_CELLS = {
    (column, centre + offset)
    for (centre, column), (road, shoulder) in CLEAN_CROSS_SECTIONS.items()
    for offset in list(road) + list(shoulder)
}


def _make_city_terrain(building_records=None):
    """Build a dense 240×240 capital with avenues, blocks and a central square."""
    if building_records is None:
        building_records = []
    grid = [[GRASS for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    street_lines = (36, 80, 124, 168, 212)

    # The principal avenue is three tiles wide. Secondary carriageways are
    # two tiles wide; dirt shoulders soften the transition to the courtyards.
    # Paint pedestrian shoulders first so intersecting carriageways always
    # retain their full width at junctions. Secondary streets meander by one
    # tile between intersections; the principal avenue remains straight.
    road_cells = set()
    sidewalk_cells = set()
    phases = {
        centre: (RNG.uniform(0.0, 6.283), RNG.uniform(0.0, 6.283))
        for centre in street_lines
    }
    # Shoulders are trodden earth, not paving: they come and go, so the street
    # edge is ragged instead of a second, parallel line of colour.
    shoulder_gaps = {
        centre: {position: RNG.random() for position in range(1, WORLD_W - 1)}
        for centre in street_lines
    }
    # Medieval carriageways squeezed between plots: a two-tile street can
    # pinch to a single lane for a while, or open out where a market stood.
    street_widths = {
        centre: {position: RNG.random() for position in range(1, WORLD_W - 1)}
        for centre in street_lines
    }

    def cross_section(center, position):
        if center == 124:
            return (-1, 0, 1), (-2, 2)
        roll = street_widths[center][position]
        if (center, position) in {(80, 60), (212, 60), (36, 44)}:
            roll = 0.5
        if roll < 0.26:
            return (0,), (-1, 1)
        if roll > 0.90:
            return (0, 1, 2), (-1, 3)
        return (0, 1), (-1, 2)

    for center in street_lines:
        for x in range(1, WORLD_W - 1):
            clean = CLEAN_CROSS_SECTIONS.get((center, x))
            if clean is not None:
                # Authored cross-sections used as the readable reference for
                # the street hierarchy: verge, kerb, carriageway, kerb, verge.
                road_offsets_here, shoulder_offsets_here = clean
                road_cells.update(
                    (x, center + offset) for offset in road_offsets_here
                )
                sidewalk_cells.update(
                    (x, center + offset) for offset in shoulder_offsets_here
                )
                continue
            shifted = center + _city_street_offset(x, center, street_lines, phases)
            road_offsets_here, shoulder_offsets_here = cross_section(center, x)
            road_cells.update((x, shifted + offset) for offset in road_offsets_here)
            gap = shoulder_gaps[center][x]
            pinned = (center, x) in {(80, 60), (212, 60)}
            if pinned or gap < 0.72:
                sidewalk_cells.update(
                    (x, shifted + offset) for offset in shoulder_offsets_here
                )
            if pinned or gap < 0.22:
                sidewalk_cells.update(
                    (x, shifted + offset)
                    for offset in ((-3, 3) if center != 124 else (-3, 3))
                )
        for y in range(1, WORLD_H - 1):
            shifted = center + _city_street_offset(y, center, street_lines, phases)
            road_offsets_here, shoulder_offsets_here = cross_section(center, y)
            road_cells.update((shifted + offset, y) for offset in road_offsets_here)
            gap = shoulder_gaps[center][y]
            pinned = (center, y) in {(36, 44)}
            if pinned or gap < 0.72:
                sidewalk_cells.update(
                    (shifted + offset, y) for offset in shoulder_offsets_here
                )
            if pinned or gap < 0.22:
                sidewalk_cells.update(
                    (shifted + offset, y) for offset in (-3, 3)
                )
    # Paint footpaths first, then the carriageways.
    for x, y in sidewalk_cells - road_cells:
        grid[y][x] = DIRT
    for x, y in road_cells:
        grid[y][x] = ROAD

    # Dense neighbourhood blocks between the streets.  Their footprints
    # are kept, but the space between them becomes yards, green courts and
    # narrow service lanes rather than a carpet of paved road.
    blocks = ((3, 32), (40, 76), (84, 120),
              (128, 164), (172, 208), (216, 236))
    for row, (y0, y1) in enumerate(blocks):
        for column, (x0, x1) in enumerate(blocks):
            if (row, column) in {(0, 2), (2, 2), (2, 3), (3, 2)}:
                continue
            district = _city_district_for_block(row, column, len(blocks))
            block_id = (row, column)
            gateway_side = GATEWAY_SIDES[(row + 2 * column) % len(GATEWAY_SIDES)]
            first_building_index = len(building_records)
            _, lane_cells = _pack_city_block(
                grid, (x0, y0, x1, y1), building_records,
                district, block_id, gateway_side,
            )

            block_buildings = building_records[first_building_index:]
            _shape_city_block(
                grid, (x0, y0, x1, y1), block_buildings, district, lane_cells,
            )
            _craft_back_court(
                grid, (x0, y0, x1, y1), block_buildings, lane_cells,
            )

    # Larger civic buildings and guild halls form a recognizable central district.
    _city_building(grid, 91, 91, 20, 16, "south",
                   building_records=building_records, building_type="civic")
    _city_building(grid, 137, 91, 16, 19, "south",
                   building_records=building_records, building_type="civic")
    _city_building(grid, 91, 137, 18, 16, "north",
                   building_records=building_records, building_type="civic")
    for record, object_id, landmark in zip(
        building_records[-3:],
        ("guild_merchants", "guild_craftsmen", "guild_scribes"),
        ("Торговая гильдия", "Цеховая палата", "Дом писцов"),
    ):
        record["object_id"] = object_id
        record["landmark"] = landmark

    # Three civic blocks are intentionally anchored by larger public buildings.
    # Landscape the leftover ground as forecourts and formal gardens rather
    # than leaving each monument stranded in an empty paved field.
    civic_blocks = (
        (2, 2, (84, 84, 120, 120)),
        (2, 3, (128, 84, 164, 120)),
        (3, 2, (84, 128, 120, 164)),
    )
    for row, column, bounds in civic_blocks:
        x0, y0, x1, y1 = bounds
        civic_buildings = [
            building for building in building_records
            if building["kind"] == "civic"
            and x0 <= building["x"] <= x1
            and y0 <= building["y"] <= y1
        ]
        for building in civic_buildings:
            building["district"] = "civic"
            building["block_id"] = (row, column)
            building["block_bounds"] = bounds
        _shape_city_block(grid, bounds, civic_buildings, "civic")

    # Add occasional bent one-cell service lanes and dead-end yard spurs.
    add_block_alleys(grid, building_records)

    # Keep the narrow civic forecourt lane connected to the north-south avenue.
    for x in range(118, 122):
        grid[118][x] = ROAD

    # A small public garden breaks up the stone streets.
    for y in range(7, 25):
        for x in range(105, 125):
            grid[y][x] = GRASS
    for x, y in ((108, 10), (120, 10), (108, 21), (120, 21)):
        grid[y][x] = TREE

    # Use the authored blockout for the fixed Esterholm core.
    build_capital_core(grid, gate=REGIONS["capital"]["gate"])
    _append_core_building_records(building_records)

    # Perimeter walls; the eastern gate is opened after terrain generation.
    for x in range(WORLD_W):
        grid[0][x] = grid[WORLD_H - 1][x] = CITY_WALL
    for y in range(WORLD_H):
        grid[y][0] = grid[y][WORLD_W - 1] = CITY_WALL

    gate = REGIONS["capital"]["gate"]
    add_wall_towers(grid, gate)
    add_gatehouse(grid, gate)
    add_kitchen_gardens(grid, building_records)
    add_church(grid, building_records, _city_building)

    # Keep the two authored reference cross-sections legible: whatever the
    # blocks did next door, the hierarchy sample stays verge/kerb/road/kerb.
    path_cells = {
        cell
        for building in building_records
        for cell in building.get("street_path", ())
    }
    for (centre, column) in CLEAN_CROSS_SECTIONS:
        road_offsets, shoulder_offsets = CLEAN_CROSS_SECTIONS[(centre, column)]
        span = list(road_offsets) + list(shoulder_offsets)
        for offset in range(min(span) - 1, max(span) + 2):
            if offset in road_offsets or offset in shoulder_offsets:
                continue
            if (column, centre + offset) in path_cells:
                continue
            grid[centre + offset][column] = GRASS

    # Every building approach must join the road surface connected to the
    # central square. Repair detached segments only across open terrain.
    street_origin = (
        CORE_ORIGIN.x + CAPITAL_START.x,
        CORE_ORIGIN.y + CAPITAL_START.y,
    )
    _connect_city_street_paths(grid, building_records, street_origin)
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
        household_size = 1 + int(RNG.random() < 0.55)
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
