"""Генерация поверхности мира, деревень и населения."""
from collections import deque
from config import (CAVE, DOOR, FIELD, FLOOR, FOREST, GRASS, HOUSE, MOUNTAIN,
                    RNG, ROAD, ROCK, REGION_GATE, STAIRS_DOWN, TREE, WATER, WORLD_H, WORLD_W)
from entities import Level, spawn
from mechanics import reachable_from
from regions import (
    OPPOSITE_SIDE, REGION_IDS, REGION_SIDES, region_entry_for_home_side,
)


def make_biomes():
    seeds = []
    # Six-by-six biome regions keep the square world varied in both axes.
    cols, rows = 6, 6
    for gy in range(rows):
        for gx in range(cols):
            x = int((gx + 0.2 + 0.6 * RNG.random()) * WORLD_W / cols)
            y = int((gy + 0.2 + 0.6 * RNG.random()) * WORLD_H / rows)
            b = RNG.choices((FIELD, FOREST, MOUNTAIN), weights=(5, 3, 2))[0]
            seeds.append([x, y, b])
    RNG.shuffle(seeds)
    forced = [FIELD] * 3 + [FOREST] * 2 + [MOUNTAIN] * 2
    for i, b in enumerate(forced):
        seeds[i][2] = b
    biomes = [[min(seeds, key=lambda s: (x - s[0]) ** 2 + (y - s[1]) ** 2)[2]
               for x in range(WORLD_W)] for y in range(WORLD_H)]
    return biomes, seeds


def carve(grid, a, b):
    (x, y), (bx, by) = a, b
    while (x, y) != (bx, by):
        if x != bx:
            x += (bx > x) - (bx < x)
        else:
            y += (by > y) - (by < y)
        t = grid[y][x]
        if t == ROCK:
            grid[y][x] = CAVE
        elif t in (GRASS, TREE, WATER):
            grid[y][x] = ROAD


def build_village(grid, v):
    cx, cy, x0, y0, x1, y1 = v
    # сохраняем дороги и входы в пещеры, убираем только природные препятствия
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if grid[y][x] in (TREE, ROCK, WATER):
                grid[y][x] = GRASS
    houses = []
    for _ in range(24):
        if len(houses) >= 4:
            break
        w, h = RNG.randint(4, 6), RNG.randint(3, 4)
        hx = RNG.randint(x0 + 1, x1 - w - 1)
        hy = RNG.randint(y0 + 1, y1 - h - 1)
        r = (hx, hy, hx + w - 1, hy + h - 1)
        if any(not (r[2] + 1 < o[0] or r[0] > o[2] + 1 or
                    r[3] + 1 < o[1] or r[1] > o[3] + 1) for o in houses):
            continue
        if not (r[2] < cx - 2 or r[0] > cx + 2 or r[3] < cy - 2 or r[1] > cy + 2):
            continue
        # Дома не должны перекрывать ни одну клетку существующей дороги.
        if any(grid[yy][xx] == ROAD
               for yy in range(hy, hy + h)
               for xx in range(hx, hx + w)):
            continue
        houses.append(r)
        for yy in range(hy, hy + h):
            for xx in range(hx, hx + w):
                edge = yy in (hy, hy + h - 1) or xx in (hx, hx + w - 1)
                grid[yy][xx] = HOUSE if edge else FLOOR
        mid_x, mid_y = hx + (w - 1) // 2, hy + (h - 1) // 2
        if cx > r[2]:
            dx, dy = r[2], mid_y
        elif cx < r[0]:
            dx, dy = r[0], mid_y
        elif cy > r[3]:
            dx, dy = mid_x, r[3]
        else:
            dx, dy = mid_x, r[1]
        grid[dy][dx] = DOOR
    if cx + 3 <= x1 and grid[cy][cx + 3] == GRASS:
        grid[cy][cx + 3] = WATER




def _connect_exit_to_village(grid, portal_inside, villages):
    """Carve a guaranteed walkable route from a border approach to a village."""
    px, py = portal_inside
    destination = min(
        (village[:2] for village in villages),
        key=lambda point: abs(point[0] - px) + abs(point[1] - py),
    )
    blocked = {HOUSE, DOOR, FLOOR}
    queue = deque([portal_inside])
    parent = {portal_inside: None}
    while queue:
        x, y = queue.popleft()
        if (x, y) == destination:
            break
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            nx, ny = x + dx, y + dy
            point = (nx, ny)
            if (1 <= nx < WORLD_W - 1 and 1 <= ny < WORLD_H - 1
                    and point not in parent and grid[ny][nx] not in blocked):
                parent[point] = (x, y)
                queue.append(point)

    if destination not in parent:
        return set()

    route = set()
    point = destination
    while point is not None:
        x, y = point
        route.add(point)
        if grid[y][x] not in (HOUSE, DOOR, FLOOR):
            grid[y][x] = ROAD
        point = parent[point]
    return route


