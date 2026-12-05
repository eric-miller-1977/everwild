"""Междеревенская торговля: грузы, маршруты, караваны и расчёты."""
from heapq import heappop, heappush

from config import ROAD, WALKABLE

# Оптовые цены в золоте за единицу. Они не создают деньги: покупатель
# платит из своей казны, а продавец получает ровно ту же сумму.
WHOLESALE_PRICES = {
    'wheat': 3,
    'potato': 3,
    'carrot': 3,
    'meat': 4,
    'milk': 5,
    'egg': 3,
    'wool': 6,
    'hay': 2,
    'wood': 3,
    'stone': 1,
    'iron_ore': 7,
    'bread': 4,
    'vegetable_stew': 7,
}

EXPORT_ITEMS = tuple(WHOLESALE_PRICES)
LOAD_INTERVAL = 45          # игровые тики между попытками погрузки
LOAD_PER_ITEM = 4           # максимум единиц одного товара в одном караване
MAX_ITEM_TYPES = 4          # максимум разных товаров в одном грузе
MOVE_INTERVAL = 2           # караван делает шаг раз в 2 мировых тика
BLOCKED_REPATH_TICKS = 6
MARKET_RADIUS = 3


def _manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _trader_for(world, village_id):
    return next((entity for entity in world.entities
                 if getattr(entity, 'settlement_id', None) == village_id
                 and getattr(entity, 'profession', None) == 'trader'
                 and entity.hp > 0), None)


def _market_anchor(world, settlement):
    trader = _trader_for(world, settlement.village_id)
    if trader is not None:
        return tuple(getattr(trader, 'work_pos', (trader.x, trader.y)))
    return tuple(settlement.center)


def _market_goals(world, settlement, mover):
    """Свободные клетки вокруг торговой точки поселения."""
    anchor = _market_anchor(world, settlement)
    x0, y0, x1, y1 = settlement.bounds
    occupied = {(e.x, e.y) for e in world.entities
                if e is not mover and e.hp > 0}
    for radius in (MARKET_RADIUS, MARKET_RADIUS + 2, 7):
        goals = []
        for y in range(max(y0, anchor[1] - radius),
                       min(y1, anchor[1] + radius) + 1):
            for x in range(max(x0, anchor[0] - radius),
                           min(x1, anchor[0] + radius) + 1):
                pos = (x, y)
                if pos in occupied or world.grid[y][x] not in WALKABLE:
                    continue
                goals.append(pos)
        if goals:
            return set(goals), anchor, radius
    return set(), anchor, MARKET_RADIUS


def _find_path(world, start, goals, mover, player=None, player_cells=()):
    """A* для длинных караванных маршрутов к любой из рыночных клеток.

    В отличие от локального BFS в mechanics.py, здесь разные стоимости шага:
    дорога дешевле травы. Эвристика направляет поиск к множеству целей рынка.
    """
    goals = set(goals)
    if not goals:
        return None
    if start in goals:
        return []

    blocked = {(e.x, e.y) for e in world.entities
               if e is not mover and e.hp > 0}
    if player is not None:
        blocked.add((player.x, player.y))
    blocked.update(player_cells)
    goals.difference_update(blocked)
    if not goals:
        return None

    # Для допустимой эвристики используем расстояние до центра рынка минус
    # радиус области прибытия. Шаги только ортогональные.
    target = min(goals, key=lambda p: _manhattan(start, p))
    radius = max((_manhattan(target, p) for p in goals), default=0)

    def heuristic(pos):
        return max(0, _manhattan(pos, target) - radius)

    queue = []
    heappush(queue, (heuristic(start), 0, start))
    cost = {start: 0}
    parent = {start: None}
    found = None
    width = world.w
    height = world.h

    while queue:
        _priority, current_cost, current = heappop(queue)
        if current_cost != cost.get(current):
            continue
        if current in goals:
            found = current
            break
        x, y = current
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (x + dx, y + dy)
            nx, ny = nxt
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            if nxt in blocked or world.grid[ny][nx] not in WALKABLE:
                continue
            # По дорогам каравану проще и быстрее идти, но он может ехать
            # и по обычной траве, если дорога не проходит напрямую.
            step_cost = 1 if world.grid[ny][nx] == ROAD else 2
            new_cost = current_cost + step_cost
            if new_cost >= cost.get(nxt, 10**12):
                continue
            cost[nxt] = new_cost
            parent[nxt] = current
            heappush(queue, (new_cost + heuristic(nxt), new_cost, nxt))

    if found is None:
        return None
    path = []
    node = found
    while node != start:
        path.append(node)
        node = parent[node]
    path.reverse()
    return path


