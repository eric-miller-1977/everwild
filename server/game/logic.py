"""Игровая логика: новая игра, ход монстров, убийства, переходы, режимы времени."""
from config import (CAVE, DIRT, DUNGEON_DEPTH, FARMLAND, GRASS, ROAD, ROCK, RNG,
                    SIGHT, TREE, WATER)
from data import (CHEST_LOOT, CROPS, FERTILIZER_YIELD_BONUS, ITEMS, QUESTS,
                  TYPES, WATERING_CAN_CAPACITY, WATER_DURATION)
from dungeon import generate_dungeon
from entities import Player
from leveling import gain_xp
from husbandry import advance_livestock
from ambient_chatter import update_ambient_chatter
from mechanics import (angle_of, bfs_path, bfs_step, entity_at, has_los, hit, in_reach,
                       melee_cells, melee_target, ray_path, ring_cells, walkable)
from worldgen import generate_world
from ai.controller import (
    decide_npc_action, decide_wildlife_action, perceive_target,
)
from ai.performance import (
    PathfindingBudget, VersionedSet, rotated_entities, should_update_npc,
)
from data import WILDLIFE_PROFILES
from village_sim import (advance_day_clock, advance_village_production,
                          initialize_villages, update_villagers)

MODE_EXPLORE = 'explore'
MODE_COMBAT = 'combat'
COMBAT_CALM_TURNS = 3
PATROL_CHANCE = 0.35
HOME_RADIUS = 5
LIVESTOCK_WANDER_CHANCE = 0.30
LIVESTOCK_HOME_RADIUS = 5


def new_game():
    world = generate_world()
    player = Player(*world.player_start)
    initialize_villages(world)
    return {
        'world': world,
        'dungeons': {},
        'player': player,
        'current': world,
        'overworld_return': None,
        'mode': MODE_EXPLORE,
        'paused': False,
        'clock': 0,
        'day_number': 1,
        'day_tick': 0,
        'day_phase': 'dawn',
        'combat_turn': 0,
        'calm_turns': 0,
        'log': ['Стрелки/WASD/HJKL перемещают. Подсказки управления зависят от выбранного клиента.',
                'В горах — вход в пещеры. Там гоблины, крысы и их король.',
                'Время идёт: жители работают днём, возвращаются домой вечером и спят ночью.'],
    }


def player_attack(state, target):
    """Атака оружием; домашний скот защищён от прямых атак игрока."""
    if target.kind == 'livestock' or getattr(target, 'owner', None) == 'player':
        state['log'].append('Это твоё животное. Для ухода нажми t или открой ферму клавишей m.')
        return None
    player = state['player']
    info = weapon_info(player)
    ammo_id = info.get('ammo')
    if ammo_id and not player.inventory.remove(ammo_id):
        ammo_name = ITEMS.get(ammo_id, {}).get('name', ammo_id)
        state['log'].append(f'Нет боеприпасов: {ammo_name.lower()}.')
        return None
    damage = hit(player, target)
    if info.get('effect') == 'stun' and RNG.random() < info.get('stun_chance', 0):
        target.stunned = max(getattr(target, 'stunned', 0), 1)
        state['log'].append(f'{target.name} оглушён!')
    return damage


def weapon_info(player):
    return ITEMS.get(player.equipped_weapon, {})


def weapon_reach(player):
    return weapon_info(player).get('range', 1)


def is_ranged(player):
    return bool(weapon_info(player).get('ammo'))


def aim_preview(state, angle):
    """Зона удара/выстрела под углом angle: (множество клеток, цель или None)."""
    player, lvl = state['player'], state['current']
    reach = weapon_reach(player)
    if is_ranged(player):
        cells, target = ray_path(lvl.grid, lvl.entities, player.x, player.y,
                                 angle, reach)
        if target and (target.kind == 'livestock'
                       or getattr(target, 'owner', None) == 'player'):
            target = None
        return set(cells), target
    cells = melee_cells(lvl.grid, player.x, player.y, angle, reach)
    target = melee_target(lvl.grid, lvl.entities, player.x, player.y,
                          angle, reach)
    if target and (target.kind == 'livestock'
                   or getattr(target, 'owner', None) == 'player'):
        target = None
    return cells, target


def reach_cells(state):
    """Все клетки, до которых достаёт оружие (по кругу, с учётом видимости)."""
    player, lvl = state['player'], state['current']
    reach = weapon_reach(player)
    return melee_cells(lvl.grid, player.x, player.y, 0, reach, spread=180)


def auto_aim_angle(state, default=0):
    """Угол на ближайшего видимого врага в радиусе оружия (иначе — default)."""
    player, lvl = state['player'], state['current']
    reach = weapon_reach(player)
    best, best_d = None, None
    for e in lvl.entities:
        dx, dy = e.x - player.x, e.y - player.y
        if e.kind == 'chest' or e.attitude != 'hostile':
            continue
        if not in_reach(dx, dy, reach) or not has_los(lvl.grid, player.x,
                                                      player.y, e.x, e.y):
            continue
        d = max(abs(dx), abs(dy))
        if best_d is None or d < best_d:
            best, best_d = angle_of(dx, dy), d
    return default if best is None else best


