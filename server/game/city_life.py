"""Daily routines and street chatter for the capital's citizens.

The village schedule sends every resident to a single work post and home
again.  That reads as a grid of statues in a city, so the capital gets its own
routine: each citizen owns a short personal round of places (work, water,
market, tavern or square) and visits them in a stable but individual order.
Everything here is deterministic: plans are derived from names and positions,
never from the shared world RNG.
"""

from __future__ import annotations

from collections import defaultdict

from config import DIRT, GRASS, ROAD
from village_constants import MAX_PATH_LENGTH

# Meal break sits in the middle of the day phase (day runs 30..180).
MEAL_START = 84
MEAL_END = 108

VENDOR_PROFESSIONS = frozenset({
    'city_weapon_merchant', 'city_armor_merchant', 'city_food_merchant',
    'city_material_merchant', 'city_tool_merchant', 'city_general_merchant',
})
GUARD_PROFESSIONS = frozenset({
    'city_guard', 'city_captain', 'city_gate_guard',
})
OFFICE_PROFESSIONS = frozenset({
    'city_clerk', 'city_magistrate', 'city_scribe', 'elder',
})
SEDENTARY_PROFESSIONS = frozenset({'city_pet'})

CHATTER_TICKS = 18
# Keep authored lines inside a single small bubble.
CHATTER_MAX_CHARS = 28
CHATTER_LIFETIME = 14

CHATTER = {
    'vendor': (
        'Свежий хлеб!', 'Подходи, не стесняйся!', 'Лучшая сталь в городе!',
        'Товар не порченый!', 'Кому ткань, кому соль?',
    ),
    'guard': (
        'Держи кошель при себе.', 'Всё спокойно.', 'Не задерживайся у ворот.',
        'К ночи ворота запрём.', 'Проходи, проходи.',
    ),
    'work': (
        'Работа не ждёт.', 'Ещё немного, и управлюсь.',
        'Подмастерье, неси воду!', 'Горн раскалён докрасна.',
    ),
    'water': (
        'Вода нынче студёная.', 'Колодец глубок, ведро мало.',
        'Дай-ка пройти с ведром.',
    ),
    'market': (
        'Почём мешок муки?', 'Дорого просишь, сосед.',
        'Слышал, цех поднял цены.', 'Сдачи нет, прости.',
    ),
    'meal': (
        'Похлёбка нынче хороша.', 'Хлеба добавь, хозяйка.',
        'За стол, места хватит.',
    ),
    'tavern': (
        'Ещё кружку!', 'За здоровье цеха!', 'Слыхал, что на юге творится?',
        'Песню, музыкант!',
    ),
    'square': (
        'Колокол к вечерне зовёт.', 'Нынче на площади людно.',
        'Дети, не лезьте под телеги!',
    ),
    'gate': (
        'Обоз идёт из Эстерхольма.', 'Караван нынче запоздал.',
        'Кто последний в очереди?',
    ),
    'home': (
        'Пора домой, темнеет.', 'Ужин стынет.', 'Запри ставни, милая.',
    ),
}


def _cell_hash(*parts):
    """Stable small hash used for deterministic per-citizen choices."""
    value = 0
    for part in parts:
        text = str(part)
        for char in text:
            value = (value * 131 + ord(char)) & 0xFFFFFFFF
    return value


# Citizens only use outdoor ground: never the inside of a house.
OUTDOOR = frozenset({ROAD, DIRT, GRASS})
# Long walks are useless here: the villager pathfinder gives up beyond
# MAX_PATH_LENGTH, so every errand must stay comfortably short.
ERRAND_RANGE = min(20, MAX_PATH_LENGTH - 4)


def _walkable(grid, x, y):
    if not (0 <= y < len(grid) and 0 <= x < len(grid[0])):
        return False
    return grid[y][x] in OUTDOOR


def _ring(grid, x, y, radius=1):
    """Walkable cells hugging a landmark, nearest first."""
    cells = []
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            if not (dx or dy):
                continue
            if _walkable(grid, x + dx, y + dy):
                cells.append((x + dx, y + dy))
    cells.sort(key=lambda cell: (abs(cell[0] - x) + abs(cell[1] - y), cell[1], cell[0]))
    return cells


