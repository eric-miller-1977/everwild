"""Tests for the unified server-authoritative recipe system."""
from pathlib import Path
import sys

import pytest

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from crafting import craft_recipe, place_station  # noqa: E402
from data import RECIPES  # noqa: E402
from entities import Level, Player  # noqa: E402
from inventory import Inventory  # noqa: E402
from trading import craft_food  # noqa: E402


def make_state():
    player = Player(2, 2)
    player.inventory = Inventory()
    level = Level("Crafting test", [[0] * 7 for _ in range(7)])
    return {
        "player": player,
        "world": level,
        "current": level,
        "log": [],
    }


def test_legacy_food_api_uses_unified_recipe_engine():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wheat", 3)
    inventory.add("wood", 2)
    state["current"].structures.append({"type": "campfire", "x": 3, "y": 2})

    assert craft_food(state, "bread") == "Приготовлено: Хлеб x1."
    assert inventory.count("wheat") == 1
    assert inventory.count("wood") == 1
    assert inventory.count("bread") == 1


def test_unified_registry_can_create_non_food_materials():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 4)
    state["current"].structures.append({"type": "workbench", "x": 3, "y": 2})

    assert craft_recipe(state, "wooden_board") == "Создано: Доска x1."
    assert inventory.count("wood") == 2
    assert inventory.count("board") == 1


def test_missing_ingredients_leave_all_stacks_unchanged():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wheat", 2)
    state["current"].structures.append({"type": "campfire", "x": 3, "y": 2})
    before = dict(inventory._items)

    assert craft_recipe(state, "bread").startswith("Не хватает:")
    assert inventory._items == before


def test_unknown_or_malformed_recipe_id_is_rejected():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 3)
    before = dict(inventory._items)

    assert craft_recipe(state, "missing_recipe") == "Неизвестный рецепт."
    assert craft_recipe(state, ["wooden_board"]) == "Неизвестный рецепт."
    assert inventory._items == before


def test_recipe_with_required_station_checks_server_world_and_range(monkeypatch):
    state = make_state()
    player = state["player"]
    inventory = player.inventory
    inventory.add("iron_ore", 1)

    recipe = {
        "name": "Пробная заготовка",
        "category": "materials",
        "ingredients": {"iron_ore": 1},
        "result": "board",
        "amount": 2,
        "station": "workbench",
    }
    monkeypatch.setitem(RECIPES, "test_workbench_recipe", recipe)

    before = dict(inventory._items)
    assert craft_recipe(state, "test_workbench_recipe") == (
        "Для этого рецепта нужна станция: Верстак."
    )
    assert inventory._items == before

    state["current"].structures.append({
        "type": "workbench", "x": 5, "y": 2,
    })
    assert craft_recipe(state, "test_workbench_recipe") == (
        "Для этого рецепта нужна станция: Верстак."
    )
    assert inventory._items == before

    state["current"].structures[:] = [{
        "type": "workbench", "x": 3, "y": 3,
    }]
    assert craft_recipe(state, "test_workbench_recipe") == "Создано: Доска x2."
    assert inventory.count("iron_ore") == 0
    assert inventory.count("board") == 2


def test_invalid_recipe_definition_is_rejected_without_consumption(monkeypatch):
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 2)
    before = dict(inventory._items)

    monkeypatch.setitem(RECIPES, "bad_recipe", {
        "name": "Повреждённый рецепт",
        "ingredients": {"wood": True},
        "result": "board",
    })

    assert craft_recipe(state, "bad_recipe") == "Рецепт настроен некорректно."
    assert inventory._items == before



def test_station_placement_consumes_cost_and_unlocks_station_recipe():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 4)
    inventory.add("stone", 2)

    assert place_station(state, "campfire", 1, 0) == (
        "Установлена станция: Костёр."
    )
    assert inventory.count("wood") == 0
    assert inventory.count("stone") == 0
    assert state["current"].structures == [{
        "type": "campfire", "x": 3, "y": 2,
        "name": "Костёр", "glyph": "🔥",
    }]

    inventory.add("wheat", 2)
    inventory.add("wood", 1)
    assert craft_recipe(state, "bread") == "Приготовлено: Хлеб x1."
    assert inventory.count("bread") == 1


def test_station_placement_rejects_invalid_target_without_spending_materials():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 8)
    inventory.add("stone", 4)
    before = dict(inventory._items)

    assert place_station(state, "campfire", 0, 0) == (
        "Выбери одну из соседних клеток."
    )
    assert place_station(state, "campfire", True, 0) == (
        "Выбери одну из соседних клеток."
    )

    state["current"].grid[2][3] = 4  # WATER
    assert place_station(state, "campfire", 1, 0) == (
        "На этой поверхности станцию разместить нельзя."
    )
    assert inventory._items == before
    assert state["current"].structures == []


def test_station_placement_rejects_occupied_and_duplicate_cells():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 12)
    inventory.add("stone", 6)

    from types import SimpleNamespace
    state["current"].entities.append(
        SimpleNamespace(x=3, y=2, hp=5)
    )
    assert place_station(state, "campfire", 1, 0) == (
        "Клетка занята существом или сундуком."
    )
    state["current"].entities.clear()

    assert place_station(state, "campfire", 1, 0) == (
        "Установлена станция: Костёр."
    )
    before = dict(inventory._items)
    assert place_station(state, "workbench", 1, 0) == (
        "На этой клетке уже установлена станция."
    )
    assert inventory._items == before


def test_station_building_requires_materials_and_rejects_unknown_ids():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 3)
    inventory.add("stone", 2)
    before = dict(inventory._items)

    assert place_station(state, "campfire", 1, 0) == (
        "Не хватает материалов: Древесина."
    )
    assert place_station(state, "unknown", 1, 0) == "Неизвестная станция."
    assert inventory._items == before



def test_station_placement_rejects_crop_and_other_player_cells():
    state = make_state()
    inventory = state["player"].inventory
    inventory.add("wood", 8)
    inventory.add("stone", 4)
    before = dict(inventory._items)

    state["current"].crops[(3, 2)] = {"crop_id": "wheat", "growth": 0}
    assert place_station(state, "campfire", 1, 0) == (
        "Нельзя ставить станцию на грядку."
    )
    state["current"].crops.clear()

    assert place_station(
        state, "campfire", 1, 0, occupied={(3, 2)}
    ) == "Клетка занята другим игроком."
    assert inventory._items == before
    assert state["current"].structures == []


@pytest.mark.parametrize(
    ("recipe_id", "ingredients", "result_id"),
    [
        ("leather_armor", {"hide": 4, "wool": 2}, "leather_armor"),
        ("chainmail", {"iron_ore": 5, "wool": 2}, "chainmail"),
        ("crystal_plate", {"iron_ore": 7, "crystal": 2}, "crystal_plate"),
    ],
)
def test_forge_crafts_all_three_armor_tiers(recipe_id, ingredients, result_id):
    state = make_state()
    inventory = state["player"].inventory
    for item_id, amount in ingredients.items():
        inventory.add(item_id, amount)
    state["current"].structures.append({"type": "forge", "x": 3, "y": 2})

    assert craft_recipe(state, recipe_id).startswith("Создано:")
    assert inventory.count(result_id) == 1
    assert all(inventory.count(item_id) == 0 for item_id in ingredients)