def use_item(state, item_id):
    """Использует предмет из рюкзака. Возвращает True, если это заняло ход."""
    player = state['player']
    log = state['log']
    info = ITEMS[item_id]
    if not player.inventory.has(item_id):
        log.append(info.get('empty_text', f'{info["name"]}: нет в рюкзаке.'))
        return False
    heal = info.get('heal')
    if not heal:
        log.append(f'{info["name"]} нельзя использовать.')
        return False
    if player.hp >= player.maxhp:
        log.append('Ты и так полон сил.')
        return False
    player.inventory.remove(item_id)
    player.hp = min(player.maxhp, player.hp + heal)
    log.append(info.get('use_text', f'Ты используешь {info["name"]}: +{heal} HP.'))
    return True


def use_tool(state, dx, dy):
    """Применяет экипированный инструмент к соседней клетке.

    Кирка превращает скалу в проход. В 75% случаев добывает камень,
    в 25% — железную руду; топор рубит дерево; лопата перекапывает траву;
    грабли превращают вскопанную землю в грядку.
    Возвращает True, если действие выполнено и потратило ход.
    """
    player = state['player']
    lvl = state['current']
    log = state['log']
    tool = ITEMS.get(player.equipped_tool) or {}
    action = tool.get('tool_action')
    if not action:
        log.append('Сначала экипируй инструмент в инвентаре.')
        return False

    x, y = player.x + dx, player.y + dy
    if not (0 <= x < lvl.w and 0 <= y < lvl.h):
        log.append('За пределами карты работать нельзя.')
        return False
    if entity_at(lvl.entities, x, y):
        log.append('Клетка занята существом или сундуком.')
        return False

    tile = lvl.grid[y][x]
    inv = player.inventory
    if action == 'water' and tile == WATER:
        player.watering_can_uses = WATERING_CAN_CAPACITY
        log.append(f'Лейка наполнена: {player.watering_can_uses} применений.')
    elif action == 'water' and tile == FARMLAND:
        crop = lvl.crops.get((x, y))
        if crop is None:
            log.append('На этой грядке ещё ничего не растёт.')
            return False
        crop = _normalize_crop_state(crop)
        if crop['growth'] >= CROPS[crop['crop_id']]['grow_ticks']:
            log.append('Урожай уже созрел — поливать его больше не нужно.')
            return False
        if player.watering_can_uses <= 0:
            log.append('В лейке нет воды. Наполни её у водоёма.')
            return False
        crop['moisture'] = WATER_DURATION
        lvl.crops[(x, y)] = crop
        player.watering_can_uses -= 1
        log.append(f'Ты поливаешь посев. Лейка: {player.watering_can_uses}/{WATERING_CAN_CAPACITY}.')
    elif action == 'mine' and tile == ROCK:
        # Не разрешаем киркой открывать внешнюю каменную границу карты.
        if x in (0, lvl.w - 1) or y in (0, lvl.h - 1):
            log.append('Край мира киркой не пробить.')
            return False
        lvl.grid[y][x] = CAVE
        # Deeper quarry rock is richer: iron becomes more common and rare
        # crystals appear only beyond the old inner workings.
        if getattr(lvl, 'region_id', None) == 'quarry':
            home_side = getattr(lvl, 'home_side', 'east')
            depth_from_entry = {
                'east': lvl.w - 2 - x,
                'west': x - 1,
                'south': lvl.h - 2 - y,
                'north': y - 1,
            }
            depth = max(0, depth_from_entry[home_side])
            roll = RNG.random()
            if depth >= 120 and roll < 0.12:
                resource_id, resource_name, amount = 'crystal', 'горный кристалл', 1
            elif depth >= 120 and roll < 0.62:
                resource_id, resource_name = 'iron_ore', 'железная руда'
                amount = RNG.randint(1, 3)
            elif 60 <= depth < 120 and roll < 0.04:
                resource_id, resource_name, amount = 'crystal', 'горный кристалл', 1
            elif 60 <= depth < 120 and roll < 0.39:
                resource_id, resource_name = 'iron_ore', 'железная руда'
                amount = RNG.randint(1, 2)
            elif depth < 60 and roll < 0.25:
                resource_id, resource_name = 'iron_ore', 'железная руда'
                amount = RNG.randint(1, 2)
            else:
                resource_id, resource_name = 'stone', 'камень'
                amount = RNG.randint(1, 3)
        elif RNG.random() < 0.75:
            resource_id, resource_name = 'stone', 'камень'
            amount = RNG.randint(1, 3)
        else:
            resource_id, resource_name = 'iron_ore', 'железная руда'
            amount = RNG.randint(1, 2)
        inv.add(resource_id, amount)
        log.append(f'Ты разбиваешь скалу киркой: {resource_name} x{amount}.')
    elif action == 'chop' and tile == TREE:
        lvl.grid[y][x] = GRASS
        amount = RNG.randint(1, 3)
        inv.add('wood', amount)
        log.append(f'Ты срубаешь дерево: древесина x{amount}.')
    elif action == 'dig' and tile == GRASS:
        lvl.grid[y][x] = DIRT
        amount = RNG.randint(1, 2)
        inv.add('soil', amount)
        log.append(f'Ты перекапываешь землю лопатой: земля x{amount}.')
    elif action == 'rake' and tile == DIRT:
        lvl.grid[y][x] = FARMLAND
        log.append('Ты разравниваешь землю. Грядка готова к посадке.')
    else:
        expected = {
            'mine': 'Киркой можно работать по камню.',
            'chop': 'Топором лесоруба можно рубить деревья.',
            'dig': 'Лопатой можно копать травянистую землю.',
            'rake': 'Граблями можно разравнивать вскопанную землю.',
            'water': 'Лейкой можно поливать посевы или набирать воду у водоёма.',
        }
        log.append(expected.get(action, 'Здесь инструмент бесполезен.'))
        return False
    return True


