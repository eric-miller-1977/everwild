"""Village construction and initial settlement layout."""

from config import (DOOR, FARMLAND, FENCE, FENCE_GATE, FLOOR, GRASS, ROAD)
from data import LIVESTOCK
from economy import VillageEconomy
from entities import spawn
from village_constants import PROFESSION_NAMES
from village_data import ANIMAL_BY_CHAR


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