def collect_spots(level, reachable):
    """Gather the public places citizens can visit, grouped by purpose."""
    grid = level.grid
    spots = defaultdict(list)
    anchor_kinds = {
        'well': 'water',
        'bench': 'square',
        'market_cross': 'market',
        'notice_board': 'square',
    }
    
    for item in level.city_furniture:
        purpose = anchor_kinds.get(item.get('type'))
        if purpose is None:
            continue
        for cell in _ring(grid, int(item['x']), int(item['y'])):
            if cell in reachable:
                spots[purpose].append(cell)

    building_kinds = {
        'tavern': 'tavern',
        'temple': 'square',
        'guild_merchants': 'market',
        'guild_craftsmen': 'market',
        'guild_scribes': 'market',
        'barracks': 'gate',
    }
    for record in level.city_buildings:
        purpose = building_kinds.get(record.get('object_id'))
        if purpose is None:
            continue
        door = record.get('door')
        if not door:
            continue
        radius = 3 if purpose == 'tavern' else 2
        for cell in _ring(grid, int(door[0]), int(door[1]), radius=radius):
            if cell in reachable:
                spots[purpose].append(cell)

    # Market stalls are authored in the capital core; use their aisles.
    from capital_layout import CORE_ORIGIN, MARKET_STALLS
    for stall in MARKET_STALLS:
        gate = stall.front_access_cell
        x, y = CORE_ORIGIN.x + gate.x, CORE_ORIGIN.y + gate.y
        for cell in _ring(grid, x, y):
            if cell in reachable:
                spots['market'].append(cell)

    # Every district needs everyday gathering places, not just monuments:
    # a courtyard corner, a lane mouth or a neighbour's yard. Without these
    # most citizens would have no errand within walking distance at all.
    block_cells = defaultdict(list)
    for record in level.city_buildings:
        bounds = record.get('block_bounds')
        if not bounds:
            continue
        x0, y0, x1, y1 = bounds
        key = record.get('block_id', (x0, y0))
        if block_cells.get(key):
            continue
        cells = [
            (x, y)
            for y in range(y0 + 1, y1)
            for x in range(x0 + 1, x1)
            if (x, y) in reachable and grid[y][x] in (DIRT, GRASS)
        ]
        cells.sort(key=lambda cell: (
            (cell[0] * 17 + cell[1] * 31) % 97, cell[1], cell[0],
        ))
        picked = []
        for cell in cells:
            if all(max(abs(cell[0] - other[0]), abs(cell[1] - other[1])) >= 3
                   for other in picked):
                picked.append(cell)
            if len(picked) >= 9:
                break
        block_cells[key] = picked
    for key in sorted(block_cells):
        spots['block'].extend(block_cells[key])

    for purpose in spots:
        # Deduplicate while keeping the stable discovery order.
        seen = set()
        unique = []
        for cell in spots[purpose]:
            if cell in seen:
                continue
            seen.add(cell)
            unique.append(cell)
        spots[purpose] = unique
    return spots


def _first_pathable(grid, origin, candidates, budget):
    """Return the nearest candidate the bounded pathfinder can actually reach."""
    from mechanics import bfs_path
    ordered = sorted(
        candidates,
        key=lambda cell: (
            max(abs(cell[0] - origin[0]), abs(cell[1] - origin[1])), cell[1], cell[0],
        ),
    )
    for cell in ordered:
        if max(abs(cell[0] - origin[0]), abs(cell[1] - origin[1])) > budget:
            break
        if bfs_path(grid, origin, cell, frozenset(), max_dist=budget):
            return cell
    return None


def _pick(candidates, key, salt=''):
    if not candidates:
        return None
    return candidates[_cell_hash(key, salt) % len(candidates)]


def _near(candidates, origin, limit=ERRAND_RANGE):
    """Keep only cells close enough for the bounded villager pathfinder.

    There is deliberately no global fallback: an errand the citizen cannot
    reach would freeze them for the whole phase, which is what made the old
    city look static.
    """
    if not candidates:
        return []
    ox, oy = origin
    return [
        cell for cell in candidates
        if max(abs(cell[0] - ox), abs(cell[1] - oy)) <= limit
    ]