def _normalize_crop_state(value):
    """Поддерживает и старые сохранённые числа роста, и новые словари."""
    if isinstance(value, dict):
        crop_id = value.get('crop_id', 'wheat')
        if crop_id not in CROPS:
            crop_id = 'wheat'
        normalized = {
            'crop_id': crop_id,
            'growth': max(0, int(value.get('growth', 0))),
            'moisture': max(0, int(value.get('moisture', 0))),
            'fertilized': bool(value.get('fertilized', False)),
        }
        # Метаданные сохраняют принадлежность грядки поселению при росте.
        for key in ('npc_village_id', 'mature_ticks', 'grow_ticks_override'):
            if key in value:
                normalized[key] = value[key]
        return normalized
    return {'crop_id': 'wheat', 'growth': max(0, int(value)),
            'moisture': 0, 'fertilized': False}


def farm_plot(state, dx, dy):
    """Посадить выбранную культуру или собрать созревший урожай."""
    player = state['player']
    lvl = state['current']
    x, y = player.x + dx, player.y + dy
    if not (0 <= x < lvl.w and 0 <= y < lvl.h):
        state['log'].append('За пределами карты грядки нет.')
        return False
    if entity_at(lvl.entities, x, y):
        state['log'].append('Нельзя работать на грядке, занятой существом или сундуком.')
        return False
    if lvl.grid[y][x] != FARMLAND:
        state['log'].append('Здесь нет грядки. Нужны лопата и грабли.')
        return False

    pos = (x, y)
    if any(pos in getattr(settlement, 'farm_plots', ())
           for settlement in getattr(lvl, 'settlements', ())):
        state['log'].append('Это поле деревни. Урожаем занимается местный земледелец.')
        return False
    crop = lvl.crops.get(pos)
    inventory = player.inventory
    if crop is not None:
        crop = _normalize_crop_state(crop)
        lvl.crops[pos] = crop
        cfg = CROPS[crop['crop_id']]
        if crop['growth'] < cfg['grow_ticks']:
            remaining = cfg['grow_ticks'] - crop['growth']
            state['log'].append(
                f'{cfg["name"]} ещё растёт. Осталось примерно {remaining} игровых тиков.')
            return False
        harvest = RNG.randint(*cfg['yield_range'])
        if crop['fertilized']:
            harvest += FERTILIZER_YIELD_BONUS
        inventory.add(cfg['product'], harvest)
        # Семена возвращаются гарантированно, чтобы цикл выращивания не обрывался.
        seed_count = 2 if crop['fertilized'] else 1
        inventory.add(cfg['seed'], seed_count)
        del lvl.crops[pos]
        bonus = f', семена x{seed_count}'
        if crop['fertilized']:
            bonus += f', бонус удобрения +{FERTILIZER_YIELD_BONUS}'
        state['log'].append(
            f'Урожай собран: {cfg["name"].lower()} x{harvest}{bonus}.')
        return True

    crop_id = getattr(player, 'selected_crop', 'wheat')
    if crop_id not in CROPS:
        crop_id = 'wheat'
    cfg = CROPS[crop_id]
    if not inventory.remove(cfg['seed'], 1):
        available = next((cid for cid, data in CROPS.items()
                          if inventory.has(data['seed'])), None)
        if available:
            state['log'].append(
                f'Семян {cfg["name"].lower()} нет. В рюкзаке есть '
                f'{CROPS[available]["name"].lower()}, но выбор не изменён. '
                f'Выбери культуру в инвентаре.')
        else:
            state['log'].append('Нет семян. Купи их в лавке и выбери в инвентаре.')
        return False
    lvl.crops[pos] = {'crop_id': crop_id, 'growth': 0,
                      'moisture': 0, 'fertilized': False}
    state['log'].append(
        f'Ты посадил {cfg["name"].lower()}. Урожай созреет примерно за {cfg["grow_ticks"]} игровых тиков.')
    return True


