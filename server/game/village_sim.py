"""Время суток, профессии, хозяйства и производство жителей деревень."""
from collections import deque

from config import (DOOR, FARMLAND, FENCE, FENCE_GATE, FLOOR, GRASS, ROAD,
                    RNG, WALKABLE)
from data import CROPS, LIVESTOCK
from economy import VillageEconomy
from caravans import advance_caravans, load_trader_cargo
from entities import spawn

# Один полный день длится 300 мировых тиков. При WORLD_TICK=0.6 с — 3 минуты.
DAY_LENGTH_TICKS = 300
TICKS_PER_GAME_MINUTE = 1440 / DAY_LENGTH_TICKS
START_MINUTES = 5 * 60

PHASES = (
    (0, 30, 'dawn', 'Рассвет'),
    (30, 180, 'day', 'День'),
    (180, 225, 'evening', 'Вечер'),
    (225, DAY_LENGTH_TICKS, 'night', 'Ночь'),
)
PHASE_LABELS = {phase: label for _start, _end, phase, label in PHASES}
PHASE_MESSAGES = {
    'dawn': 'Наступил рассвет. Жители выходят из домов.',
    'day': 'Наступил день. Деревни работают и торгуют.',
    'evening': 'Наступил вечер. Большинство жителей возвращается домой.',
    'night': 'Наступила ночь. Жители отдыхают, стража продолжает дежурство.',
}

PROFESSION_NAMES = {
    'elder': 'Старейшина',
    'guard': 'Стражник',
    'crop_farmer': 'Земледелец',
    'herder': 'Скотник',
    'trader': 'Торговец',
    'resident': 'Житель',
}
PROFESSION_TASKS = {
    'elder': 'управляет деревней',
    'guard': 'охраняет деревню',
    'crop_farmer': 'работает на полях',
    'herder': 'ухаживает за скотом',
    'trader': 'работает на рынке',
    'resident': 'занимается повседневными делами',
}

MOVE_CHANCE = 0.75
GUARD_PATROL_TICKS = 12
MAX_PATH_LENGTH = 28
FARMER_SOW_INTERVAL = 36
NPC_CROP_GROWTH_MULTIPLIER = 4
NPC_CROP_MATURE_DELAY = 4
VILLAGE_PRODUCT_TIME_MULTIPLIER = 4
HERD_BREED_INTERVAL_DAYS = 3
HERD_MATURITY_DAYS = 2
TRADER_LOAD_INTERVAL = 45
TRADER_LOAD_LIMIT = 3

ANIMAL_BY_CHAR = {
    cfg['char']: livestock_id for livestock_id, cfg in LIVESTOCK.items()
}


def phase_for_tick(day_tick):
    tick = int(day_tick) % DAY_LENGTH_TICKS
    for start, end, phase, _label in PHASES:
        if start <= tick < end:
            return phase
    return 'night'


def clock_minutes(state):
    tick = int(state.get('day_tick', 0)) % DAY_LENGTH_TICKS
    return int((START_MINUTES + tick * TICKS_PER_GAME_MINUTE) % 1440)


def clock_text(state):
    minutes = clock_minutes(state)
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def phase_label(state):
    phase = state.get('day_phase') or phase_for_tick(state.get('day_tick', 0))
    return PHASE_LABELS.get(phase, 'День')


def advance_day_clock(state):
    """Продвигает игровые часы на один тик. Возвращает True при смене фазы."""
    old_phase = state.get('day_phase', phase_for_tick(state.get('day_tick', 0)))
    next_tick = int(state.get('day_tick', 0)) + 1
    if next_tick >= DAY_LENGTH_TICKS:
        next_tick = 0
        state['day_number'] = int(state.get('day_number', 1)) + 1
    state['day_tick'] = next_tick
    new_phase = phase_for_tick(next_tick)
    state['day_phase'] = new_phase
    changed = new_phase != old_phase
    if changed:
        state['log'].append(PHASE_MESSAGES[new_phase])
    return changed


def _manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _edge_distance(bounds, pos):
    x0, y0, x1, y1 = bounds
    x, y = pos
    return min(x - x0, x1 - x, y - y0, y1 - y)


def _rectangle_positions(x0, y0, width, height):
    return [(x, y) for y in range(y0, y0 + height)
            for x in range(x0, x0 + width)]


