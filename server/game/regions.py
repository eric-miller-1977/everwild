"""Generation and routing for the arctic, desert, marsh and capital regions."""
from math import atan2, cos, hypot, pi, sin

from config import (
    DESERT_ROCK, DIRT, DOOR, DUNE, FENCE_GATE, FLOOR, FURNITURE, GRASS, HOUSE, ICE, MUD, REGION_GATE,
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


CITY_CENTER = (120, 120)
CITY_INNER_WALL_RADIUS = 24
CITY_MIDDLE_WALL_RADIUS = 92
CITY_CASTLE_CLEARANCE = (96, 96, 144, 144)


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
    if width < 6 or height < 6:
        return None
    margin = CORE_BUILDING_CLEARANCE
    core_left = CORE_ORIGIN.x - margin
    core_top = CORE_ORIGIN.y - margin
    core_right = CORE_ORIGIN.x + CORE_SIZE - 1 + margin
    core_bottom = CORE_ORIGIN.y + CORE_SIZE - 1 + margin
    if (x <= core_right and x + width - 1 >= core_left
            and y <= core_bottom and y + height - 1 >= core_top):
        return None
    castle_left, castle_top, castle_right, castle_bottom = CITY_CASTLE_CLEARANCE
    if (building_type != "castle"
            and x <= castle_right and x + width - 1 >= castle_left
            and y <= castle_bottom and y + height - 1 >= castle_top):
        return None
    cx, cy = CITY_CENTER
    if building_type != "castle":
        for py in range(y, y + height):
            for px in range(x, x + width):
                distance = hypot(px - cx, py - cy)
                if (distance < CITY_INNER_WALL_RADIUS - 4
                        or abs(distance - CITY_INNER_WALL_RADIUS) <= 3
                        or abs(distance - CITY_MIDDLE_WALL_RADIUS) <= 3):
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
    three_room_kinds = {"residential", "civic", "barracks", "tavern", "castle"}
    make_three = (
        kind in three_room_kinds
        or (kind == "workshop" and width >= 12 and height >= 12)
    )
    make_two = kind in {
        "residential", "shop", "workshop", "civic", "barracks", "tavern", "castle",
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
        "castle": (
            (("table", True), ("chair", True), ("bookcase", True),
             ("wardrobe", True), ("rug", False)),
            (("hearth", True), ("bed", True), ("wardrobe", True),
             ("table", True), ("mat", False)),
            (("bookcase", True), ("table", True), ("chair", True),
             ("bench", True), ("rug", False)),
        ),
    }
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


def _city_district_for_block(bounds):
    """Assign city classes by distance and direction from the castle."""
    x0, y0, x1, y1 = bounds
    cx, cy = CITY_CENTER
    dx = (x0 + x1) / 2 - cx
    dy = (y0 + y1) / 2 - cy
    distance = hypot(dx, dy)
    angle = atan2(dy, dx)

    if distance >= 98:
        return "poor"
    if 70 <= distance < 82:
        return "mixed" if dx < 0 else "artisan"
    if dx >= 0 and dy < 0:
        return "wealthy"
    if dx < 0 and dy < 0:
        return "civic"
    if dx < 0 and dy >= 0:
        return "residential"
    return "artisan"


def _shape_city_block(grid, bounds, buildings, district):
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

    # Keep a continuous paved perimeter. The inside is a coherent green court,
    # not a random mix of grass and dirt.
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if (x, y) in building_cells:
                continue
            grid[y][x] = GRASS

    # A modest shared hard-standing gives each block a visible centre.
    court_cx = (x0 + x1) // 2
    court_cy = (y0 + y1) // 2
    for y in range(court_cy - 1, court_cy + 2):
        for x in range(court_cx - 2, court_cx + 3):
            if (x0 < x < x1 and y0 < y < y1
                    and (x, y) not in building_cells):
                grid[y][x] = DIRT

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

        queue = [start]
        parent = {start: None}
        if side == "north":
            goals = {(x, y0) for x in range(x0, x1 + 1)}
        elif side == "south":
            goals = {(x, y1) for x in range(x0, x1 + 1)}
        elif side == "east":
            goals = {(x1, y) for y in range(y0, y1 + 1)}
        else:
            goals = {(x0, y) for y in range(y0, y1 + 1)}

        goal = None
        cursor = 0
        while cursor < len(queue):
            current = queue[cursor]
            cursor += 1
            if current in goals:
                goal = current
                break
            cx, cy = current
            for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                nxt = (cx + dx, cy + dy)
                nx, ny = nxt
                if (nxt in parent
                        or not (x0 <= nx <= x1 and y0 <= ny <= y1)
                        or nxt in building_cells):
                    continue
                parent[nxt] = current
                queue.append(nxt)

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
            if px in (x0, x1) or py in (y0, y1):
                grid[py][px] = ROAD
            else:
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
    desired_trees = 4 if district in ("wealthy", "civic", "residential") else 3 if district in ("artisan", "mixed") else 2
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
    """Scatter non-blocking street and courtyard details by neighbourhood."""
    props = {
        "poor": ("barrel", "crate", "woodpile", "notice_board"),
        "artisan": ("cart", "woodpile", "barrel", "crate", "bench"),
        "wealthy": ("lamp_post", "flower_bed", "bench", "plant"),
        "residential": ("well", "flower_bed", "bench", "plant"),
        "mixed": ("notice_board", "barrel", "bench", "plant"),
        "civic": ("lamp_post", "flower_bed", "bench", "notice_board"),
    }
    groups = {}
    for building in level.city_buildings:
        block_id = building.get("block_id")
        if block_id is not None:
            groups.setdefault(block_id, []).append(building)

    used = {
        (item["x"], item["y"])
        for item in level.city_furniture
        if isinstance(item.get("x"), int) and isinstance(item.get("y"), int)
    }
    used.update(
        (entity.x, entity.y)
        for entity in level.entities if entity.hp > 0
    )
    for _block_id, buildings in groups.items():
        x0, y0, x1, y1 = buildings[0]["block_bounds"]
        district = buildings[0]["district"]
        building_cells = {
            (x, y)
            for building in buildings
            for y in range(building["y"], building["y"] + building["height"])
            for x in range(building["x"], building["x"] + building["width"])
        }
        candidates = [
            (x, y)
            for y in range(y0 + 1, y1)
            for x in range(x0 + 1, x1)
            if level.grid[y][x] in (GRASS, DIRT)
            and (x, y) not in building_cells
            and (x, y) not in used
        ]
        RNG.shuffle(candidates)
        palette = props.get(district, props["mixed"])
        placed = []
        for _ in range(RNG.randint(3, 5)):
            choice_index = next((
                index for index, cell in enumerate(candidates)
                if all(
                    max(abs(cell[0] - other[0]), abs(cell[1] - other[1])) >= 3
                    for other in placed
                )
            ), None)
            if choice_index is None:
                break
            x, y = candidates.pop(choice_index)
            prop_type = palette[len(placed) % len(palette)]
            level.city_furniture.append({
                "type": prop_type, "x": x, "y": y,
                "building_id": None, "room_id": -1,
                "blocking": False, "outdoor": True,
                "district": district,
            })
            used.add((x, y))
            placed.append((x, y))


def _city_wall_radius(radius, angle):
    """Return a slightly irregular curtain-wall radius."""
    return radius + 1.25 * sin(4 * angle) + 0.65 * sin(7 * angle + 0.4)


def _paint_city_wall_ring(grid, radius, gate_angles):
    """Paint an opaque stone curtain, leaving broad openings at its gates."""
    cx, cy = CITY_CENTER
    extent = radius + 4
    for y in range(max(1, cy - extent), min(WORLD_H - 1, cy + extent + 1)):
        for x in range(max(1, cx - extent), min(WORLD_W - 1, cx + extent + 1)):
            dx, dy = x - cx, y - cy
            distance = hypot(dx, dy)
            angle = atan2(dy, dx)
            if abs(distance - _city_wall_radius(radius, angle)) > 1.35:
                continue
            if any(
                abs((angle - gate + pi) % (2 * pi) - pi) * radius <= 4.0
                for gate in gate_angles
            ):
                continue
            if grid[y][x] not in (HOUSE, FLOOR, DOOR, FURNITURE):
                grid[y][x] = HOUSE


def _paint_city_ring_road(grid, radius, phase):
    """Lay a narrow, subtly winding road around the castle."""
    cx, cy = CITY_CENTER
    extent = radius + 4
    for y in range(max(1, cy - extent), min(WORLD_H - 1, cy + extent + 1)):
        for x in range(max(1, cx - extent), min(WORLD_W - 1, cx + extent + 1)):
            dx, dy = x - cx, y - cy
            angle = atan2(dy, dx)
            target = radius + 1.6 * sin(3 * angle + phase)
            if abs(hypot(dx, dy) - target) > 0.9:
                continue
            if grid[y][x] not in (HOUSE, FLOOR, DOOR, FURNITURE):
                grid[y][x] = ROAD


def _paint_city_defences(grid):
    """Build the castle ward, the walled high town, and their winding streets."""
    cx, cy = CITY_CENTER
    inner_gates = (0, pi / 2, pi, 3 * pi / 2)
    outer_gates = tuple(index * pi / 4 for index in range(8))

    _paint_city_wall_ring(grid, CITY_INNER_WALL_RADIUS, inner_gates)
    _paint_city_wall_ring(grid, CITY_MIDDLE_WALL_RADIUS, outer_gates)

    # Eight spokes form the old roads between gates and boroughs. They gently
    # bend instead of creating a modern, ruler-straight grid.
    for index, angle in enumerate(outer_gates):
        start = 12 if index % 2 == 0 else CITY_INNER_WALL_RADIUS + 7
        ux, uy = cos(angle), sin(angle)
        px, py = -uy, ux
        for distance in range(start, 119):
            bend = 1.8 * sin(distance / 13.0 + index * 1.7)
            for lateral in (-1, 0, 1):
                x = round(cx + ux * distance + px * (bend + lateral))
                y = round(cy + uy * distance + py * (bend + lateral))
                if 1 <= x < WORLD_W - 1 and 1 <= y < WORLD_H - 1:
                    if grid[y][x] not in (HOUSE, FLOOR, DOOR, FURNITURE):
                        grid[y][x] = ROAD

    # Broken ring roads connect neighbouring spokes and form irregular blocks.
    for radius, phase in ((36, 0.2), (58, 0.9), (78, 0.4), (106, 1.3)):
        _paint_city_ring_road(grid, radius, phase)

    # The gate throat is kept fully walkable through the entire wall thickness.
    for radius, gates in (
        (CITY_INNER_WALL_RADIUS, inner_gates),
        (CITY_MIDDLE_WALL_RADIUS, outer_gates),
    ):
        for angle in gates:
            gate_radius = _city_wall_radius(radius, angle)
            ux, uy = cos(angle), sin(angle)
            px, py = -uy, ux
            for distance in range(round(gate_radius - 4), round(gate_radius + 5)):
                for lateral in range(-3, 4):
                    x = round(cx + ux * distance + px * lateral)
                    y = round(cy + uy * distance + py * lateral)
                    if 1 <= x < WORLD_W - 1 and 1 <= y < WORLD_H - 1:
                        if grid[y][x] not in (HOUSE, FLOOR, DOOR, FURNITURE):
                            grid[y][x] = ROAD
            gx = round(cx + ux * gate_radius)
            gy = round(cy + uy * gate_radius)
            grid[gy][gx] = FENCE_GATE


def _repair_city_building_paths(grid, buildings):
    """Connect each generated doorway to a nearby road without crossing walls."""
    for building in buildings:
        if building.get("block_id") is None and building.get("kind") != "castle":
            continue
        door_x, door_y = building["door"]
        side = building["door_side"]
        start = {
            "north": (door_x, door_y - 1),
            "south": (door_x, door_y + 1),
            "east": (door_x + 1, door_y),
            "west": (door_x - 1, door_y),
        }[side]
        sx, sy = start
        if not (1 <= sx < WORLD_W - 1 and 1 <= sy < WORLD_H - 1):
            building["street_path"] = ()
            continue
        if grid[sy][sx] not in WALKABLE:
            building["street_path"] = ()
            continue

        queue = [start]
        parents = {start: None}
        goal = None
        cursor = 0
        while cursor < len(queue):
            current = queue[cursor]
            cursor += 1
            x, y = current
            if current != start and grid[y][x] in (ROAD, FENCE_GATE):
                goal = current
                break
            if len(parents) > 4000:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nxt = (x + dx, y + dy)
                nx, ny = nxt
                if (nxt in parents
                        or not (1 <= nx < WORLD_W - 1 and 1 <= ny < WORLD_H - 1)
                        or grid[ny][nx] not in WALKABLE):
                    continue
                parents[nxt] = current
                queue.append(nxt)

        if goal is None:
            building["street_path"] = ()
            continue
        path = []
        cell = goal
        while cell is not None:
            path.append(cell)
            cell = parents[cell]
        path.reverse()
        for px, py in path[:-1]:
            if grid[py][px] == GRASS:
                grid[py][px] = DIRT
        building["street_path"] = tuple(path)


def _make_city_terrain(building_records=None):
    """Build Esterholm around a castle, a walled high town and an outer borough."""
    if building_records is None:
        building_records = []
    grid = [[GRASS for _ in range(WORLD_W)] for _ in range(WORLD_H)]

    # The underlying building plots are deliberately offset within their blocks;
    # the streets themselves are radial, curved and connected by broken rings.
    blocks = ((3, 32), (40, 76), (84, 120),
              (128, 164), (172, 208), (216, 236))
    castle_clearance = CITY_CASTLE_CLEARANCE
    core_clearance = (
        CORE_ORIGIN.x - CORE_BUILDING_CLEARANCE,
        CORE_ORIGIN.y - CORE_BUILDING_CLEARANCE,
        CORE_ORIGIN.x + CORE_SIZE - 1 + CORE_BUILDING_CLEARANCE,
        CORE_ORIGIN.y + CORE_SIZE - 1 + CORE_BUILDING_CLEARANCE,
    )
    reserved_rects = (
        castle_clearance,
        core_clearance,
        (84, 40, 120, 76),   # library quarter
        (40, 84, 76, 120),   # museum quarter
        (128, 40, 164, 76),  # guild quarter
    )

    for row, (y0, y1) in enumerate(blocks):
        for column, (x0, x1) in enumerate(blocks):
            bounds = (x0, y0, x1, y1)
            if any(
                x0 <= rx1 and x1 >= rx0 and y0 <= ry1 and y1 >= ry0
                for rx0, ry0, rx1, ry1 in reserved_rects
            ):
                continue
            if hypot((x0 + x1) / 2 - CITY_CENTER[0],
                     (y0 + y1) / 2 - CITY_CENTER[1]) > 116:
                continue
            district = _city_district_for_block(bounds)
            # Four-by-four lots in full blocks, three-by-three in medium
            # blocks, and compact pairs along the map edge. One-tile service
            # alleys remain between houses so entrances stay connected.
            x_slots = [x0 + 1, x0 + 10]
            if x1 - x0 >= 24:
                x_slots.append(x0 + 19)
            if x1 - x0 >= 34:
                x_slots.append(x0 + 28)
            y_slots = [(y0 + 1, "north"), (y0 + 10, "south")]
            if y1 - y0 >= 24:
                y_slots.append((y0 + 19, "north"))
            if y1 - y0 >= 34:
                y_slots.append((y0 + 28, "south"))

            slots = [
                (bx, by, facing)
                for by, facing in y_slots
                for bx in x_slots
            ]
            first_building_index = len(building_records)
            for slot_index, (bx, by, facing) in enumerate(RNG.sample(slots, len(slots))):
                # Narrow footprints and alternating entrances create a dense
                # but passable medieval lane network inside each block.
                if district == "poor":
                    building_type = (
                        "shop" if slot_index % 7 == 0 else
                        "workshop" if slot_index % 4 == 2 else "residential"
                    )
                    width, height = 8, RNG.randint(7, 8)
                elif district == "artisan":
                    building_type = (
                        "workshop" if slot_index % 4 in (0, 2) else
                        "shop" if slot_index % 4 == 1 else "residential"
                    )
                    width, height = 8, RNG.randint(7, 8)
                elif district == "wealthy":
                    building_type = (
                        "shop" if slot_index % 5 == 0 else "residential"
                    )
                    width, height = 8, RNG.randint(7, 8)
                else:
                    building_type = (
                        "workshop" if slot_index == 0 and district == "mixed"
                        else "shop" if slot_index % 7 == 1
                        else "residential"
                    )
                    width, height = 8, RNG.randint(7, 8)

                if any(
                    grid[py][px] != GRASS
                    for py in range(by, by + height)
                    for px in range(bx, bx + width)
                ):
                    continue
                building = _city_building(
                    grid, bx, by, width, height, facing,
                    building_records=building_records, building_type=building_type,
                )
                if building is not None:
                    building["district"] = district
                    building["block_id"] = (row, column)
                    building["block_bounds"] = bounds

            block_buildings = building_records[first_building_index:]
            if block_buildings:
                _shape_city_block(grid, bounds, block_buildings, district)

    # Cultural and trade institutions line the inner face of the high town.
    landmarks = (
        ("city_library", 87, 46, 17, 15, "south", (1, 2), (84, 40, 120, 76)),
        ("city_museum", 47, 92, 17, 16, "east", (2, 1), (40, 84, 76, 120)),
        ("city_guildhall", 133, 46, 19, 16, "south", (1, 3), (128, 40, 164, 76)),
    )
    for object_id, x, y, width, height, facing, block_id, bounds in landmarks:
        building = _city_building(
            grid, x, y, width, height, facing,
            building_records=building_records, building_type="civic",
        )
        if building is None:
            raise ValueError(f"Unable to place Esterholm landmark {object_id}")
        building.update({
            "object_id": object_id,
            "landmark": object_id,
            "district": "civic",
            "block_id": block_id,
            "block_bounds": bounds,
        })
        _shape_city_block(grid, bounds, [building], "civic")

    # The keep is centred in the map and has its own rooms and household furniture.
    castle = _city_building(
        grid, 108, 108, 24, 24, "south",
        building_records=building_records, building_type="castle",
    )
    if castle is None:
        raise ValueError("Unable to place Esterholm's central keep")
    castle.update({
        "object_id": "castle_keep",
        "landmark": "castle_keep",
        "district": "castle",
    })

    # Preserve the familiar market square, guild buildings, and east exit,
    # but place this entire authored civic core inside the middle walled ring.
    build_capital_core(grid, gate=REGIONS["capital"]["gate"])
    _append_core_building_records(building_records)
    _paint_city_defences(grid)

    for x in range(WORLD_W):
        grid[0][x] = grid[WORLD_H - 1][x] = HOUSE
    for y in range(WORLD_H):
        grid[y][0] = grid[y][WORLD_W - 1] = HOUSE

    _repair_city_building_paths(grid, building_records)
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
        for index, cell in enumerate(pool):
            distance = abs(cell[0] - ox) + abs(cell[1] - oy)
            if (min_distance <= distance <= max_distance
                    and cell not in occupied):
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
        city_distance = hypot(x - CITY_CENTER[0], y - CITY_CENTER[1])
        entity.city_district = (
            "castle" if city_distance < CITY_INNER_WALL_RADIUS
            else "high_town" if city_distance < CITY_MIDDLE_WALL_RADIUS
            else "slums"
        )
        spawn_position = (x, y)
        if job in CITY_GUARD_PROFESSIONS:
            route = []
            for _ in range(3):
                waypoint = reserve_activity_cell(
                    spawn_position, min_distance=4, max_distance=12,
                    activity_cells=activity_cells,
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

    slum_activity_cells = [
        (x, y)
        for y in range(4, WORLD_H - 4)
        for x in range(4, WORLD_W - 4)
        if level.grid[y][x] == ROAD
        and 98 <= hypot(x - CITY_CENTER[0], y - CITY_CENTER[1]) <= 116
    ]
    RNG.shuffle(slum_activity_cells)
    outlaws = (
        ("Кривой Ганс", "Карманник"),
        ("Три Пальца", "Вор"),
        ("Рудый Кнехт", "Разбойник"),
        ("Морвен", "Воровка"),
        ("Старый Нокс", "Скупщик краденого"),
        ("Бран", "Уличный головорез"),
        ("Лиса", "Плутовка"),
        ("Грим", "Бандит"),
    )
    for name, role in outlaws:
        if not slum_activity_cells:
            break
        position = slum_activity_cells.pop()
        outlaw = add(
            name, "city_bandit", role, char="b",
            position=position, activity_cells=slum_activity_cells,
        )
        if outlaw is not None:
            outlaw.city_district = "slums"
            outlaw.current_task = "промышляет в трущобах"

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
        household_size = 2 + int(RNG.random() < 0.35)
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
            choices = [
                cell for cell in plaza_roads
                if cell not in occupied
                and 2 <= abs(cell[0] - position[0]) + abs(cell[1] - position[1]) <= 5
                and all(
                    max(abs(cell[0] - used[0]), abs(cell[1] - used[1])) >= 2
                    for used in route
                )
            ]
            if not choices:
                break
            waypoint = min(
                choices,
                key=lambda cell: (
                    abs(cell[0] - position[0]) + abs(cell[1] - position[1]),
                    cell[1], cell[0],
                ),
            )
            route.append(waypoint)
            occupied.add(waypoint)
        if len(route) < 2:
            raise ValueError("Unable to create a short visible plaza-pet route")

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
    else:
        _populate(level, region_id)
    return level