def fertilize_plot(state, dx, dy):
    """Удобряет уже засеянную грядку; удобрение повышает урожай."""
    player = state['player']
    lvl = state['current']
    x, y = player.x + dx, player.y + dy
    if not (0 <= x < lvl.w and 0 <= y < lvl.h):
        state['log'].append('За пределами карты грядки нет.')
        return False
    if entity_at(lvl.entities, x, y):
        state['log'].append('Нельзя удобрять грядку, занятую существом или сундуком.')
        return False
    pos = (x, y)
    if any(pos in getattr(settlement, 'farm_plots', ())
           for settlement in getattr(lvl, 'settlements', ())):
        state['log'].append('Это поле деревни. Удобрение распределяет местный земледелец.')
        return False
    crop = lvl.crops.get(pos)
    if crop is None:
        state['log'].append('Сначала посади что-нибудь на грядку.')
        return False
    crop = _normalize_crop_state(crop)
    if crop['growth'] >= CROPS[crop['crop_id']]['grow_ticks']:
        state['log'].append('Созревший урожай уже не нуждается в удобрении.')
        return False
    if crop['fertilized']:
        state['log'].append('Эта грядка уже удобрена.')
        return False
    if not player.inventory.remove('fertilizer', 1):
        state['log'].append('Нет удобрения. Его можно купить в лавке.')
        return False
    crop['fertilized'] = True
    lvl.crops[(x, y)] = crop
    state['log'].append(
        f'Ты удобрил {CROPS[crop["crop_id"]]["name"].lower()}. Урожай увеличится на {FERTILIZER_YIELD_BONUS}.')
    return True


def _advance_crops(state):
    """Растит все посевы: вода ускоряет рост, удобрение увеличивает урожай."""
    levels = [state['world'], *state['dungeons'].values()]
    current = state['current']
    for lvl in levels:
        for pos, value in list(lvl.crops.items()):
            crop = _normalize_crop_state(value)
            cfg = CROPS[crop['crop_id']]
            grow_limit = crop.get('grow_ticks_override', cfg['grow_ticks'])
            if crop['growth'] >= grow_limit:
                continue
            growth_step = 2 if crop['moisture'] > 0 else 1
            crop['growth'] = min(grow_limit, crop['growth'] + growth_step)
            if crop['moisture'] > 0:
                crop['moisture'] -= 1
            lvl.crops[pos] = crop
            if (crop['growth'] >= grow_limit and lvl is current
                    and 'npc_village_id' not in crop):
                state['log'].append(
                    f'{cfg["name"]} созрела! Нажми z и выбери грядку, чтобы собрать урожай.')


def monsters_turn(state):
    """Single-player combat delegates NPC decisions to the shared AI core."""
    player = state['player']
    lvl = state['current']
    grid = lvl.grid
    log = state['log']
    if player.hp <= 0:
        return
    occupied = {(e.x, e.y) for e in lvl.entities}
    tick = state.get('clock', state.get('combat_turn', 0))
    update_ambient_chatter(lvl, (player,), tick)
    for m in list(lvl.entities):
        if m.hp <= 0 or m.kind in ('chest', 'livestock'):
            continue
        if getattr(m, 'stunned', 0) > 0:
            m.stunned -= 1
            log.append(f'{m.name} оглушён и пропускает ход.')
            continue

        visible, _distance = perceive_target(m, (player,), grid, SIGHT, has_los)
        hostile = m.kind == 'enemy' or (m.kind == 'peaceful' and m.angry)
        profile = WILDLIFE_PROFILES.get(getattr(m, 'wildlife_profile', None))
        uses_shared_ai = (
            hostile or profile is not None
            or (getattr(m, 'skittish', False) and visible is not None and _distance <= 4)
            or (m.kind == 'animal' and m.angry and visible is not None)
        )
        step = None
        if uses_shared_ai:
            decision = decide_npc_action(
                m, visible, grid, occupied, tick,
                hostile=hostile, wildlife_profile=profile,
                forage_tiles=(GRASS,), walkable=walkable,
                bfs_step=bfs_step, has_los=has_los, in_reach=in_reach,
                sight=SIGHT, memory_ticks=5,
                flee_radius=SIGHT if m.kind == 'animal' and m.angry else 4,
            )
            if decision.should_attack:
                dmg = hit(m, decision.target)
                log.append(f'{m.name} {m.verb} тебя: -{dmg}')
                if player.hp <= 0:
                    log.append('Ты погибаешь... [r — новый мир, q — выход]')
                    return
                continue
            step = decision.step
        elif RNG.random() < 0.25:
            direction = RNG.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
            nx, ny = m.x + direction[0], m.y + direction[1]
            if (walkable(grid, nx, ny) and (nx, ny) not in occupied
                    and max(abs(nx - m.home[0]), abs(ny - m.home[1])) <= 5):
                step = direction

        if step:
            occupied.discard((m.x, m.y))
            m.x += step[0]
            m.y += step[1]
            occupied.add((m.x, m.y))


