"""Generation and routing for the frostlands, desert, swamp and quarry regions."""
import math

from config import (
    CAVE, DESERT_ROCK, DUNE, GRASS, ICE, MUD, REEDS, REGION_GATE, ROCK, SAND,
    SNOW, SNOW_TREE, SWAMP_TREE, SWAMP_WATER, WALKABLE, WATER,
    WORLD_H, WORLD_W, RNG,
)
from entities import Level, spawn


# This order is clockwise; _rotation_steps uses it to rotate regions.
REGION_SIDES = ("north", "east", "south", "west")
OPPOSITE_SIDE = {
    "north": "south",
    "east": "west",
    "south": "north",
    "west": "east",
}


REGIONS = {
    "frostlands": {
        "name": "Северные пустоши",
        "home_side": "south",
        "ground": SNOW,
        "gate": (WORLD_W // 2, WORLD_H - 1),
        "entry": (WORLD_W // 2, WORLD_H - 2),
        "home_entry": (WORLD_W // 2, 1),
    },
    "desert": {
        "name": "Пылающие пески",
        "home_side": "west",
        "ground": SAND,
        "gate": (0, WORLD_H // 2),
        "entry": (1, WORLD_H // 2),
        "home_entry": (WORLD_W - 2, WORLD_H // 2),
    },
    "swamp": {
        "name": "Топкие болота",
        "home_side": "north",
        "ground": MUD,
        "gate": (WORLD_W // 2, 0),
        "entry": (WORLD_W // 2, 1),
        "home_entry": (WORLD_W // 2, WORLD_H - 2),
    },
    "quarry": {
        "name": "Старые каменоломни",
        "home_side": "east",
        "ground": CAVE,
        "gate": (WORLD_W - 1, WORLD_H // 2),
        "entry": (WORLD_W - 2, WORLD_H // 2),
        "home_entry": (1, WORLD_H // 2),
    },
}

# Derive this from the registry so every region participates in world layout.
REGION_IDS = tuple(REGIONS)


def _rotation_steps(region_id, home_side):
    """Clockwise quarter-turns needed to face the home region."""
    if home_side not in REGION_SIDES:
        raise ValueError(f"Неизвестная сторона дома: {home_side!r}")
    default_side = REGIONS[region_id]["home_side"]
    return (REGION_SIDES.index(home_side)
            - REGION_SIDES.index(default_side)) % len(REGION_SIDES)


def _rotate_position(position, turns, width=WORLD_W, height=WORLD_H):
    if position is None:
        return None
    x, y = position
    for _ in range(turns):
        x, y = height - 1 - y, x
        width, height = height, width
    return (x, y) if isinstance(position, tuple) else [x, y]


def region_entry_for_home_side(region_id, home_side):
    """Return the inner entry cell after orienting a region toward its home."""
    cfg = REGIONS[region_id]
    return _rotate_position(
        cfg["entry"], _rotation_steps(region_id, home_side),
    )


def region_gate_for_home_side(region_id, home_side):
    """Return the border gate after rotating the region toward its home."""
    cfg = REGIONS[region_id]
    return _rotate_position(
        cfg["gate"], _rotation_steps(region_id, home_side),
    )


def heartlands_entry_for_side(side):
    """Return the cell just inside the matching border gate in Heartlands."""
    center = WORLD_W // 2
    middle = WORLD_H // 2
    entries = {
        "north": (center, 1),
        "east": (WORLD_W - 2, middle),
        "south": (center, WORLD_H - 2),
        "west": (1, middle),
    }
    try:
        return entries[side]
    except KeyError as exc:
        raise ValueError(f"Неизвестная сторона мира: {side!r}") from exc


def _rotate_level(level, turns):
    """Rotate a generated region and all stored coordinates clockwise."""
    for _ in range(turns):
        old_w, old_h = level.w, level.h

        def point(position):
            x, y = position
            return old_h - 1 - y, x

        def optional_point(position):
            if position is None:
                return None
            return point(position)

        def rotate_bounds(bounds):
            if bounds is None:
                return None
            x0, y0, x1, y1 = bounds
            corners = (
                point((x0, y0)), point((x0, y1)),
                point((x1, y0)), point((x1, y1)),
            )
            xs = [p[0] for p in corners]
            ys = [p[1] for p in corners]
            return min(xs), min(ys), max(xs), max(ys)

        level.grid = [list(row) for row in zip(*level.grid[::-1])]
        if level.biomes is not None:
            level.biomes = [list(row) for row in zip(*level.biomes[::-1])]
        level.w, level.h = old_h, old_w

        level.player_start = optional_point(level.player_start)
        level.cave_pos = optional_point(level.cave_pos)
        level.up_stair = optional_point(level.up_stair)
        level.down_stair = optional_point(level.down_stair)
        # Only the gate belongs to this map. The destination coordinates
        # belong to the neighboring level and must not rotate with this one.
        level.exits = {
            point(gate): (target, entry)
            for gate, (target, entry) in level.exits.items()
        }
        level.structures = [
            {**structure, "x": point((structure["x"], structure["y"]))[0],
             "y": point((structure["x"], structure["y"]))[1]}
            for structure in level.structures
        ]
        level.crops = {point(position): crop
                       for position, crop in level.crops.items()}
        level.seen = {point(position) for position in level.seen}
        level.villages = [
            (
                *point((village[0], village[1])),
                *rotate_bounds(village[2:6]),
            )
            for village in level.villages
        ]

        for entity in level.entities:
            entity.x, entity.y = point((entity.x, entity.y))
            for attribute in (
                "home", "home_pos", "work_pos", "schedule_target",
                "play_target", "ai_last_seen_position",
            ):
                value = getattr(entity, attribute, None)
                if (isinstance(value, (tuple, list)) and len(value) == 2
                        and all(isinstance(part, (int, float)) for part in value)):
                    setattr(entity, attribute, point(value))
            entity.pen_bounds = rotate_bounds(
                getattr(entity, "pen_bounds", None),
            )
            for attribute in (
                "patrol_route", "ai_generated_patrol_route", "caravan_path",
            ):
                route = getattr(entity, attribute, None)
                if isinstance(route, (list, tuple)):
                    setattr(entity, attribute, [point(position) for position in route])

            # Cached paths are cheap to rebuild and may contain grid-specific data.
            entity.ai_cached_path = None
            entity.ai_cached_path_goal = None
            entity.ai_cached_path_from = None
            entity.ai_cached_path_grid = None
            identity = str(entity.char) + str(entity.kind)
            identity_score = sum(
                (index + 1) * ord(value)
                for index, value in enumerate(identity)
            )
            entity.ai_schedule_seed = (
                int(entity.x) * 31 + int(entity.y) * 17 + identity_score
            )


def _ellipse(grid, cx, cy, rx, ry, tile):
    """Paint a soft-edged terrain patch without touching the map border."""
    for y in range(max(2, cy - ry), min(WORLD_H - 2, cy + ry + 1)):
        for x in range(max(2, cx - rx), min(WORLD_W - 2, cx + rx + 1)):
            if ((x - cx) / max(1, rx)) ** 2 + ((y - cy) / max(1, ry)) ** 2 <= 1:
                grid[y][x] = tile


def _quarry_ring(grid, cx, cy, rx, ry, thickness):
    """Draw one rocky terrace around an open quarry floor."""
    inner_rx = max(1, rx - thickness)
    inner_ry = max(1, ry - thickness)
    for y in range(max(2, cy - ry), min(WORLD_H - 2, cy + ry + 1)):
        for x in range(max(2, cx - rx), min(WORLD_W - 2, cx + rx + 1)):
            outer = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
            inner = ((x - cx) / inner_rx) ** 2 + ((y - cy) / inner_ry) ** 2
            if outer <= 1.0 and inner >= 1.0:
                grid[y][x] = ROCK


def _make_terrain(region_id):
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

    elif region_id == "quarry":
        # Exposed rock fields lead into a terraced, abandoned open pit.
        for _ in range(24):
            _ellipse(grid, RNG.randint(18, WORLD_W - 18),
                     RNG.randint(16, WORLD_H - 16),
                     RNG.randint(2, 7), RNG.randint(2, 6), ROCK)
        _quarry_ring(grid, 126, 120, 70, 51, 6)
        _quarry_ring(grid, 126, 120, 48, 35, 5)
        _quarry_ring(grid, 126, 120, 27, 20, 4)
        _quarry_ring(grid, 58, 120, 19, 15, 4)

        # A winding service track connects the entrance camp, open pit and adit.
        span = WORLD_W - 34
        for x in range(WORLD_W - 4, 30, -1):
            progress = (WORLD_W - 4 - x) / span
            center_y = WORLD_H // 2 + round(
                8 * math.sin(progress * math.pi * 2.2)
                + 3 * math.sin(progress * math.pi * 5.1)
            )
            for dx in (-1, 0, 1):
                for dy in range(-2, 3):
                    px, py = x + dx, center_y + dy
                    if 1 <= px < WORLD_W - 1 and 1 <= py < WORLD_H - 1:
                        grid[py][px] = CAVE
        # A compact, quiet camp at the entrance.
        for y in range(112, 129):
            for x in range(199, 221):
                grid[y][x] = CAVE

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
    elif region_id == "quarry":
        for px in range(WORLD_W - 9, WORLD_W - 1):
            for py in range(y - 3, y + 4):
                grid[py][px] = CAVE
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
    elif region_id == "quarry":
        guide = spawn(206, 118, "v")
        guide.name = "Бран, бывший каменотёс"
        guide.profession = "quarry_guide"
        guide.profession_name = "Старый каменотёс"
        level.entities.append(guide)
        occupied.add((guide.x, guide.y))
        level.structures.extend((
            {"type": "campfire", "x": 210, "y": 121,
             "name": "Костёр", "glyph": "🔥"},
            {"type": "workbench", "x": 214, "y": 121,
             "name": "Верстак", "glyph": "🛠"},
        ))

        def add_quarry_group(char, count, x_min, x_max, tier=None):
            cells = [
                point for point in candidates
                if x_min <= point[0] <= x_max and point not in occupied
                and not (199 <= point[0] <= 221 and 110 <= point[1] <= 129)
            ]
            RNG.shuffle(cells)
            for x, y in cells[:count]:
                occupied.add((x, y))
                entity = spawn(x, y, char)
                if tier is not None:
                    entity.tier = tier
                level.entities.append(entity)

        # The approach is quiet; the pit and old western adit grow dangerous.
        add_quarry_group("r", 7, 160, 225)
        add_quarry_group("g", 4, 160, 225)
        add_quarry_group("g", 12, 92, 159)
        add_quarry_group("b", 6, 92, 159)
        add_quarry_group("g", 8, 30, 91)
        add_quarry_group("b", 6, 30, 91)
        add_quarry_group("z", 2, 30, 91)
        add_quarry_group("C", 2, 160, 225, tier=1)
        add_quarry_group("C", 3, 92, 159, tier=2)
        add_quarry_group("C", 3, 30, 91, tier=3)

    else:
        for char, count in (("K", 22), ("T", 14), ("V", 15), ("X", 8)):
            for _ in range(count):
                add(char)
        for char, job, role, name in (
            ("M", "swamp_herbalist", "Болотная травница", "Мара, болотная травница"),
            ("O", "swamp_fisher", "Болотный рыбак", "Старый рыбак"),
        ):
            add(char, name=name, profession=job, profession_name=role)


def generate_region(region_id, home_side=None):
    """Generate one wilderness region, orienting its return gate toward home."""
    if region_id not in REGIONS:
        raise ValueError(f"Неизвестный регион: {region_id}")
    cfg = REGIONS[region_id]
    home_side = cfg["home_side"] if home_side is None else home_side
    turns = _rotation_steps(region_id, home_side)

    grid = _make_terrain(region_id)
    _open_approach(grid, region_id)
    level = Level(cfg["name"], grid, region_id=region_id)
    level.region_name = cfg["name"]
    level.player_start = cfg["entry"]
    heartlands_entry = heartlands_entry_for_side(OPPOSITE_SIDE[home_side])
    level.exits = {
        cfg["gate"]: ("heartlands", heartlands_entry),
    }
    _populate(level, region_id)

    if turns:
        _rotate_level(level, turns)
    level.home_side = home_side
    return level