def _find_pen_rectangle(level, bounds, occupied, animal_positions=(), reserved_positions=()):
    """Ищет отдельную небольшую площадку под загон одного вида скота."""
    x0, y0, x1, y1 = bounds
    center = ((x0 + x1) // 2, (y0 + y1) // 2)
    blocked_entities = (set(occupied) - set(animal_positions)) | set(reserved_positions)
    player_start = getattr(level, 'player_start', None)
    # Минимум два внутренних места: племенная пара должна помещаться вместе.
    # Предпочитаем 4x4, но допускаем узкие загоны 3x4 / 4x3.
    sizes = ((4, 4), (5, 4), (4, 5), (3, 4), (4, 3))
    candidates = []

    for width, height in sizes:
        if x1 - x0 + 1 < width or y1 - y0 + 1 < height:
            continue
        for py in range(y0, y1 - height + 2):
            for px in range(x0, x1 - width + 2):
                positions = _rectangle_positions(px, py, width, height)
                if player_start in positions:
                    continue
                if any(pos in blocked_entities for pos in positions):
                    continue
                if any(level.grid[y][x] not in (GRASS, ROAD)
                       for x, y in positions):
                    continue
                interior = [(x, y) for y in range(py + 1, py + height - 1)
                            for x in range(px + 1, px + width - 1)]
                if len(interior) < 2:
                    continue
                roads = sum(level.grid[y][x] == ROAD for x, y in positions)
                midpoint = (px + width // 2, py + height // 2)
                score = roads * 5 + _manhattan(midpoint, center)
                candidates.append((score, -len(interior), py, px,
                                   width, height, interior))
        if candidates:
            break

    if not candidates:
        return None
    _score, _capacity, py, px, width, height, interior = min(candidates)
    gate = (px + width // 2, py + height - 1)
    border = [(x, y) for x, y in _rectangle_positions(px, py, width, height)
              if x in (px, px + width - 1) or y in (py, py + height - 1)]
    return {
        'bounds': (px, py, px + width - 1, py + height - 1),
        'interior': (px + 1, py + 1, px + width - 2, py + height - 2),
        'interior_cells': interior,
        'border': border,
        'gate': gate,
    }


def _build_species_pen(level, settlement, occupied, animals, species, reserved_positions=()):
    """Строит загон только для указанного вида; материалы списываются со склада."""
    animal_positions = {(animal.x, animal.y) for animal in animals}
    pen = _find_pen_rectangle(level, settlement.bounds, occupied, animal_positions,
                              reserved_positions)
    if pen is None:
        settlement.ledger.append({
            'kind': 'construction_failed', 'amount': 0,
            'description': f'Не нашлось места для загона: {LIVESTOCK[species]["name"].lower()}',
        })
        return None

    # Три раздельных загона должны быть доступны уже в начале игры.
    # Каждый стоит 8 древесины и 3 камня; расход отражается в журнале склада.
    if not settlement.withdraw('wood', 8,
                               f'Строительство загона: {LIVESTOCK[species]["name"].lower()}'):
        return None
    if not settlement.withdraw('stone', 3,
                               f'Основание загона: {LIVESTOCK[species]["name"].lower()}'):
        settlement.deposit('wood', 8, 'Возврат древесины: не хватило камня')
        return None

    for x, y in pen['border']:
        level.grid[y][x] = FENCE
    gx, gy = pen['gate']
    level.grid[gy][gx] = FENCE_GATE
    pen.pop('border')
    pen.pop('interior_cells')
    pen['species'] = species
    settlement.pens[species] = pen
    settlement.buildings['pens'] = settlement.buildings.get('pens', 0) + 1
    settlement.ledger.append({
        'kind': 'construction', 'building': 'pen', 'species': species, 'amount': 1,
        'description': f'Построен отдельный загон: {LIVESTOCK[species]["name"].lower()}',
    })
    # Резервируем весь прямоугольник, включая внутреннюю траву, чтобы
    # следующий загон не оказался внутри предыдущего.
    px0, py0, px1, py1 = pen['bounds']
    occupied.update(_rectangle_positions(px0, py0, px1 - px0 + 1, py1 - py0 + 1))
    return pen


def _build_pens(level, settlement, occupied, animals):
    """Строит по отдельному загону для коров, кур и овец."""
    settlement.pens = {}
    for species in LIVESTOCK:
        # Разрешаем переместить только животных того вида, для которого
        # сейчас строится загон. Чужой вид остаётся препятствием.
        species_animals = [animal for animal in animals
                           if ANIMAL_BY_CHAR.get(animal.char) == species]
        reserved = set()
        for existing_pen in settlement.pens.values():
            px0, py0, px1, py1 = existing_pen['bounds']
            reserved.update(_rectangle_positions(px0, py0, px1 - px0 + 1,
                                                 py1 - py0 + 1))
        pen = _build_species_pen(level, settlement, occupied, species_animals,
                                 species, reserved)
        if pen is None:
            continue
    settlement.pen = next(iter(settlement.pens.values()), None)
    return settlement.pens

def _find_field_patch(level, bounds, occupied, pen):
    """Выделяет небольшой реальный участок грядок для земледельца."""
    x0, y0, x1, y1 = bounds
    blocked = set(occupied)
    if getattr(level, 'player_start', None) is not None:
        blocked.add(tuple(level.player_start))
    if pen:
        pen_list = list(pen.values()) if 'bounds' not in pen else [pen]
        for one_pen in pen_list:
            px0, py0, px1, py1 = one_pen['bounds']
            blocked.update(_rectangle_positions(px0, py0, px1 - px0 + 1,
                                                 py1 - py0 + 1))
    center = ((x0 + x1) // 2, (y0 + y1) // 2)
    candidates = []
    for width, height in ((3, 2), (2, 2), (3, 1)):
        if x1 - x0 + 1 < width or y1 - y0 + 1 < height:
            continue
        for py in range(y0, y1 - height + 2):
            for px in range(x0, x1 - width + 2):
                cells = _rectangle_positions(px, py, width, height)
                if any(pos in blocked for pos in cells):
                    continue
                if any(level.grid[y][x] not in (GRASS, ROAD) for x, y in cells):
                    continue
                roads = sum(level.grid[y][x] == ROAD for x, y in cells)
                midpoint = (px + width // 2, py + height // 2)
                score = roads * 4 + _manhattan(midpoint, center)
                candidates.append((score, py, px, cells))
        if candidates:
            break
    if not candidates:
        return []
    _score, _py, _px, cells = min(candidates)
    for x, y in cells:
        level.grid[y][x] = FARMLAND
    return cells


def _free_pen_cells(pen, occupied):
    if not pen:
        return []
    x0, y0, x1, y1 = pen['interior']
    return [(x, y) for y in range(y0, y1 + 1)
            for x in range(x0, x1 + 1) if (x, y) not in occupied]


def _local_herd_targets(species, capacity):
    """В каждом загоне живёт только один вид; оставляем место для пары."""
    return min(2, max(0, int(capacity)))


def _prepare_local_herd(level, settlement, animals, pens, day_number=1):
    """Размещает каждый вид скота только в его собственном загоне."""
    if not pens:
        return []

    by_species = {species: [] for species in LIVESTOCK}
    for animal in animals:
        species = ANIMAL_BY_CHAR.get(animal.char)
        if species in by_species:
            by_species[species].append(animal)

    all_animals = []
    for species, pen in pens.items():
        cfg = LIVESTOCK[species]
        herd = by_species.get(species, [])
        x0, y0, x1, y1 = pen['interior']
        capacity = (x1 - x0 + 1) * (y1 - y0 + 1)
        target_count = _local_herd_targets(species, capacity)
        if target_count < 2:
            continue

        selected = herd[:target_count]
        extras = herd[target_count:]
        # Все прочие существа, включая лишних животных того же вида,
        # блокируют клетки. Только выбранная группа временно перемещается.
        occupied = {(entity.x, entity.y) for entity in level.entities
                    if entity not in selected and entity.hp > 0}
        assigned_positions = set()

        for index in range(target_count):
            if index < len(selected):
                animal = selected[index]
            else:
                animal = None

            blocked = occupied | assigned_positions
            free_cells = _free_pen_cells(pen, blocked)
            if not free_cells:
                break

            if animal is not None:
                current = (animal.x, animal.y)
                if (x0 <= current[0] <= x1 and y0 <= current[1] <= y1
                        and current not in blocked):
                    position = current
                else:
                    position = free_cells[0]
            else:
                position = free_cells[0]
                animal = spawn(*position, cfg['char'])
                animal.kind = 'animal'
                level.entities.append(animal)

            animal.x, animal.y = position
            animal.village = settlement.village_id
            animal.owner = 'local'
            animal.owner_name = f'Хозяйство: {settlement.name}'
            animal.home = position
            animal.pen_id = (settlement.village_id, species)
            animal.pen_species = species
            animal.pen_bounds = pen['interior']
            animal.village_fed = False
            animal.village_product_progress = 0
            animal.born_day = day_number
            animal.breeding_stock = index < 2
            assigned_positions.add(position)
            all_animals.append(animal)

        # Лишние животные того же вида остаются вне загона, чтобы не
        # попасть в загон другой породы и не вытеснить племенную пару.
        for animal in extras:
            animal.pen_id = None
            animal.pen_species = None
            animal.pen_bounds = None

    return all_animals

def _inside(bounds, pos):
    x0, y0, x1, y1 = bounds
    return x0 <= pos[0] <= x1 and y0 <= pos[1] <= y1


def _free_walk_tiles(level, bounds, occupied, reserved=()):
    x0, y0, x1, y1 = bounds
    blocked = set(occupied) | set(reserved)
    return [
        (x, y)
        for y in range(max(0, y0), min(level.h, y1 + 1))
        for x in range(max(0, x0), min(level.w, x1 + 1))
        if level.grid[y][x] in (GRASS, ROAD, FENCE_GATE) and (x, y) not in blocked
    ]


def _choose_home(level, bounds, origin, reserved, used_doors=None):
    """Выбирает отдельный дом, чтобы жители не запирали друг друга в дверях."""
    x0, y0, x1, y1 = bounds
    used_doors = used_doors if used_doors is not None else set()
    doors = [(x, y) for y in range(max(0, y0), min(level.h, y1 + 1))
             for x in range(max(0, x0), min(level.w, x1 + 1))
             if level.grid[y][x] == DOOR]
    unused = [door for door in doors if door not in used_doors]
    ordered_doors = sorted(unused or doors,
                           key=lambda door: _manhattan(door, origin))
    for door in ordered_doors:
        dx, dy = door
        nearby_floors = []
        for fy in range(max(y0, dy - 2), min(y1, dy + 2) + 1):
            for fx in range(max(x0, dx - 2), min(x1, dx + 2) + 1):
                pos = (fx, fy)
                if level.grid[fy][fx] == FLOOR and pos not in reserved:
                    nearby_floors.append(pos)
        if nearby_floors:
            home = min(nearby_floors,
                       key=lambda pos: (_manhattan(pos, door),
                                        _manhattan(pos, origin)))
            used_doors.add(door)
            return home

    floors = [
        (x, y)
        for y in range(max(0, y0), min(level.h, y1 + 1))
        for x in range(max(0, x0), min(level.w, x1 + 1))
        if level.grid[y][x] == FLOOR and (x, y) not in reserved
    ]
    if floors:
        return min(floors, key=lambda pos: _manhattan(pos, origin))
    return origin


def _choose_work(level, bounds, profession, center, occupied, reserved,
                 animals=(), fields=(), pen=None, origin=None):
    candidates = _free_walk_tiles(level, bounds, occupied, reserved)
    if not candidates:
        return center

    if profession == 'guard':
        return min(candidates, key=lambda pos: (_edge_distance(bounds, pos),
                                                _manhattan(pos, center)))
    if profession == 'trader':
        origin = origin or center
        return min(candidates, key=lambda pos: (
            0 if level.grid[pos[1]][pos[0]] == ROAD else 1,
            _manhattan(pos, origin)))
    if profession == 'crop_farmer' and fields:
        return min(candidates, key=lambda pos: min(_manhattan(pos, f) for f in fields))
    if profession == 'herder' and pen:
        pen_list = list(pen.values()) if 'gate' not in pen else [pen]
        gates = [one_pen['gate'] for one_pen in pen_list]
        if gates:
            return min(candidates, key=lambda pos: min(_manhattan(pos, gate) for gate in gates))
    if profession == 'herder' and animals:
        animal = min(animals, key=lambda a: _manhattan((a.x, a.y), center))
        return min(candidates, key=lambda pos: _manhattan(pos, (animal.x, animal.y)))
    return min(candidates, key=lambda pos: _manhattan(pos, center))


def initialize_villages(level):
    """Создаёт хозяйства, поля, загоны и назначает роли жителям.

    Стартовые семена, корм и строительные материалы являются реальными
    начальными запасами поселения. Загон строится с расходованием древесины
    и камня, а не появляется бесплатно.
    """
    if getattr(level, '_village_sim_initialized', False):
        return level.settlements

    level.settlements = []
    occupied = {(entity.x, entity.y) for entity in level.entities}

    for village_id, village in enumerate(level.villages):
        cx, cy, x0, y0, x1, y1 = village
        bounds = (x0, y0, x1, y1)
        center = (cx, cy)
        members = [
            entity for entity in level.entities
            if entity.kind == 'peaceful' and getattr(entity, 'village', -1) == village_id
        ]
        animals = [
            entity for entity in level.entities
            if entity.kind == 'animal' and getattr(entity, 'village', -1) == village_id
        ]
        for animal in animals:
            animal.owner = 'local'
            animal.owner_name = f'Хозяйство: Деревня {village_id + 1}'
        house_count = sum(
            1 for y in range(max(0, y0), min(level.h, y1 + 1))
            for x in range(max(0, x0), min(level.w, x1 + 1))
            if level.grid[y][x] == DOOR
        )
        settlement = VillageEconomy(
            village_id, center, bounds, population=len(members),
            house_count=max(1, house_count), starting_treasury=100,
        )
        # Реальный стартовый запас: семена, корм и материалы для первого загона.
        for item_id, amount in {
            'wood': 24, 'stone': 9,
            'wheat_seed': 18, 'potato_seed': 12,
            'hay': 30,
        }.items():
            settlement.deposit(item_id, amount, 'Начальные хозяйственные запасы')

        pens = _build_pens(level, settlement, occupied, animals)
        if pens:
            herd = _prepare_local_herd(level, settlement, animals, pens)
            occupied.update((animal.x, animal.y) for animal in herd)
        else:
            herd = animals

        fields = _find_field_patch(level, bounds, occupied, pens)
        settlement.farm_plots = list(fields)
        settlement.buildings['fields'] = 1 if fields else 0
        if fields:
            settlement.ledger.append({
                'kind': 'construction', 'building': 'farm_field', 'amount': len(fields),
                'description': f'Подготовлено грядок: {len(fields)}',
            })

        non_elder_v = [e for e in members if not e.elder and e.char == 'v']
        assigned = []
        for entity in members:
            if entity.elder:
                entity.profession = 'elder'
                assigned.append(entity)
            elif entity.char == 'f':
                entity.profession = 'crop_farmer'
                assigned.append(entity)
        roles = ('guard', 'trader', 'herder', 'resident')
        for entity, role in zip(non_elder_v, roles):
            entity.profession = role
            assigned.append(entity)
        for entity in members:
            if not getattr(entity, 'profession', None):
                entity.profession = 'resident'
                assigned.append(entity)

        home_reserved = set()
        used_doors = set()
        work_reserved = set()
        for entity in assigned:
            entity.settlement_id = village_id
            entity.profession_name = PROFESSION_NAMES.get(entity.profession, 'Житель')
            entity.home_pos = _choose_home(level, bounds, entity.home,
                                           home_reserved, used_doors)
            home_reserved.add(entity.home_pos)
            entity.home = entity.home_pos
            entity.work_pos = _choose_work(
                level, bounds, entity.profession, center, occupied, work_reserved,
                animals=herd, fields=fields, pen=pens, origin=entity.home,
            )
            work_reserved.add(entity.work_pos)
            entity.schedule_phase = None
            entity.current_task = 'ожидает расписание'
            entity.schedule_target = entity.home_pos
            entity.patrol_route = []
            if entity.profession == 'guard':
                route_candidates = _free_walk_tiles(level, bounds, occupied, work_reserved)
                route_candidates.sort(key=lambda pos: (
                    _edge_distance(bounds, pos), pos[1], pos[0]))
                if entity.work_pos not in route_candidates:
                    route_candidates.insert(0, entity.work_pos)
                entity.patrol_route = route_candidates[:4] or [entity.work_pos]

        # Рабочее место земледельца должно находиться рядом с грядками.
        farmers = [e for e in assigned if e.profession == 'crop_farmer']
        if farmers and fields:
            farmer = farmers[0]
            adjacent = [pos for pos in _free_walk_tiles(level, bounds, occupied, work_reserved)
                        if min(_manhattan(pos, field) for field in fields) == 1]
            if adjacent:
                farmer.work_pos = min(adjacent,
                                      key=lambda pos: min(_manhattan(pos, f) for f in fields))
        herders = [e for e in assigned if e.profession == 'herder']
        if herders and pens:
            # Скотник работает у калитки одного из раздельных загонов.
            primary_pen = next(iter(pens.values()))
            gx, gy = primary_pen['gate']
            work_cells = _free_walk_tiles(level, bounds, occupied, work_reserved)
            if work_cells:
                herders[0].work_pos = min(work_cells, key=lambda pos: _manhattan(pos, (gx, gy)))

        counts = {}
        for entity in members:
            role = getattr(entity, 'profession', 'resident')
            counts[role] = counts.get(role, 0) + 1
        settlement.profession_counts = counts
        settlement.population = len(members)
        level.settlements.append(settlement)
        occupied.update((entity.x, entity.y) for entity in assigned)

    level._village_sim_initialized = True
    return level.settlements


def _schedule_for(entity, phase, day_tick):
    role = getattr(entity, 'profession', 'resident')
    home = getattr(entity, 'home_pos', entity.home)
    work = getattr(entity, 'work_pos', entity.home)

    if role == 'guard':
        route = getattr(entity, 'patrol_route', None) or [work]
        index = (day_tick // GUARD_PATROL_TICKS) % len(route)
        return 'дежурит и патрулирует', route[index]

    if role == 'elder':
        if phase == 'day':
            return 'принимает жителей в ратуше', work
        return 'отдыхает дома', home

    if phase in ('dawn', 'day'):
        task = {
            'crop_farmer': 'работает на поле',
            'herder': 'ухаживает за скотом в загоне',
            'trader': 'торгует на рынке',
            'resident': 'занимается делами деревни',
        }.get(role, 'работает')
        return task, work

    if phase == 'evening':
        return 'возвращается домой', home
    return 'спит', home


def _find_step(grid, start, goal, blocked, max_dist=MAX_PATH_LENGTH,
               profiler=None):
    """Ограниченный BFS для небольших деревенских маршрутов."""
    if start == goal:
        if profiler:
            profiler.increment('villager_path_same_position')
        return None
    width = len(grid[0])
    height = len(grid)
    queue = deque([(start, 0)])
    parent = {start: None}
    distance_limit_reached = False
    while queue:
        current, distance = queue.popleft()
        if profiler:
            profiler.increment('villager_path_nodes')
        if current == goal:
            path = []
            node = current
            while parent[node] is not None:
                path.append(node)
                node = parent[node]
            path.reverse()
            if path:
                return path[0][0] - start[0], path[0][1] - start[1]
            return None
        if distance >= max_dist:
            distance_limit_reached = True
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (current[0] + dx, current[1] + dy)
            if nxt in parent:
                continue
            nx, ny = nxt
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            if nxt != goal and (grid[ny][nx] not in WALKABLE or nxt in blocked):
                continue
            if nxt == goal and grid[ny][nx] not in WALKABLE:
                continue
            parent[nxt] = current
            queue.append((nxt, distance + 1))
    if profiler:
        reason = ('villager_path_limit_truncated' if distance_limit_reached
                  else 'villager_path_exhausted_failures')
        profiler.increment(reason)
    return None


def _nearest_free_destination(grid, target, occupied, radius=2):
    if target not in occupied and grid[target[1]][target[0]] in WALKABLE:
        return target
    candidates = []
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            pos = (target[0] + dx, target[1] + dy)
            x, y = pos
            if not (0 <= y < len(grid) and 0 <= x < len(grid[0])):
                continue
            if pos in occupied or grid[y][x] not in WALKABLE:
                continue
            candidates.append(pos)
    return min(candidates, key=lambda p: _manhattan(p, target)) if candidates else None


def update_villagers(state, profiler=None):
    """Обновляет работу и движение жителей на поверхности независимо от игрока."""
    world = state['world']
    phase = state.get('day_phase', phase_for_tick(state.get('day_tick', 0)))
    day_tick = int(state.get('day_tick', 0))
    player_on_surface = state.get('current') is world
    player = state['player']

    villagers = [
        entity for entity in world.entities
        if (entity.hp > 0 and getattr(entity, 'profession', None)
            and not getattr(entity, 'angry', False))
    ]
    occupied = {(entity.x, entity.y) for entity in world.entities if entity.hp > 0}
    occupied.update(state.get('player_cells', ()))
    # Совместимость с одиночным режимом и старыми вызывающими сторонами.
    if player_on_surface and not state.get('player_cells'):
        occupied.add((player.x, player.y))

    moving = at_target = caravans = 0
    for entity in villagers:
        if getattr(entity, 'caravan_status', None) in ('outbound', 'returning'):
            caravans += 1
            continue
        task, target = _schedule_for(entity, phase, day_tick)
        position = (entity.x, entity.y)
        if getattr(entity, 'profession', None) == 'guard':
            entity.ai_state = 'patrol'
        elif target == getattr(entity, 'home_pos', getattr(entity, 'home', position)) and position != target:
            entity.ai_state = 'return'
        else:
            entity.ai_state = 'idle'
        entity.current_task = task if position == target else f'идёт: {task}'
        entity.schedule_phase = phase
        entity.schedule_target = target
        if (entity.x, entity.y) == target:
            at_target += 1
            continue
        moving += 1
        if RNG.random() > MOVE_CHANCE:
            continue

        if profiler:
            profiler.increment('villager_move_attempts')
        blocked = occupied - {(entity.x, entity.y)}
        destination = _nearest_free_destination(world.grid, target, blocked)
        if destination is None:
            if profiler:
                profiler.increment('villager_destination_blocked')
            continue
        if profiler:
            profiler.increment('villager_path_searches')
        step = _find_step(world.grid, (entity.x, entity.y), destination, blocked,
                          profiler=profiler)
        if step is None:
            if profiler:
                profiler.increment('villager_path_failures')
            continue
        nx, ny = entity.x + step[0], entity.y + step[1]
        if (nx, ny) in blocked or not (0 <= ny < world.h and 0 <= nx < world.w):
            if profiler:
                profiler.increment('villager_path_failures')
                profiler.increment('villager_path_step_blocked')
            continue
        occupied.discard((entity.x, entity.y))
        entity.x, entity.y = nx, ny
        occupied.add((nx, ny))
        if profiler:
            profiler.increment('villager_moves')
        if (nx, ny) == target:
            entity.current_task = task

    if profiler:
        profiler.increment('villager_sample_ticks')
        profiler.increment('villager_population_sum', len(villagers))
        profiler.increment('villager_moving_sum', moving)
        profiler.increment('villager_at_target_sum', at_target)
        profiler.increment('villager_caravans_sum', caravans)
        for entity in villagers:
            role = getattr(entity, 'profession', None) or 'unknown'
            profiler.increment(f'villager_role_{role}_sum')


def _choose_crop(settlement, world):
    """Балансирует поле между культурами по складу и уже растущим посевам."""
    options = []
    preferred_order = (('wheat', 'potato') if settlement.specialty in
                       ('зерновая', 'скотоводческая', 'смешанная')
                       else ('potato', 'wheat'))
    growing_counts = {crop_id: 0 for crop_id in ('wheat', 'potato')}
    for crop in world.crops.values():
        if isinstance(crop, dict) and crop.get('npc_village_id') == settlement.village_id:
            crop_id = crop.get('crop_id')
            if crop_id in growing_counts:
                growing_counts[crop_id] += 1
    for priority, crop_id in enumerate(preferred_order):
        cfg = CROPS[crop_id]
        if settlement.count(cfg['seed']) <= 0:
            continue
        target = max(1, settlement.demand_targets.get(cfg['product'], 10))
        expected_yield = sum(cfg['yield_range']) / 2
        available = settlement.count(cfg['product']) + growing_counts[crop_id] * expected_yield
        ratio = available / target
        options.append((ratio, priority, crop_id))
    return min(options)[2] if options else None


def _advance_village_fields(state, settlement):
    world = state['world']
    village_id = settlement.village_id
    # Готовые NPC-посевы убираются на склад; зрелый урожай остаётся видимым
    # несколько тиков, чтобы игрок мог заметить его на карте.
    for pos in settlement.farm_plots:
        crop = world.crops.get(pos)
        if not isinstance(crop, dict) or crop.get('npc_village_id') != village_id:
            continue
        cfg = CROPS.get(crop.get('crop_id'))
        required_growth = crop.get('grow_ticks_override', cfg['grow_ticks']) if cfg else 0
        if not cfg or crop.get('growth', 0) < required_growth:
            continue
        crop['mature_ticks'] = int(crop.get('mature_ticks', 0)) + 1
        if crop['mature_ticks'] < NPC_CROP_MATURE_DELAY:
            world.crops[pos] = crop
            continue
        amount = RNG.randint(*cfg['yield_range'])
        settlement.record_production(
            cfg['product'], amount,
            f"Урожай собран земледельцем: {cfg['name'].lower()}",
        )
        settlement.record_production(cfg['seed'], 1,
                                     f"Семена из урожая: {cfg['name'].lower()}")
        # Солома — побочный продукт сбора пшеницы и корм для коров/овец.
        if crop['crop_id'] == 'wheat':
            hay = max(1, amount // 3)
            settlement.record_production('hay', hay, 'Солома после жатвы пшеницы')
        del world.crops[pos]

    phase = state.get('day_phase', 'day')
    if phase not in ('dawn', 'day') or not settlement.farm_plots:
        return
    farmer = next((e for e in world.entities
                   if getattr(e, 'settlement_id', None) == village_id
                   and getattr(e, 'profession', None) == 'crop_farmer'), None)
    if farmer is None or (farmer.x, farmer.y) != getattr(farmer, 'work_pos', None):
        return
    clock = int(state.get('clock', 0))
    if clock - settlement.last_sow_clock < FARMER_SOW_INTERVAL:
        return
    empty_plots = [pos for pos in settlement.farm_plots
                   if pos not in world.crops]
    if not empty_plots:
        return
    crop_id = _choose_crop(settlement, world)
    if crop_id is None:
        return
    cfg = CROPS[crop_id]
    if not settlement.withdraw(cfg['seed'], 1,
                               f"Посев земледельцем: {cfg['name'].lower()}"):
        return
    pos = empty_plots[0]
    world.crops[pos] = {
        'crop_id': crop_id, 'growth': 0, 'moisture': 0,
        'fertilized': False, 'npc_village_id': village_id,
        'grow_ticks_override': cfg['grow_ticks'] * NPC_CROP_GROWTH_MULTIPLIER,
        'mature_ticks': 0,
    }
    settlement.last_sow_clock = clock
    farmer.current_task = f"сеет {cfg['name'].lower()}"


def _local_animals(world, village_id):
    return [entity for entity in world.entities
            if entity.kind == 'animal'
            and getattr(entity, 'owner', None) == 'local'
            and getattr(entity, 'village', -1) == village_id
            and entity.hp > 0]


def _advance_village_herd(state, settlement):
    world = state['world']
    village_id = settlement.village_id
    animals = _local_animals(world, village_id)
    herder = next((e for e in world.entities
                   if getattr(e, 'settlement_id', None) == village_id
                   and getattr(e, 'profession', None) == 'herder'), None)
    phase = state.get('day_phase', 'day')
    herder_at_work = bool(
        herder and phase in ('dawn', 'day')
        and (herder.x, herder.y) == getattr(herder, 'work_pos', None)
    )

    # Продукция созревает, пока животное обеспечено кормом.
    for animal in animals:
        species = ANIMAL_BY_CHAR.get(animal.char)
        cfg = LIVESTOCK.get(species)
        if cfg is None:
            continue
        if getattr(animal, 'village_fed', False):
            animal.village_product_progress = (
                getattr(animal, 'village_product_progress', 0) + 1)
            if animal.village_product_progress >= cfg['product_ticks']:
                amount = RNG.randint(*cfg['yield_range'])
                settlement.record_production(
                    cfg['product'], amount,
                    f"Продукция скота: {cfg['name'].lower()}",
                )
                animal.village_fed = False
                animal.village_product_progress = 0

    # Скотник кормит по одному животному за тик, чтобы корм расходовался честно.
    if herder_at_work:
        hungry = [animal for animal in animals
                  if not getattr(animal, 'village_fed', False)]
        for animal in hungry:
            species = ANIMAL_BY_CHAR.get(animal.char)
            cfg = LIVESTOCK.get(species)
            if not cfg:
                continue
            feed_item = cfg.get('feed_item', 'hay')
            if settlement.withdraw(feed_item, 1,
                                    f"Кормление: {cfg['name'].lower()}"):
                animal.village_fed = True
                animal.village_product_progress = 0
                herder.current_task = f"кормит {cfg['name'].lower()}"
                break


def _free_cell_in_pen(world, settlement, species, player_cells=()):
    """Свободная клетка в загоне указанного вида."""
    pen = getattr(settlement, 'pens', {}).get(species)
    if pen is None:
        pen = settlement.pen if getattr(settlement, 'pen', None) and \
            settlement.pen.get('species') == species else None
    if not pen:
        return None
    x0, y0, x1, y1 = pen['interior']
    occupied = {(e.x, e.y) for e in world.entities if e.hp > 0}
    occupied.update(player_cells)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if (x, y) not in occupied and world.grid[y][x] == GRASS:
                return x, y
    return None

def _advance_breeding_and_meat(state, settlement):
    """Разводит племенное стадо; мясо появляется от забоя подросшего приплода."""
    world = state['world']
    day_number = int(state.get('day_number', 1))
    animals = _local_animals(world, settlement.village_id)
    for species, cfg in LIVESTOCK.items():
        species_pen = getattr(settlement, 'pens', {}).get(species)
        if species_pen is None and getattr(settlement, 'pen', None):
            if settlement.pen.get('species') == species:
                species_pen = settlement.pen
        if species_pen is None:
            continue
        last_day = settlement.last_breeding_day.get(species, 1)
        if day_number - last_day < HERD_BREED_INTERVAL_DAYS:
            continue

        herd = [animal for animal in animals if ANIMAL_BY_CHAR.get(animal.char) == species]
        breeders = [animal for animal in herd if getattr(animal, 'breeding_stock', False)]
        if len(breeders) < 2:
            settlement.last_breeding_day[species] = day_number
            continue

        # Сначала отправляем на мясо только зрелый приплод, не трогая племенную пару.
        non_breeders = [animal for animal in herd
                        if not getattr(animal, 'breeding_stock', False)
                        and day_number - getattr(animal, 'born_day', day_number)
                        >= HERD_MATURITY_DAYS]
        meat_target = settlement.demand_targets.get('meat', 10)
        if non_breeders and settlement.count('meat') < meat_target:
            victim = max(non_breeders, key=lambda a: getattr(a, 'born_day', 0))
            if victim in world.entities:
                world.entities.remove(victim)
                meat_amount = RNG.randint(*cfg.get('meat_yield', (1, 2)))
                settlement.record_production(
                    'meat', meat_amount,
                    f"Забой выращенного скота: {cfg['name'].lower()}",
                )

        # Выращивание молодняка — новая особь появляется только при свободном месте.
        position = _free_cell_in_pen(
            world, settlement, species, state.get('player_cells', ()))
        if position:
            animal = spawn(*position, cfg['char'])
            animal.kind = 'animal'
            animal.village = settlement.village_id
            animal.owner = 'local'
            animal.owner_name = f'Хозяйство: {settlement.name}'
            animal.pen_id = (settlement.village_id, species)
            animal.pen_species = species
            animal.pen_bounds = species_pen['interior']
            animal.home = position
            animal.born_day = day_number
            animal.breeding_stock = False
            animal.village_fed = False
            animal.village_product_progress = 0
            world.entities.append(animal)
        settlement.last_breeding_day[species] = day_number


def _consume_daily_food(state, settlement):
    """Население ежедневно расходует еду со склада, создавая реальный спрос."""
    day_number = int(state.get('day_number', 1))
    if day_number <= getattr(settlement, 'last_consumption_day', 1):
        return
    settlement.last_consumption_day = day_number

    # Один паёк на каждые пять жителей в день, минимум один паёк для деревни.
    required = max(1, (max(1, settlement.population) + 4) // 5)
    food_order = ('bread', 'vegetable_stew', 'meat', 'milk', 'egg',
                  'wheat', 'potato', 'carrot')
    consumed = 0
    for _ in range(required):
        item_id = next((item for item in food_order if settlement.count(item) > 0), None)
        if item_id is None:
            break
        if settlement.withdraw(item_id, 1, 'Ежедневный паёк жителей'):
            consumed += 1

    if consumed < required:
        settlement.food_shortage_days = getattr(settlement, 'food_shortage_days', 0) + 1
        settlement.ledger.append({
            'kind': 'food_shortage', 'amount': required - consumed,
            'description': f'Недостаточно еды для жителей: день {day_number}',
        })
    else:
        settlement.food_shortage_days = 0
        settlement.ledger.append({
            'kind': 'food_ration', 'amount': consumed,
            'description': f'Жители получили дневной паёк: день {day_number}',
        })


def advance_village_production(state):
    """Продвигает фермы, стада и загрузку торговцев на поверхности."""
    world = state['world']
    if not getattr(world, 'settlements', None):
        return
    for settlement in world.settlements:
        _consume_daily_food(state, settlement)
        _advance_village_fields(state, settlement)
        _advance_village_herd(state, settlement)
        _advance_breeding_and_meat(state, settlement)
        load_trader_cargo(state, settlement)
    advance_caravans(state)


def phase_tint(phase):
    """Возвращает уровень затемнения для оформления карты."""
    if phase == 'night':
        return 'dark'
    if phase in ('dawn', 'evening'):
        return 'dim'
    return 'bright'