def handle_kill(state, target):
    player = state['player']
    lvl = state['current']
    log = state['log']
    lvl.entities.remove(target)
    player.kills += 1
    info = TYPES[target.char]
    kill_xp = info.get('xp', 0)
    log.append(f'{target.name} погибает.' +
               (f' +{kill_xp} опыта.' if kill_xp else ''))
    if player.quest and not info.get('boss'):
        q = QUESTS[player.quest]
        if q.get('kind', 'kill') == 'kill' and target.char == q.get('key'):
            player.quest_progress += 1
            if player.quest_progress == q['target']:
                log.append('Задание готово к сдаче — к Старейшине!')
    if 'gold' in info:
        g = RNG.randint(*info['gold'])
        if g:
            player.gold += g
            log.append(f'Добыча: +{g} золота.')
    if 'meat' in info:
        player.meat += info['meat']
        log.append(f'Добыча: +{info["meat"]} мяса.')
    for item_id, chance, (lo, hi) in info.get('drops', ()):
        if RNG.random() < chance:
            n = RNG.randint(lo, hi)
            player.inventory.add(item_id, n)
            log.append(f'Добыча: {ITEMS[item_id]["name"]} x{n}.')
    if info.get('boss'):
        player.won = True
        player.quests_done.add('boss')
        player.gold += QUESTS['boss']['reward']
        if player.quest == 'boss':
            player.quest = None
            player.quest_progress = 0
        quest_xp = QUESTS['boss'].get('xp', 0)
        kill_xp += quest_xp
        log.append(f'👑 КОРОЛЬ ГОБЛИНОВ ПАЛ! +{QUESTS["boss"]["reward"]} золота, '
                   f'+{quest_xp} опыта. Ты победил! [q — выход]')
    gain_xp(state, kill_xp)
    if player.kills % 5 == 0:
        player.maxhp += 2
        player.hp = min(player.maxhp, player.hp + 2)
        log.append('Ты крепнешь: +2 к максимуму HP.')


def open_chest(state, chest):
    """Открывает сундук: золото и предметы по таблице CHEST_LOOT. Занимает ход."""
    player, lvl, log = state['player'], state['current'], state['log']
    cfg = CHEST_LOOT.get(chest.tier) or CHEST_LOOT[max(CHEST_LOOT)]
    table = cfg['table']
    found = []
    for _ in range(RNG.randint(*cfg['rolls'])):
        for _try in range(6):
            item_id, _w, (lo, hi) = RNG.choices(
                table, weights=[r[1] for r in table])[0]
            if ITEMS[item_id]['kind'] in ('weapon', 'armor', 'tool') and player.inventory.has(item_id):
                continue
            n = RNG.randint(lo, hi)
            player.inventory.add(item_id, n)
            found.append(f'{ITEMS[item_id]["name"]} x{n}' if n > 1
                         else ITEMS[item_id]['name'])
            break
    gold = RNG.randint(*cfg['gold'])
    player.gold += gold
    found.append(f'{gold} золота')
    lvl.entities.remove(chest)
    log.append('Ты открываешь сундук: ' + ', '.join(found) + '.')
    if player.quest:
        q = QUESTS[player.quest]
        if q.get('kind') == 'chest' and player.quest_progress < q['target']:
            player.quest_progress += 1
            if player.quest_progress == q['target']:
                log.append('Задание готово к сдаче — к Старейшине!')
    return True


# ---------- Переходы ----------
def descend(state):
    player = state['player']
    cur = state['current']
    if not cur.is_dungeon:
        state['overworld_return'] = (player.x, player.y)
        depth = 1
    else:
        depth = cur.depth + 1
    if depth > DUNGEON_DEPTH:
        return
    if depth not in state['dungeons']:
        state['dungeons'][depth] = generate_dungeon(depth)
    new_lvl = state['dungeons'][depth]
    player.x, player.y = new_lvl.up_stair
    state['current'] = new_lvl
    state['log'].append(f'Ты спускаешься: {new_lvl.name}.')


def ascend(state):
    player = state['player']
    cur = state['current']
    if not cur.is_dungeon:
        return
    if cur.depth == 1:
        world = state['world']
        ox, oy = state['overworld_return']
        state['current'] = world
        if entity_at(world.entities, ox, oy):
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1),
                           (1, 1), (-1, -1), (1, -1), (-1, 1)):
                nx, ny = ox + dx, oy + dy
                if walkable(world.grid, nx, ny) and not entity_at(world.entities, nx, ny):
                    ox, oy = nx, ny
                    break
        player.x, player.y = ox, oy
        state['log'].append('Ты возвращаешься на поверхность.')
    else:
        prev = state['dungeons'][cur.depth - 1]
        player.x, player.y = prev.down_stair
        state['current'] = prev
        state['log'].append(f'Ты поднимаешься: {prev.name}.')


def reach_ring(state):
    """Только внешняя кромка радиуса оружия — для подсветки."""
    player = state['player']
    return ring_cells(reach_cells(state), player.x, player.y,
                      weapon_reach(player))


