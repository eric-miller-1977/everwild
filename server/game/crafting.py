"""Единая серверная система изготовления предметов по рецептам."""

from data import CRAFTING_STATIONS, ITEMS, RECIPES


def _has_nearby_station(state, station_id):
    """Проверяет наличие нужной постройки рядом с игроком.

    Формат записи постройки уровня: {'type': station_id, 'x': int, 'y': int}.
    Доступ к рецепту разрешён с клетки постройки или с соседней клетки.
    """
    player = state['player']
    level = state.get('current')
    if level is None:
        return False

    station_cfg = CRAFTING_STATIONS.get(station_id)
    if station_cfg is None:
        return False
    reach = station_cfg.get('range', 1)
    if type(reach) is not int or reach < 0:
        return False

    structures = getattr(level, 'structures', ()) or ()
    if isinstance(structures, dict):
        structures = structures.values()

    for structure in structures:
        if isinstance(structure, dict):
            kind = structure.get('type')
            x, y = structure.get('x'), structure.get('y')
        else:
            kind = getattr(structure, 'type', None)
            x, y = getattr(structure, 'x', None), getattr(structure, 'y', None)
        if kind != station_id or type(x) is not int or type(y) is not int:
            continue
        if max(abs(x - player.x), abs(y - player.y)) <= reach:
            return True
    return False


def craft_recipe(state, recipe_id):
    """Изготавливает предмет по рецепту; ингредиенты списываются атомарно."""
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
    if (not isinstance(ingredients, dict)
            or not ingredients
            or any(not isinstance(item_id, str) or item_id not in ITEMS
                   or type(required) is not int or required < 1
                   for item_id, required in ingredients.items())
            or not isinstance(result_id, str)
            or result_id not in ITEMS
            or type(amount) is not int
            or amount < 1):
        return 'Рецепт настроен некорректно.'

    station_id = recipe.get('station')
    if station_id is not None:
        if not isinstance(station_id, str) or station_id not in CRAFTING_STATIONS:
            return 'Рецепт настроен некорректно.'
        if not _has_nearby_station(state, station_id):
            station_name = CRAFTING_STATIONS[station_id]['name']
            return f'Для этого рецепта нужна станция: {station_name}.'

    inventory = state['player'].inventory
    missing = [
        ITEMS[item_id]['name']
        for item_id, required in ingredients.items()
        if not inventory.has(item_id, required)
    ]
    if missing:
        return 'Не хватает: ' + ', '.join(missing) + '.'

    removed = []
    for item_id, required in ingredients.items():
        if not inventory.remove(item_id, required):
            # Защита от частичного списания при неожиданном отказе инвентаря.
            for previous_id, previous_amount in removed:
                inventory.add(previous_id, previous_amount)
            return 'Не удалось списать ингредиенты; инвентарь восстановлен.'
        removed.append((item_id, required))

    inventory.add(result_id, amount)
    verb = 'Приготовлено' if recipe.get('category') == 'cooking' else 'Создано'
    return f'{verb}: {ITEMS[result_id]["name"]} x{amount}.'
