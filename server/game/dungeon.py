"""Генерация подземелий."""
from config import (CAVE, DUNGEON_DEPTH, DUNGEON_H, DUNGEON_W, RNG, ROCK,
                    STAIRS_DOWN, STAIRS_UP)
from entities import Level, spawn
from mechanics import reachable_from


def _add_chests(lvl, cells, depth):
    for x, y in cells:
        chest = spawn(x, y, 'C')
        chest.tier = depth
        lvl.entities.append(chest)


def generate_dungeon(depth):
    for _try in range(30):
        grid = [[ROCK if RNG.random() < 0.45 else CAVE
                 for _ in range(DUNGEON_W)] for _ in range(DUNGEON_H)]
        for _ in range(5):
            new = [row[:] for row in grid]
            for y in range(1, DUNGEON_H - 1):
                for x in range(1, DUNGEON_W - 1):
                    walls = sum(grid[y + dy][x + dx] == ROCK
                                for dy in (-1, 0, 1) for dx in (-1, 0, 1))
                    new[y][x] = ROCK if walls >= 5 else CAVE
            grid = new
        for x in range(DUNGEON_W):
            grid[0][x] = grid[DUNGEON_H - 1][x] = ROCK
        for y in range(DUNGEON_H):
            grid[y][0] = grid[y][DUNGEON_W - 1] = ROCK
        floors = [(x, y) for y in range(1, DUNGEON_H - 1)
                  for x in range(1, DUNGEON_W - 1) if grid[y][x] == CAVE]
        if not floors:
            continue
        seed_cell = RNG.choice(floors)
        reach = reachable_from(grid, seed_cell)
        if len(reach) < 200:
            continue
        reach_list = list(reach)
        up = RNG.choice(reach_list)
        far = max(reach_list, key=lambda p: abs(p[0] - up[0]) + abs(p[1] - up[1]))
        grid[up[1]][up[0]] = STAIRS_UP

        lvl = Level(name=f'Пещеры, ярус {depth}', grid=grid,
                    depth=depth, is_dungeon=True)
        lvl.up_stair = up
        occupied = {up, far}

        if depth < DUNGEON_DEPTH:
            grid[far[1]][far[0]] = STAIRS_DOWN
            lvl.down_stair = far
        else:
            lvl.down_stair = far
            # на дне — Король гоблинов
            boss = spawn(far[0], far[1], 'G')
            lvl.entities.append(boss)

        floor_list = [p for p in reach_list if p not in occupied]
        RNG.shuffle(floor_list)
        n_monsters = 8 + depth * 3
        chars = 'rg' if depth <= 2 else 'g'
        for i in range(min(n_monsters, len(floor_list))):
            x, y = floor_list[i]
            lvl.entities.append(spawn(x, y, RNG.choice(chars)))
        _add_chests(lvl, floor_list[n_monsters:n_monsters + 3], depth)
        return lvl

    # запасной вариант — открытый зал
    grid = [[ROCK] * DUNGEON_W for _ in range(DUNGEON_H)]
    for y in range(2, DUNGEON_H - 2):
        for x in range(2, DUNGEON_W - 2):
            grid[y][x] = CAVE
    up = (3, 3)
    far = (DUNGEON_W - 4, DUNGEON_H - 4)
    grid[up[1]][up[0]] = STAIRS_UP
    lvl = Level(name=f'Пещеры, ярус {depth}', grid=grid,
                depth=depth, is_dungeon=True)
    lvl.up_stair = up
    lvl.down_stair = far
    if depth < DUNGEON_DEPTH:
        grid[far[1]][far[0]] = STAIRS_DOWN
    else:
        lvl.entities.append(spawn(far[0], far[1], 'G'))

    fallback_floors = [
        (x, y)
        for y in range(2, DUNGEON_H - 2)
        for x in range(2, DUNGEON_W - 2)
        if grid[y][x] == CAVE and (x, y) not in {up, far}
    ]
    picks = RNG.sample(fallback_floors, min(9, len(fallback_floors)))
    for x, y in picks[:6]:
        lvl.entities.append(spawn(x, y, RNG.choice('rg')))
    _add_chests(lvl, picks[6:], depth)
    return lvl