# ---------- Живой мир и пошаговый бой ----------
def is_combat(state):
    return state.get('mode') == MODE_COMBAT


def _is_threat(e, player, grid):
    """Кто способен начать схватку: живой враг или встревоженный житель рядом."""
    if e.hp <= 0 or e.kind == 'chest':
        return False
    if e.kind != 'enemy' and not (e.kind == 'peaceful' and e.angry):
        return False
    dx, dy = player.x - e.x, player.y - e.y
    if max(abs(dx), abs(dy)) > SIGHT:
        return False
    return has_los(grid, e.x, e.y, player.x, player.y)


def threats_near(state):
    player, lvl = state['player'], state['current']
    return [e for e in lvl.entities if _is_threat(e, player, lvl.grid)]


def start_combat(state, reason=None):
    if is_combat(state) or state['player'].hp <= 0:
        return False
    state['mode'] = MODE_COMBAT
    state['combat_turn'] = 0
    state['calm_turns'] = 0
    state['log'].append('[БОЙ] ' + (reason or 'Начинается схватка.') + ' Время замерло.')
    return True


def leave_combat(state, quiet=False):
    if not is_combat(state):
        return False
    state['mode'] = MODE_EXPLORE
    state['calm_turns'] = 0
    if not quiet:
        state['log'].append('Опасность миновала. Мир снова живёт.')
    return True


def check_threats(state):
    """Начать бой, если рядом появился враг. True — бой только что начался."""
    if is_combat(state) or state['player'].hp <= 0:
        return False
    player = state['player']
    threats = threats_near(state)
    if not threats:
        return False
    nearest = min(threats,
                  key=lambda e: max(abs(e.x - player.x), abs(e.y - player.y)))
    return start_combat(state, f'{nearest.name} заметил тебя.')


def maybe_end_combat(state):
    if not is_combat(state) or state['player'].hp <= 0:
        return
    if threats_near(state):
        state['calm_turns'] = 0
        return
    state['calm_turns'] = state.get('calm_turns', 0) + 1
    if state['calm_turns'] >= COMBAT_CALM_TURNS:
        leave_combat(state)


def combat_turn(state):
    """Ход боя: игрок уже походил, теперь очередь существ."""
    state['clock'] = state.get('clock', 0) + 1
    state['combat_turn'] = state.get('combat_turn', 0) + 1
    monsters_turn(state)
    maybe_end_combat(state)


def _ambient_step(m, grid, occupied):
    """Шаг мирной жизни: побродить возле дома, а если ушёл далеко — вернуться."""
    dx, dy = m.home[0] - m.x, m.home[1] - m.y
    if max(abs(dx), abs(dy)) > HOME_RADIUS:
        step = ((dx > 0) - (dx < 0), 0) if abs(dx) >= abs(dy) else (0, (dy > 0) - (dy < 0))
    else:
        step = RNG.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
    nx, ny = m.x + step[0], m.y + step[1]
    if not walkable(grid, nx, ny) or (nx, ny) in occupied:
        return None
    if max(abs(nx - m.home[0]), abs(ny - m.home[1])) > HOME_RADIUS + 1:
        return None
    return step


def _livestock_step(animal, lvl, occupied, player=None, *, other_players=()):
    """Move owned livestock without entering a cell adjacent to any player."""
    directions = [
        (1, 0), (-1, 0), (0, 1), (0, -1),
        (1, 1), (1, -1), (-1, 1), (-1, -1),
    ]
    RNG.shuffle(directions)
    candidates = []
    home_x, home_y = animal.home
    players = tuple(
        candidate for candidate in (player, *other_players)
        if candidate is not None and getattr(candidate, 'hp', 1) > 0
    )

    for dx, dy in directions:
        nx, ny = animal.x + dx, animal.y + dy
        if not (0 <= nx < lvl.w and 0 <= ny < lvl.h):
            continue
        if (nx, ny) in occupied:
            continue
        if lvl.grid[ny][nx] not in (GRASS, ROAD):
            continue
        if (nx, ny) in getattr(lvl, 'crops', {}):
            continue

        home_distance = max(abs(nx - home_x), abs(ny - home_y))
        if home_distance > LIVESTOCK_HOME_RADIUS:
            continue

        player_distance = min(
            (max(abs(nx - candidate.x), abs(ny - candidate.y))
             for candidate in players),
            default=10 ** 9,
        )
        if player_distance <= 1:
            continue
        candidates.append((home_distance, player_distance, dx, dy))

    if not candidates:
        return None

    current_home_distance = max(abs(animal.x - home_x), abs(animal.y - home_y))
    if current_home_distance >= LIVESTOCK_HOME_RADIUS:
        best_home_distance = min(candidate[0] for candidate in candidates)
        candidates = [candidate for candidate in candidates
                      if candidate[0] == best_home_distance]

    _home_distance, _player_distance, dx, dy = RNG.choice(candidates)
    return dx, dy