def _region_approach_cells():
    """Cells reserved for unobstructed travel through the four border gates."""
    center = WORLD_W // 2
    side = WORLD_H // 2
    return (
        {(center, y) for y in range(0, 10)}
        | {(center, y) for y in range(WORLD_H - 10, WORLD_H)}
        | {(x, side) for x in range(WORLD_W - 10, WORLD_W)}
        | {(x, side) for x in range(0, 10)}
    )


def populate_world(grid, biomes, villages, reach, start, protected=None):
    entities = []
    occupied = {start}
    protected = set(protected or ()) | _region_approach_cells()

    def add(x, y, ch, **kw):
        if (x, y) not in occupied:
            occupied.add((x, y))
            e = spawn(x, y, ch)
            for k, v in kw.items():
                setattr(e, k, v)
            entities.append(e)
            return e
        return None

    def far(p):
        return max(abs(p[0] - start[0]), abs(p[1] - start[1])) > 8

    def near_village(p):
        return any(max(abs(p[0] - v[0]), abs(p[1] - v[1])) <= 12 for v in villages)

    cave = [p for p in reach if grid[p[1]][p[0]] == CAVE and far(p)]
    forest = [p for p in reach if grid[p[1]][p[0]] in (GRASS, ROAD)
              and biomes[p[1]][p[0]] == FOREST and far(p)
              and p not in protected]
    field = [p for p in reach if grid[p[1]][p[0]] == GRASS
             and biomes[p[1]][p[0]] == FIELD and not near_village(p)]

    def scatter(tiles, density, cap, chars, weights):
        n = min(cap, len(tiles) // density)
        if n <= 0:
            return
        for x, y in RNG.sample(tiles, n):
            add(x, y, RNG.choices(chars, weights=weights)[0])

    scatter(cave, 55, 45, 'rg', (2, 1))
    scatter(forest, 70, 30, 'bw', (3, 2))
    scatter(field, 160, 26, 'cof', (3, 2, 2))

    # Дикая фауна: добыча (кролики, олени, лисы) и опасные звери.
    def deep(p):
        return max(abs(p[0] - start[0]), abs(p[1] - start[1])) > 30

    scatter(forest, 90, 24, 'dpe', (3, 2, 2))
    scatter([p for p in forest if deep(p)], 110, 6, 'z', (1,))
    scatter(field, 110, 30, 'ks', (3, 1))

    def place_chests(tiles, n, tier):
        for x, y in RNG.sample(tiles, min(n, len(tiles))):
            add(x, y, 'C', tier=tier)

    place_chests(forest, 4, 1)   # леса — простые сундуки
    place_chests(cave, 3, 2)     # горные пещеры — получше

    for vi, (cx, cy, x0, y0, x1, y1) in enumerate(villages):
        # Keep door tiles clear so houses remain accessible.
        spots = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)
                 if grid[y][x] in (GRASS, ROAD) and (x, y) not in occupied
                 and (x, y) not in protected]
        RNG.shuffle(spots)
        elder_placed = False
        for ch, n in (('v', 4), ('f', 1), ('c', 1)):
            for _ in range(n):
                if not spots:
                    break
                sx, sy = spots.pop()
                if vi == 0 and not elder_placed and ch == 'v':
                    add(sx, sy, ch, elder=True, name='Старейшина', village=vi)
                    elder_placed = True
                else:
                    add(sx, sy, ch, village=vi)
    return entities


