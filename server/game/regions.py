"""Generation and routing for the frostlands, desert, swamp and quarry regions."""
import math

from config import (
    CAVE, DESERT_ROCK, DUNE, GRASS, ICE, MUD, REEDS, REGION_GATE, ROCK, SAND,
    SNOW, SNOW_TREE, SWAMP_TREE, SWAMP_WATER, WALKABLE, WATER,
    WORLD_H, WORLD_W, RNG,
)
from entities import Level, spawn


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
    "quarry": {
        "name": "Старые каменоломни",
        "ground": CAVE,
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


def generate_region(region_id):
    """Generate one persistent 240×240 wilderness region with its own wildlife and exit."""
    if region_id not in REGIONS:
        raise ValueError(f"Неизвестный регион: {region_id}")
    cfg = REGIONS[region_id]
    grid = _make_terrain(region_id)
    _open_approach(grid, region_id)
    level = Level(cfg["name"], grid, region_id=region_id)
    level.region_name = cfg["name"]
    level.player_start = cfg["entry"]
    level.exits = {
        cfg["gate"]: ("heartlands", cfg["home_entry"]),
    }
    _populate(level, region_id)
    return level