def _livestock_ai_step(animal, lvl, occupied, players, tick, path_budget):
    """Run the same needs-driven livestock decision in solo and network modes."""
    players = tuple(
        player for player in players
        if player is not None and getattr(player, 'hp', 1) > 0
    )
    player = players[0] if players else None
    other_players = players[1:]

    if any(max(abs(animal.x - candidate.x), abs(animal.y - candidate.y)) <= 1
           for candidate in players):
        return _livestock_step(
            animal, lvl, occupied, player, other_players=other_players,
        )
    if RNG.random() > LIVESTOCK_WANDER_CHANCE:
        return None

    home_x, home_y = animal.home

    def livestock_walkable(_grid, x, y):
        if not walkable(lvl.grid, x, y):
            return False
        if lvl.grid[y][x] not in (GRASS, ROAD):
            return False
        if (x, y) in getattr(lvl, 'crops', {}):
            return False
        if max(abs(x - home_x), abs(y - home_y)) > LIVESTOCK_HOME_RADIUS:
            return False
        if any(max(abs(x - candidate.x), abs(y - candidate.y)) <= 1
               for candidate in players):
            return False
        return True

    decision = decide_wildlife_action(
        animal, None, lvl.grid, occupied, tick,
        flee_radius=0, flee_ticks=0, graze_ticks=4,
        forage_radius=LIVESTOCK_HOME_RADIUS,
        forage_tiles=(GRASS,), walkable=livestock_walkable,
        bfs_step=path_budget.for_npc(animal, livestock_walkable),
    )
    step = decision.step
    if step is None and decision.state != 'graze':
        step = _livestock_step(
            animal, lvl, occupied, player, other_players=other_players,
        )
    return step


def _penned_animal_step(animal, lvl, occupied):
    """Животное гуляет только внутри своего загона и не проходит через калитку."""
    bounds = getattr(animal, 'pen_bounds', None)
    if not bounds:
        return _ambient_step(animal, lvl.grid, occupied)
    x0, y0, x1, y1 = bounds
    options = [(1, 0), (-1, 0), (0, 1), (0, -1),
               (1, 1), (1, -1), (-1, 1), (-1, -1)]
    RNG.shuffle(options)
    for dx, dy in options:
        nx, ny = animal.x + dx, animal.y + dy
        if not (x0 <= nx <= x1 and y0 <= ny <= y1):
            continue
        if (nx, ny) in occupied:
            continue
        if not walkable(lvl.grid, nx, ny):
            continue
        if (nx, ny) in getattr(lvl, 'crops', {}):
            continue
        return dx, dy
    return None


def _penned_animal_ai_step(animal, lvl, occupied, tick, path_budget):
    """Run the same pen-bounded needs-driven AI in solo and network modes."""
    if RNG.random() > LIVESTOCK_WANDER_CHANCE:
        return None
    x0, y0, x1, y1 = animal.pen_bounds

    def pen_walkable(_grid, x, y):
        return (
            x0 <= x <= x1 and y0 <= y <= y1
            and walkable(lvl.grid, x, y)
            and lvl.grid[y][x] == GRASS
            and (x, y) not in getattr(lvl, 'crops', {})
        )

    decision = decide_wildlife_action(
        animal, None, lvl.grid, occupied, tick,
        flee_radius=0, flee_ticks=0, graze_ticks=4,
        forage_radius=max(x1 - x0, y1 - y0),
        forage_tiles=(GRASS,), walkable=pen_walkable,
        bfs_step=path_budget.for_npc(animal, pen_walkable),
    )
    step = decision.step
    if step is None and decision.state != 'graze':
        step = _penned_animal_step(animal, lvl, occupied)
    return step