def prepare_city_life(level, reachable=None):
    """Give every capital citizen a personal daily round of places."""
    if reachable is None:
        from mechanics import reachable_from
        reachable = reachable_from(level.grid, level.player_start)
    spots = collect_spots(level, reachable)

    planned = 0
    for entity in level.entities:
        if getattr(entity, 'village', -1) != 2 or entity.hp <= 0:
            continue
        profession = getattr(entity, 'profession', 'resident')
        if profession in SEDENTARY_PROFESSIONS:
            continue
        name = getattr(entity, 'name', '?')
        work = tuple(getattr(entity, 'work_pos', (entity.x, entity.y)))
        home = tuple(getattr(entity, 'home_pos', (entity.x, entity.y)))
        if not _walkable(level.grid, *work):
            work = (entity.x, entity.y)
        if not _walkable(level.grid, *home):
            home = (entity.x, entity.y)

        round_ = [('work', work)]
        if profession in GUARD_PROFESSIONS:
            corridor = getattr(entity, 'patrol_route', None) or [work]
            round_.extend(('guard', tuple(cell)) for cell in corridor[:3])
        elif profession in OFFICE_PROFESSIONS:
            corridor = _near(spots.get('square', ()), work)
            round_.extend(('square', cell) for cell in corridor[:2])
        elif profession in VENDOR_PROFESSIONS:
            corridor = _near(spots.get('market', ()), work)
            round_.extend(('market', cell) for cell in corridor[:2])
        else:
            # Citizens run errands: water, market, then a bench or the tavern.
            purposes = ['water', 'market', 'square', 'tavern']
            # Vary the order per citizen so the streets never empty at once.
            purposes.sort(key=lambda purpose: _cell_hash(name, purpose) % 97)
            for purpose in purposes:
                if purpose == 'tavern':
                    # The tavern is a single landmark in the civic core, so it
                    # is worth a slightly longer walk than an ordinary errand.
                    pool = _near(spots.get('tavern', ()), work, limit=24)
                    cell = _first_pathable(level.grid, work, pool, 26)
                else:
                    pool = _near(spots.get(purpose, ()), work)
                    cell = _pick(pool, name, purpose)
                if cell is not None and cell != work:
                    round_.append((purpose, cell))

        # A nearby courtyard gives every citizen a short, always-valid walk
        # even in districts far from any landmark.  Choosing by distance keeps
        # this independent of how blocks are numbered.
        block_pool = _near(spots.get('block', ()), home, limit=14)
        if not block_pool:
            block_pool = _near(spots.get('block', ()), work, limit=14)
        cell = _pick(block_pool, name, 'block')
        if cell is not None and cell != work:
            round_.append(('block', cell))

        entity.city_round = tuple(round_)
        entity.city_home = home
        entity.city_work = work
        # Stagger meals and evening departures across the whole phase so the
        # streets keep moving instead of emptying and filling at once.
        entity.city_offset = _cell_hash(name, 'offset') % 21 - 10
        entity.city_evening_at = 180 + _cell_hash(name, 'evening_at') % 38
        habits = [
            kind for kind in ('tavern', 'square', 'gate', 'block')
            if any(kind == kind_ for kind_, _target in round_)
        ] or ['block']
        entity.city_evening = _pick(habits + ['home'], name, 'evening')
        planned += 1
    level.city_life_spots = dict(spots)
    return planned


def _round_post(entity, index, fallback):
    round_ = getattr(entity, 'city_round', ())
    if not round_:
        return fallback
    return round_[index % len(round_)][1]


def _round_kind(entity, index):
    round_ = getattr(entity, 'city_round', ())
    if not round_:
        return 'work'
    return round_[index % len(round_)][0]


TASK_BY_KIND = {
    'block': 'беседует с соседями',
    'work': 'занят ремеслом',
    'guard': 'дежурит и патрулирует',
    'water': 'набирает воду',
    'market': 'ходит по рынку',
    'square': 'гуляет по площади',
    'tavern': 'сидит в таверне',
    'gate': 'смотрит на ворота',
    'home': 'ужинает дома',
}


