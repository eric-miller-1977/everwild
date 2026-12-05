"""Village crop, herd, and economy production systems."""

from config import GRASS, RNG
from data import CROPS, LIVESTOCK
from caravans import advance_caravans, load_trader_cargo
from entities import spawn
from village_constants import (
    FARMER_SOW_INTERVAL, HERD_BREED_INTERVAL_DAYS, HERD_MATURITY_DAYS,
    NPC_CROP_GROWTH_MULTIPLIER, NPC_CROP_MATURE_DELAY,
)
from village_data import ANIMAL_BY_CHAR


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