def _cargo_snapshot(settlement):
    return {item: amount for item, amount in settlement.trader_cargo.items()
            if amount > 0}


def _trade_price(item_id, buyer, amount_needed):
    base = WHOLESALE_PRICES.get(item_id, 2)
    target = max(1, buyer.demand_targets.get(item_id, 1))
    # Чем ниже запас относительно потребности, тем выше цена, но надбавка
    # ограничена 40%, чтобы крупная поставка не опустошала казну мгновенно.
    shortage = min(1.0, max(0.0, amount_needed / target))
    return max(1, int(round(base * (1.0 + 0.4 * shortage))))


def _best_destination(world, source, cargo):
    """Ищет поселение с реальным спросом и достаточной казной."""
    candidates = []
    for buyer in getattr(world, 'settlements', ()):
        if buyer.village_id == source.village_id:
            continue
        distance = _manhattan(source.center, buyer.center)
        if distance <= 0:
            continue
        value = 0
        purchasable = {}
        for item_id, cargo_amount in cargo.items():
            target = buyer.demand_targets.get(item_id, 0)
            deficit = max(0, target - buyer.count(item_id))
            if deficit <= 0:
                continue
            price = _trade_price(item_id, buyer, deficit)
            amount = min(cargo_amount, deficit, buyer.treasury // price)
            if amount <= 0:
                continue
            purchasable[item_id] = (amount, price)
            value += amount * price
        if value:
            # При сопоставимой выручке предпочтительнее более короткая поездка.
            score = value * 1000 // (distance + 10)
            candidates.append((score, -distance, buyer.village_id,
                               buyer, purchasable))

    if not candidates:
        return None
    _score, _distance, _village_id, buyer, purchasable = max(candidates)
    return buyer, purchasable


def _set_trader_cargo(trader, settlement):
    # Один словарь — единый источник истины. Никакого двойного учёта груза.
    trader.cargo = settlement.trader_cargo


def _start_trip(state, source, trader, buyer, status='outbound'):
    world = state['world']
    goals, _anchor, _radius = _market_goals(world, buyer, trader)
    path = _find_path(world, (trader.x, trader.y), goals,
                      trader, state.get('player'))
    # None means that no route exists. An empty path means the trader is
    # already standing on a valid market tile and must arrive immediately.
    if path is None:
        return False

    trader.caravan_status = status
    trader.caravan_active = True
    trader.caravan_source = source.village_id
    trader.caravan_destination = buyer.village_id
    trader.caravan_path = list(path)
    trader.caravan_last_move = int(state.get('clock', 0))
    trader.caravan_blocked = 0
    trader.current_task = (
        f"везёт товары в {buyer.name}" if status == 'outbound'
        else f"возвращается в {source.name}"
    )
    trader.schedule_target = tuple(path[-1]) if path else (trader.x, trader.y)
    trader.cargo = source.trader_cargo

    if status == 'outbound':
        manifest = _cargo_snapshot(source)
        route = {
            'from': source.village_id,
            'to': buyer.village_id,
            'day': int(state.get('day_number', 1)),
            'items': manifest,
            'status': 'в пути',
        }
        source.trade_routes.append(route)
        if len(source.trade_routes) > 30:
            del source.trade_routes[:-30]
        trader.caravan_route_record = route
        source.ledger.append({
            'kind': 'caravan_departure', 'amount': sum(manifest.values()),
            'description': f'Караван отправился в {buyer.name}',
        })
    if not path:
        _arrive(state, trader)
    return True


def load_trader_cargo(state, settlement):
    """Загружает излишки и отправляет торговца, если найден покупатель."""
    world = state['world']
    clock = int(state.get('clock', 0))
    trader = _trader_for(world, settlement.village_id)
    if trader is None:
        return
    _set_trader_cargo(trader, settlement)
    if getattr(trader, 'caravan_status', None) in ('outbound', 'returning'):
        return
    if state.get('day_phase') not in ('dawn', 'day'):
        return
    if (trader.x, trader.y) != tuple(getattr(trader, 'work_pos', (trader.x, trader.y))):
        return
    if clock - settlement.last_cargo_clock < LOAD_INTERVAL:
        return

    cargo = settlement.trader_cargo
    loaded_types = sum(1 for amount in cargo.values() if amount > 0)
    for item_id in EXPORT_ITEMS:
        current = cargo.get(item_id, 0)
        room = max(0, LOAD_PER_ITEM - current)
        if room <= 0:
            continue
        if current <= 0 and loaded_types >= MAX_ITEM_TYPES:
            continue
        keep = max(2, settlement.demand_targets.get(item_id, 0) // 2)
        amount = settlement.reserve_surplus(item_id, keep, room)
        if amount and current <= 0:
            loaded_types += 1
    settlement.last_cargo_clock = clock

    cargo = _cargo_snapshot(settlement)
    if not cargo:
        return
    destination = _best_destination(world, settlement, cargo)
    if destination is None:
        settlement.ledger.append({
            'kind': 'caravan_waiting', 'amount': sum(cargo.values()),
            'description': 'Груз ждёт подходящего покупателя',
        })
        trader.current_task = 'ждёт покупателя для отправки груза'
        return
    buyer, _purchasable = destination
    if not _start_trip(state, settlement, trader, buyer, 'outbound'):
        settlement.ledger.append({
            'kind': 'caravan_route_failed', 'amount': sum(cargo.values()),
            'description': f'Не удалось проложить путь до {buyer.name}',
        })


def _sell_cargo(source, buyer, trader, state):
    cargo = source.trader_cargo
    sold_total = 0
    paid_total = 0
    sold_manifest = {}
    for item_id, cargo_amount in list(cargo.items()):
        deficit = max(0, buyer.demand_targets.get(item_id, 0) - buyer.count(item_id))
        if deficit <= 0:
            continue
        unit_price = _trade_price(item_id, buyer, deficit)
        amount = min(cargo_amount, deficit, buyer.treasury // unit_price)
        if amount <= 0:
            continue
        payment = amount * unit_price
        # Покупатель платит первым. После успешного списания товар переходит
        # на его склад, а продавец получает ровно ту же сумму.
        if not buyer.debit(payment,
                           f'Покупка {item_id} у каравана из {source.name}'):
            continue
        buyer.deposit(item_id, amount,
                      f'Поставка {item_id} караваном из {source.name}')
        source.credit(payment,
                      f'Продажа {item_id} деревне {buyer.name}')
        remaining = cargo_amount - amount
        if remaining > 0:
            cargo[item_id] = remaining
        else:
            cargo.pop(item_id, None)
        sold_total += amount
        paid_total += payment
        sold_manifest[item_id] = amount

        source.ledger.append({
            'kind': 'trade_export', 'item': item_id, 'amount': amount,
            'gold': payment,
            'description': f'Продажа караваном в {buyer.name}',
        })
        buyer.ledger.append({
            'kind': 'trade_import', 'item': item_id, 'amount': amount,
            'gold': payment,
            'description': f'Покупка у каравана из {source.name}',
        })

    if sold_total:
        route = getattr(trader, 'caravan_route_record', None)
        if route is not None:
            route['sold'] = dict(sold_manifest)
            route['gold'] = paid_total
            requested = sum(route.get('items', {}).values())
            route['status'] = ('доставлен' if sold_total >= requested
                               else 'частично продан')
        buyer.trade_routes.append({
            'from': source.village_id,
            'to': buyer.village_id,
            'day': int(state.get('day_number', 1)),
            'items': dict(sold_manifest),
            'gold': paid_total,
            'status': 'получено',
        })
        if len(buyer.trade_routes) > 30:
            del buyer.trade_routes[:-30]
        trader.current_task = f'продал {sold_total} ед. товаров за {paid_total} зол.'
        state['log'].append(
            f'Караван доставил товары в {buyer.name}: '
            f'{sold_total} ед., получено {paid_total} золота.'
        )
    else:
        route = getattr(trader, 'caravan_route_record', None)
        if route is not None:
            route['status'] = 'не нашёл покупателя'
        state['log'].append(f'В {buyer.name} не нашлось спроса или средств на груз каравана.')


def _finish_return(source, trader, state):
    cargo = source.trader_cargo
    returned = sum(cargo.values())
    for item_id, amount in list(cargo.items()):
        if amount > 0:
            source.deposit(item_id, amount,
                           'Непроданный товар возвращён на склад')
    cargo.clear()
    trader.cargo = cargo
    trader.caravan_status = None
    trader.caravan_active = False
    trader.caravan_source = None
    trader.caravan_destination = None
    trader.caravan_path = []
    trader.caravan_blocked = 0
    trader.caravan_route_record = None
    trader.current_task = 'вернулся на рынок'
    source.last_cargo_clock = int(state.get('clock', 0))
    if returned:
        source.ledger.append({
            'kind': 'cargo_return', 'amount': returned,
            'description': 'Непроданные товары вернулись на склад',
        })


def _arrive(state, trader):
    settlements = state['world'].settlements
    status = getattr(trader, 'caravan_status', None)
    source_id = getattr(trader, 'caravan_source', None)
    destination_id = getattr(trader, 'caravan_destination', None)
    if not (isinstance(source_id, int) and isinstance(destination_id, int)
            and 0 <= source_id < len(settlements)
            and 0 <= destination_id < len(settlements)):
        return
    source = settlements[source_id]
    destination = settlements[destination_id]

    if status == 'outbound':
        _sell_cargo(source, destination, trader, state)
        trader.caravan_status = 'returning'
        trader.current_task = f"возвращается в {source.name}"
        if not _start_trip(state, source, trader, source, 'returning'):
            # Товар и деньги остаются учтёнными; повторим построение пути позже.
            trader.caravan_status = 'returning'
            trader.caravan_path = []
            trader.caravan_last_move = int(state.get('clock', 0))
    elif status == 'returning':
        _finish_return(source, trader, state)


def _repath(state, trader, target_settlement):
    goals, _anchor, _radius = _market_goals(state['world'], target_settlement, trader)
    path = _find_path(
        state['world'], (trader.x, trader.y), goals, trader,
        state.get('player'), state.get('player_cells', ()))
    if path is None:
        return False
    trader.caravan_path = list(path)
    trader.caravan_blocked = 0
    return True


def _log_blocked_route(state, trader, target):
    """Сообщает о проблеме маршрута с ограничением частоты сообщений."""
    clock = int(state.get('clock', 0))
    last_log = getattr(trader, 'caravan_last_block_log', None)
    if last_log is not None and clock - last_log < 60:
        return
    trader.caravan_last_block_log = clock
    message = f'Караван не может найти свободный путь к рынку: {target.name}.'
    state.setdefault('log', []).append(message)
    source_id = getattr(trader, 'caravan_source', None)
    settlements = getattr(state.get('world'), 'settlements', ())
    if isinstance(source_id, int) and 0 <= source_id < len(settlements):
        settlements[source_id].ledger.append({
            'kind': 'caravan_route_blocked', 'amount': 0,
            'description': message,
        })


def advance_caravans(state):
    """Двигает видимых на карте торговцев и завершает сделки по прибытии."""
    world = state['world']
    settlements = getattr(world, 'settlements', ())
    if not settlements:
        return
    clock = int(state.get('clock', 0))
    player = state.get('player')
    occupied = {(e.x, e.y) for e in world.entities if e.hp > 0}
    occupied.update(state.get('player_cells', ()))
    if (player is not None and state.get('current') is world
            and not state.get('player_cells')):
        occupied.add((player.x, player.y))

    for trader in world.entities:
        status = getattr(trader, 'caravan_status', None)
        if status not in ('outbound', 'returning'):
            continue
        source_id = getattr(trader, 'caravan_source', None)
        destination_id = getattr(trader, 'caravan_destination', None)
        if not (isinstance(source_id, int) and isinstance(destination_id, int)
                and 0 <= source_id < len(settlements)
                and 0 <= destination_id < len(settlements)):
            continue
        source = settlements[source_id]
        target = settlements[destination_id] if status == 'outbound' else source

        path = getattr(trader, 'caravan_path', []) or []
        if not path:
            goals, _anchor, _radius = _market_goals(world, target, trader)
            if (trader.x, trader.y) in goals:
                _arrive(state, trader)
                continue
            if clock - getattr(trader, 'caravan_last_move', -MOVE_INTERVAL) >= BLOCKED_REPATH_TICKS:
                trader.caravan_last_move = clock
                if not _repath(state, trader, target):
                    _log_blocked_route(state, trader, target)
            continue

        if clock - getattr(trader, 'caravan_last_move', 0) < MOVE_INTERVAL:
            continue
        trader.caravan_last_move = clock
        next_pos = path[0]
        if next_pos in occupied:
            trader.caravan_blocked = getattr(trader, 'caravan_blocked', 0) + 1
            if trader.caravan_blocked >= BLOCKED_REPATH_TICKS:
                if not _repath(state, trader, target):
                    trader.caravan_blocked = 0
                    _log_blocked_route(state, trader, target)
            continue

        occupied.discard((trader.x, trader.y))
        trader.x, trader.y = next_pos
        occupied.add(next_pos)
        trader.caravan_path = path[1:]
        trader.caravan_blocked = 0
        trader.current_task = (
            f"везёт товары в {target.name}" if status == 'outbound'
            else f"возвращается в {source.name}"
        )
        if not trader.caravan_path:
            _arrive(state, trader)