def generate_world():
    region_ids = list(REGION_IDS)
    RNG.shuffle(region_ids)
    region_layout = dict(zip(REGION_SIDES, region_ids))

    biomes, seeds = make_biomes()
    grid = [[GRASS] * WORLD_W for _ in range(WORLD_H)]
    for y in range(1, WORLD_H - 1):
        for x in range(1, WORLD_W - 1):
            b = biomes[y][x]
            if b == FOREST and RNG.random() < 0.48:
                grid[y][x] = TREE
            elif b == MOUNTAIN and RNG.random() < 0.55:
                grid[y][x] = ROCK
    for _ in range(4):
        new = [row[:] for row in grid]
        for y in range(1, WORLD_H - 1):
            for x in range(1, WORLD_W - 1):
                b = biomes[y][x]
                if b == FIELD:
                    continue
                target = TREE if b == FOREST else ROCK
                n = sum(grid[y + dy][x + dx] == target
                        for dy in (-1, 0, 1) for dx in (-1, 0, 1))
                new[y][x] = (TREE if n >= 5 else GRASS) if b == FOREST \
                            else (ROCK if n >= 5 else CAVE)
        grid = new
    for _ in range(6):
        x, y = RNG.randint(4, WORLD_W - 5), RNG.randint(4, WORLD_H - 5)
        if biomes[y][x] != FIELD:
            continue
        for _ in range(45):
            if grid[y][x] == GRASS:
                grid[y][x] = WATER
            x = max(2, min(WORLD_W - 3, x + RNG.randint(-1, 1)))
            y = max(2, min(WORLD_H - 3, y + RNG.randint(-1, 1)))
    villages = []
    for x, y, b in seeds:
        if b != FIELD:
            continue
        if any(max(abs(x - v[0]), abs(y - v[1])) < 32 for v in villages):
            continue
        villages.append((x, y, max(1, x - 9), max(1, y - 6),
                         min(WORLD_W - 2, x + 9), min(WORLD_H - 2, y + 6)))
        if len(villages) >= 5:
            break
    for i in range(len(villages) - 1):
        carve(grid, villages[i][:2], villages[i + 1][:2])
    if len(villages) > 2:
        carve(grid, villages[-1][:2], villages[0][:2])
    for x, y, b in seeds:
        if b == MOUNTAIN:
            near = min(villages, key=lambda v: abs(v[0] - x) + abs(v[1] - y))
            carve(grid, near[:2], (x, y))
    for v in villages:
        build_village(grid, v)
    for x in range(WORLD_W):
        grid[0][x] = grid[WORLD_H - 1][x] = ROCK
    for y in range(WORLD_H):
        grid[y][0] = grid[y][WORLD_W - 1] = ROCK

    # Four permanent border passages connect the heartlands to neighboring regions.
    center = WORLD_W // 2
    grid[0][center] = REGION_GATE
    for y in range(1, 10):
        grid[y][center] = ROAD
    grid[WORLD_H - 1][center] = REGION_GATE
    for y in range(WORLD_H - 10, WORLD_H - 1):
        grid[y][center] = ROAD
    side = WORLD_H // 2
    grid[side][0] = REGION_GATE
    for x in range(1, 10):
        grid[side][x] = ROAD
    grid[side][WORLD_W - 1] = REGION_GATE
    for x in range(WORLD_W - 10, WORLD_W - 1):
        grid[side][x] = ROAD

    # Every passage gets a route to the nearest settlement before population
    # and the cave entrance are generated. Buildings are treated as obstacles.
    exit_routes = set()
    for portal_inside in (
        (center, 9),
        (center, WORLD_H - 10),
        (9, side),
        (WORLD_W - 10, side),
    ):
        exit_routes.update(
            _connect_exit_to_village(grid, portal_inside, villages)
        )

    protected = _region_approach_cells() | exit_routes
    start = villages[0][:2]
    reach = reachable_from(grid, start)

    # вход в пещеры — в самой дальней от старта горе (до заселения мира)
    mountains = [(x, y) for x, y, b in seeds
                 if b == MOUNTAIN and (x, y) not in protected]
    cave_pos = None
    if mountains:
        mx, my = max(mountains, key=lambda m: abs(m[0] - start[0]) + abs(m[1] - start[1]))
        if (mx, my) in reach:
            grid[my][mx] = STAIRS_DOWN
            cave_pos = (mx, my)
        else:
            nearby = [p for p in reach if grid[p[1]][p[0]] == CAVE]
            if nearby:
                nx, ny = min(nearby, key=lambda p: abs(p[0] - mx) + abs(p[1] - my))
                grid[ny][nx] = STAIRS_DOWN
                cave_pos = (nx, ny)

    entities = populate_world(
        grid, biomes, villages, reach, start, protected=protected,
    )

    lvl = Level(name='Мир', grid=grid, is_dungeon=False,
                biomes=biomes, villages=villages, region_id='heartlands')
    lvl.region_name = 'Родные земли'
    home_gate_positions = {
        "north": (center, 0),
        "east": (WORLD_W - 1, side),
        "south": (center, WORLD_H - 1),
        "west": (0, side),
    }
    lvl.exits = {
        home_gate_positions[world_side]: (
            region_id,
            region_entry_for_home_side(
                region_id, OPPOSITE_SIDE[world_side],
            ),
        )
        for world_side, region_id in region_layout.items()
    }
    lvl.region_layout = region_layout
    lvl.entities = entities
    lvl.cave_pos = cave_pos
    lvl.player_start = start
    return lvl