def city_schedule(entity, phase, day_tick):
    """Return (task, target) for a capital citizen, or None to use defaults."""
    round_ = getattr(entity, 'city_round', ())
    if not round_:
        return None
    profession = getattr(entity, 'profession', 'resident')
    home = getattr(entity, 'city_home', getattr(entity, 'home_pos', (entity.x, entity.y)))
    offset = int(getattr(entity, 'city_offset', 0))

    if profession in GUARD_PROFESSIONS:
        # Guards hold their posts in shifts; night watch is served at the gate.
        route = [target for kind, target in round_ if kind == 'guard'] or [home]
        if phase == 'night':
            gate = [t for _k, t in round_ if _k == 'gate']
            route = gate or route
        index = (day_tick // 12) % len(route)
        return 'дежурит и патрулирует', route[index]

    if profession in VENDOR_PROFESSIONS:
        if phase in ('dawn', 'day'):
            meal = MEAL_START + offset * 2 <= day_tick < MEAL_END + offset * 2
            if meal:
                return 'обедает у прилавка', round_[0][1]
            return 'торгует на рынке', round_[0][1]
        if phase == 'evening':
            return 'считает выручку', home
        return 'спит дома', home

    if phase in ('dawn', 'day'):
        if phase == 'day' and MEAL_START + offset * 2 <= day_tick < MEAL_END + offset * 2:
            meal = _round_post(entity, 1, round_[0][1])
            return 'обедает', meal
        if phase == 'day' and day_tick < MEAL_START + offset * 2:
            post = _round_post(entity, 1, round_[0][1])
            return TASK_BY_KIND.get(_round_kind(entity, 1), 'занят делом'), post
        post = _round_post(entity, 2, round_[0][1])
        return TASK_BY_KIND.get(_round_kind(entity, 2), 'занят делом'), post

    if phase == 'evening':
        if day_tick < int(getattr(entity, 'city_evening_at', 180)):
            post = _round_post(entity, 3, round_[0][1])
            return TASK_BY_KIND.get(_round_kind(entity, 3), 'гуляет по городу'), post
        habit = getattr(entity, 'city_evening', 'home')
        if habit == 'home':
            return 'ужинает дома', home
        for kind, target in round_:
            if kind == habit:
                return TASK_BY_KIND.get(kind, 'гуляет по городу'), target
        post = _round_post(entity, 3, home)
        return TASK_BY_KIND.get(_round_kind(entity, 3), 'гуляет по городу'), post

    return 'спит дома', home


def _chatter_pool(entity):
    profession = getattr(entity, 'profession', 'resident')
    if profession in VENDOR_PROFESSIONS:
        return CHATTER['vendor']
    if profession in GUARD_PROFESSIONS:
        return CHATTER['guard']
    task = getattr(entity, 'current_task', '') or ''
    task = task.split(': ', 1)[-1]
    if 'спит' in task or 'отдыхает' in task:
        # Sleeping citizens are silent; the street wakes up in the morning.
        return ()
    if 'таверн' in task:
        return CHATTER['tavern']
    if 'площад' in task or 'гуляет' in task:
        return CHATTER['square']
    if 'вод' in task:
        return CHATTER['water']
    if 'рын' in task:
        return CHATTER['market']
    if 'обеда' in task:
        return CHATTER['meal']
    if 'ворот' in task:
        return CHATTER['gate']
    if 'сосед' in task:
        return CHATTER['work']
    if 'дом' in task or 'спит' in task:
        return CHATTER['home']
    return CHATTER['work']


def chatter_for(entity, clock):
    """Return a short street line for this tick, or None for silence."""
    profession = getattr(entity, 'profession', None)
    if profession in SEDENTARY_PROFESSIONS:
        return None
    slot = int(clock) // CHATTER_TICKS
    name = getattr(entity, 'name', '?')
    seed = _cell_hash(name, slot, profession)
    # Roughly a third of citizens speak in any given slot.
    if seed % 100 >= 34:
        return None
    pool = _chatter_pool(entity)
    if not pool:
        return None
    return pool[seed % len(pool)]


def update_city_chatter(entity, clock):
    """Refresh a citizen's overhead line without touching movement state."""
    slot = int(clock) // CHATTER_TICKS
    if getattr(entity, 'chatter_slot', None) == slot:
        return getattr(entity, 'chatter', None)
    entity.chatter_slot = slot
    entity.chatter = chatter_for(entity, clock)
    entity.chatter_until = int(clock) + CHATTER_LIFETIME
    return entity.chatter


__all__ = [
    'CHATTER', 'CHATTER_MAX_CHARS', 'CHATTER_TICKS', 'GUARD_PROFESSIONS',
    'MEAL_END', 'MEAL_START', 'SEDENTARY_PROFESSIONS', 'VENDOR_PROFESSIONS',
    'chatter_for', 'city_schedule', 'collect_spots', 'prepare_city_life',
    'update_city_chatter',
]