def _share_wildlife_alarm(entities, players, grid, tick):
    """Share direct player sightings with nearby members of the same species.

    Every living player on the level may independently trigger a local alarm.
    Only direct sightings create signals; received memories are never relayed.
    Spatial buckets bound recipient lookup to nearby species members.
    """
    players = tuple(sorted(
        (player for player in players
         if player is not None and getattr(player, 'hp', 0) > 0),
        key=lambda player: (player.y, player.x),
    ))
    if not players:
        return 0

    members_by_cell = {}
    for entity in entities:
        if entity.hp <= 0 or entity.kind != 'animal':
            continue
        species = getattr(entity, 'wildlife_profile', None)
        profile = WILDLIFE_PROFILES.get(species)
        if profile is None:
            continue
        radius = max(1, int(profile.get('alarm_radius', profile['flee_radius'])))
        cell = (species, entity.x // radius, entity.y // radius)
        members_by_cell.setdefault(cell, []).append(entity)

    sightings = []
    for source in entities:
        if source.hp <= 0 or source.kind != 'animal':
            continue
        species = getattr(source, 'wildlife_profile', None)
        profile = WILDLIFE_PROFILES.get(species)
        if profile is None:
            continue
        visible, distance = perceive_target(
            source, players, grid, SIGHT, has_los,
        )
        if visible is None or distance > profile['flee_radius']:
            continue
        radius = max(1, int(profile.get('alarm_radius', profile['flee_radius'])))
        sightings.append((source, species, (visible.x, visible.y), radius))

    alerts = {}
    for source, species, threat_position, radius in sightings:
        bucket_x, bucket_y = source.x // radius, source.y // radius
        for offset_y in (-1, 0, 1):
            for offset_x in (-1, 0, 1):
                cell = (species, bucket_x + offset_x, bucket_y + offset_y)
                for receiver in members_by_cell.get(cell, ()):
                    if receiver is source:
                        continue
                    if (abs(receiver.x - source.x) > radius
                            or abs(receiver.y - source.y) > radius):
                        continue
                    candidate = (abs(receiver.x - source.x),
                                 source.y, source.x, threat_position)
                    previous = alerts.get(receiver)
                    if previous is None or candidate[:3] < previous[:3]:
                        alerts[receiver] = candidate

    for receiver, (_distance, _source_y, _source_x, threat_position) in alerts.items():
        last_seen_tick = getattr(receiver, 'ai_last_seen_tick', None)
        if last_seen_tick is not None and last_seen_tick > tick:
            continue
        receiver.ai_last_seen_position = threat_position
        receiver.ai_last_seen_tick = tick

    return len(alerts)



def world_tick(state):
    """Один тик живого мира: существа бродят, но никого не бьют."""
    if is_combat(state) or state['player'].hp <= 0:
        return
    state['clock'] = state.get('clock', 0) + 1
    advance_day_clock(state)
    _advance_crops(state)
    advance_livestock(state)
    # Жители поверхности продолжают жить даже тогда, когда игрок исследует пещеры.
    update_villagers(state)
    advance_village_production(state)
    player, lvl = state['player'], state['current']
    grid = lvl.grid
    occupied = VersionedSet((e.x, e.y) for e in lvl.entities)
    occupied.add((player.x, player.y))
    tick = state['clock']
    update_ambient_chatter(lvl, (player,), tick)
    _share_wildlife_alarm(lvl.entities, (player,), grid, tick)
    path_budget = PathfindingBudget(
        bfs_step, max_requests=max(16, min(64, 8 + len(lvl.entities) // 8)),
        bfs_path=bfs_path,
    )

    # Rotation plus stable per-NPC phases prevents far-away actors from being
    # perpetually skipped when the level reaches its pathfinding budget.
    for m in rotated_entities(lvl.entities, tick):
        if m.hp <= 0 or m.kind == 'chest':
            continue
        # Жители деревень двигаются по профессии и расписанию в update_villagers().
        if getattr(m, 'profession', None):
            continue

        if m.kind != 'livestock':
            distance = max(abs(m.x - player.x), abs(m.y - player.y))
            urgent_alarm = (
                m.kind == 'animal'
                and getattr(m, 'wildlife_profile', None) is not None
                and getattr(m, 'ai_last_seen_tick', None) == tick
            )
            if not should_update_npc(
                m, tick, distance, SIGHT, urgent=urgent_alarm,
            ):
                step = path_budget.cached_step(
                    m, grid, (m.x, m.y), occupied, walkable,
                )
                if step:
                    occupied.discard((m.x, m.y))
                    m.x += step[0]
                    m.y += step[1]
                    occupied.add((m.x, m.y))
                continue

        hostile = m.kind == 'enemy' or (m.kind == 'peaceful' and m.angry)
        profile = WILDLIFE_PROFILES.get(getattr(m, 'wildlife_profile', None))
        visible, distance = perceive_target(m, (player,), grid, SIGHT, has_los)
        uses_shared_ai = (
            hostile or profile is not None
            or (getattr(m, 'skittish', False) and visible is not None and distance <= 4)
            or (m.kind == 'animal' and m.angry and visible is not None)
        )

        if m.kind == 'livestock':
            step = _livestock_ai_step(m, lvl, occupied, (player,), tick, path_budget)
        elif uses_shared_ai:
            decision = decide_npc_action(
                m, visible, grid, occupied, tick,
                hostile=hostile, wildlife_profile=profile,
                forage_tiles=(GRASS,), walkable=walkable,
                bfs_step=path_budget.for_npc(m, walkable),
                has_los=has_los, in_reach=in_reach,
                sight=SIGHT, memory_ticks=5,
                flee_radius=SIGHT if m.kind == 'animal' and m.angry else 4,
            )
            # Вне пошагового боя NPC только занимают позицию; check_threats()
            # переводит игру в бой, если решение уже требует атаки.
            step = None if decision.should_attack else decision.step
        elif m.kind == 'animal' and getattr(m, 'pen_bounds', None):
            step = _penned_animal_ai_step(m, lvl, occupied, tick, path_budget)
        else:
            chance = PATROL_CHANCE if m.kind == 'enemy' else PATROL_CHANCE * 1.4
            if RNG.random() > chance:
                continue
            step = _ambient_step(m, grid, occupied)

        if step:
            occupied.discard((m.x, m.y))
            m.x += step[0]
            m.y += step[1]
            occupied.add((m.x, m.y))

    check_threats(state)
