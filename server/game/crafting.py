"""Server-authoritative crafting and production-station placement."""

from config import CAVE, DIRT, FLOOR, GRASS, ROAD
from data import CRAFTING_STATIONS, ITEMS, RECIPES
from mechanics import entity_at

BUILDABLE_TILES = frozenset((GRASS, ROAD, DIRT, CAVE, FLOOR))


def _station_parts(structure):
    if isinstance(structure, dict):
        return structure.get('type'), structure.get('x'), structure.get('y')
    return (
        getattr(structure, 'type', None),
        getattr(structure, 'x', None),
        getattr(structure, 'y', None),
    )


def _has_nearby_station(state, station_id):
    """Return whether the required station is within its configured range."""
    player = state['player']
    level = state.get('current')
    config = CRAFTING_STATIONS.get(station_id)
    if level is None or config is None:
        return False

    reach = config.get('range', 1)
    if type(reach) is not int or reach < 0:
        return False

    for structure in getattr(level, 'structures', ()) or ():
        kind, x, y = _station_parts(structure)
        if kind != station_id or type(x) is not int or type(y) is not int:
            continue
        if max(abs(x - player.x), abs(y - player.y)) <= reach:
            return True
    return False


def _missing_items(inventory, costs):
    return [
        ITEMS[item_id]['name']
        for item_id, amount in costs.items()
        if not inventory.has(item_id, amount)
    ]


def _consume_items(inventory, costs):
    """Consume a validated cost, restoring earlier stacks on an unexpected failure."""
    removed = []
    for item_id, amount in costs.items():
        if not inventory.remove(item_id, amount):
            for previous_id, previous_amount in removed:
                inventory.add(previous_id, previous_amount)
            return False
        removed.append((item_id, amount))
    return True


def craft_recipe(state, recipe_id):
    """Craft one recipe after validating its definition, station and ingredients."""
    if not isinstance(recipe_id, str):
        return 'Неизвестный рецепт.'
    recipe = RECIPES.get(recipe_id)
    if recipe is None:
        return 'Неизвестный рецепт.'
    if not isinstance(recipe, dict):
        return 'Рецепт настроен некорректно.'

    ingredients = recipe.get('ingredients')
    result_id = recipe.get('result')
    amount = recipe.get('amount', 1)
    if (
        not isinstance(ingredients, dict)
        or not ingredients
        or any(
            not isinstance(item_id, str)
            or item_id not in ITEMS
            or type(required) is not int
            or required < 1
            for item_id, required in ingredients.items()
        )
        or not isinstance(result_id, str)
        or result_id not in ITEMS
        or type(amount) is not int
        or amount < 1
    ):
        return 'Рецепт настроен некорректно.'

    station_id = recipe.get('station')
    if station_id is not None:
        station = CRAFTING_STATIONS.get(station_id) if isinstance(station_id, str) else None
        if not isinstance(station, dict):
            return 'Рецепт настроен некорректно.'
        if not _has_nearby_station(state, station_id):
            return f'Для этого рецепта нужна станция: {station["name"]}.'

    inventory = state['player'].inventory
    missing = _missing_items(inventory, ingredients)
    if missing:
        return 'Не хватает: ' + ', '.join(missing) + '.'

    if not _consume_items(inventory, ingredients):
        return 'Не удалось списать ингредиенты; инвентарь восстановлен.'

    inventory.add(result_id, amount)
    verb = 'Приготовлено' if recipe.get('category') == 'cooking' else 'Создано'
    return f'{verb}: {ITEMS[result_id]["name"]} x{amount}.'


def place_station(state, station_id, dx, dy, *, occupied=()):
    """Place a production station on an adjacent valid tile and pay its cost.

    Stations are map fixtures rather than entities: they do not block movement,
    but their cells cannot hold another station, crop or living entity.
    """
    if not isinstance(station_id, str):
        return 'Неизвестная станция.'
    station = CRAFTING_STATIONS.get(station_id)
    if not isinstance(station, dict):
        return 'Неизвестная станция.'
    if (
        type(dx) is not int or type(dy) is not int
        or max(abs(dx), abs(dy)) != 1
    ):
        return 'Выбери одну из соседних клеток.'

    level = state.get('current')
    if level is None:
        return 'Здесь нельзя разместить станцию.'
    player = state['player']
    x, y = player.x + dx, player.y + dy
    if not (0 <= x < level.w and 0 <= y < level.h):
        return 'За пределами карты строить нельзя.'
    if level.grid[y][x] not in BUILDABLE_TILES:
        return 'На этой поверхности станцию разместить нельзя.'
    if (x, y) in getattr(level, 'crops', {}):
        return 'Нельзя ставить станцию на грядку.'
    if any(
        entity.hp > 0 and (entity.x, entity.y) == (x, y)
        for entity in level.entities
    ):
        return 'Клетка занята существом или сундуком.'
    if (x, y) in set(occupied):
        return 'Клетка занята другим игроком.'
    for structure in getattr(level, 'structures', ()) or ():
        _kind, sx, sy = _station_parts(structure)
        if (sx, sy) == (x, y):
            return 'На этой клетке уже установлена станция.'

    cost = station.get('cost')
    if (
        not isinstance(cost, dict) or not cost
        or any(
            not isinstance(item_id, str) or item_id not in ITEMS
            or type(amount) is not int or amount < 1
            for item_id, amount in cost.items()
        )
    ):
        return 'Стоимость станции настроена некорректно.'

    inventory = player.inventory
    missing = _missing_items(inventory, cost)
    if missing:
        return 'Не хватает материалов: ' + ', '.join(missing) + '.'
    if not _consume_items(inventory, cost):
        return 'Не удалось списать материалы; инвентарь восстановлен.'

    level.structures.append({
        'type': station_id,
        'x': x,
        'y': y,
        'name': station['name'],
        'glyph': station.get('glyph', '?'),
    })
    return f'Установлена станция: {station["name"]}.'
