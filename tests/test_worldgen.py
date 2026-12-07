"""Regression tests for procedural world generation."""
from math import hypot
from pathlib import Path
import sys

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from config import (  # noqa: E402
    DIRT, DOOR, FENCE_GATE, FLOOR, FURNITURE, GRASS, HOUSE, RNG, ROAD, REGION_GATE,
    SIGHT, TREE,
    WALKABLE, WORLD_W, WORLD_H, DUNGEON_W, DUNGEON_H, DUNGEON_DEPTH,
)
from dungeon import generate_dungeon  # noqa: E402
from mechanics import compute_visible, reachable_from  # noqa: E402
from worldgen import build_village, generate_world  # noqa: E402
from regions import REGIONS, generate_region  # noqa: E402
from village_constants import CITY_GUARD_PROFESSIONS  # noqa: E402
from capital_layout import CAPITAL_START, CORE_ORIGIN  # noqa: E402


def test_village_houses_never_overwrite_existing_roads():
    grid = [[GRASS] * 34 for _ in range(26)]
    village = (16, 12, 5, 4, 27, 20)

    # Two roads cross the settlement; building placement must route around them.
    road_cells = {
        *((x, 12) for x in range(5, 28)),
        *((16, y) for y in range(4, 21)),
    }
    for x, y in road_cells:
        grid[y][x] = ROAD

    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(17)
        build_village(grid, village)
    finally:
        RNG.setstate(previous_rng_state)

    assert all(grid[y][x] == ROAD for x, y in road_cells)
    assert any(
        tile in (HOUSE, FLOOR, DOOR)
        for row in grid
        for tile in row
    )



def test_generated_surface_is_square_and_uses_expanded_dimensions():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261206)
        world = generate_world()
    finally:
        RNG.setstate(previous_rng_state)

    assert WORLD_W == WORLD_H == 240
    assert (world.w, world.h) == (WORLD_W, WORLD_H)


def test_generated_dungeon_floors_are_square_and_use_expanded_dimensions():
    previous_rng_state = RNG.getstate()
    try:
        for depth in range(1, DUNGEON_DEPTH + 1):
            RNG.seed(20261206 + depth)
            dungeon = generate_dungeon(depth)
            assert DUNGEON_W == DUNGEON_H == 75
            assert (dungeon.w, dungeon.h) == (DUNGEON_W, DUNGEON_H)
    finally:
        RNG.setstate(previous_rng_state)



def test_new_regions_are_square_have_unique_exits_and_regional_creatures():
    expected_creatures = {
        "frostlands": "B",
        "desert": "Q",
        "swamp": "K",
    }
    previous_rng_state = RNG.getstate()
    try:
        for index, (region_id, creature) in enumerate(expected_creatures.items()):
            RNG.seed(20261220 + index)
            level = generate_region(region_id)

            assert (level.w, level.h) == (WORLD_W, WORLD_H)
            assert level.region_id == region_id
            assert len(level.exits) == 1
            (gate_x, gate_y), (target_region, target_entry) = next(
                iter(level.exits.items())
            )
            assert level.grid[gate_y][gate_x] == REGION_GATE
            assert target_region == "heartlands"
            assert level.grid[target_entry[1]][target_entry[0]] in WALKABLE
            assert level.grid[REGIONS[region_id]["entry"][1]][
                REGIONS[region_id]["entry"][0]
            ] in WALKABLE
            assert any(entity.char == creature for entity in level.entities)
            assert any(entity.kind == "peaceful" for entity in level.entities)

            if region_id == "desert":
                desert_raiders = {entity.char for entity in level.entities}
                assert {"A", "I", "U", "H"} <= desert_raiders
                archer = next(entity for entity in level.entities if entity.char == "I")
                assert archer.reach == 4

            if region_id == "swamp":
                hidden = [
                    entity for entity in level.entities
                    if entity.char in {"K", "T", "V", "X"} and entity.concealed
                ]
                assert hidden
    finally:
        RNG.setstate(previous_rng_state)



def test_capital_is_a_dense_city_with_specialist_npcs():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261227)
        city = generate_region("capital")
    finally:
        RNG.setstate(previous_rng_state)

    assert (city.w, city.h) == (WORLD_W, WORLD_H)
    assert city.region_id == "capital"
    assert city.region_name == "Эстерхольм"
    assert len(city.exits) == 1
    (gate_x, gate_y), (target_region, target_entry) = next(
        iter(city.exits.items())
    )
    assert (gate_x, gate_y) == (WORLD_W - 1, WORLD_H // 2)
    assert city.grid[gate_y][gate_x] == REGION_GATE
    assert target_region == "heartlands"
    assert city.grid[target_entry[1]][target_entry[0]] in WALKABLE
    expected_city_start = (
        CORE_ORIGIN.x + CAPITAL_START.x,
        CORE_ORIGIN.y + CAPITAL_START.y,
    )
    assert city.player_start == expected_city_start
    assert city.grid[city.player_start[1]][city.player_start[0]] == ROAD

    castle = next(
        building for building in city.city_buildings
        if building.get("object_id") == "castle_keep"
    )
    assert (castle["x"], castle["y"], castle["width"], castle["height"]) == (
        108, 108, 24, 24,
    )
    landmarks = {
        building.get("object_id") for building in city.city_buildings
    }
    assert {"city_library", "city_museum", "city_guildhall"} <= landmarks
    assert city.grid[120][144] == FENCE_GATE
    assert city.grid[120][212] == FENCE_GATE

    outlaws = [
        entity for entity in city.entities
        if entity.profession == "city_bandit"
    ]
    assert len(outlaws) >= 6
    assert all(
        entity.kind == "enemy"
        and entity.city_district == "slums"
        and 98 <= hypot(entity.x - 120, entity.y - 120) <= 116
        for entity in outlaws
    )

    plaza_npcs = [
        entity for entity in city.entities
        if getattr(entity, "city_district", None) == "plaza"
    ]
    assert len(plaza_npcs) == 12
    assert all(city.grid[entity.y][entity.x] == ROAD for entity in plaza_npcs)
    visible_cells = compute_visible(city.grid, *city.player_start, SIGHT)
    visible_npcs = [
        entity for entity in city.entities
        if (entity.x, entity.y) in visible_cells
    ]
    assert len(visible_npcs) >= 8

    # Streets stay continuous, but most block interiors are now courtyards,
    # paths and gardens instead of another sheet of paved road.
    house_cells = sum(tile == HOUSE for row in city.grid for tile in row)
    grass_cells = sum(tile == GRASS for row in city.grid for tile in row)

    # The castle ward and prosperous town are separated by walkable gates.
    assert city.grid[120][144] == FENCE_GATE
    assert city.grid[120][212] == FENCE_GATE
    assert city.grid[120][28] == FENCE_GATE
    reachable = reachable_from(city.grid, city.player_start)
    assert (144, 120) in reachable
    assert (212, 120) in reachable
    tree_cells = sum(tile == TREE for row in city.grid for tile in row)
    assert house_cells > 1000
    assert grass_cells > 5000
    assert tree_cells > 40

    block_buildings = [
        building for building in city.city_buildings
        if building.get("block_id") is not None
    ]
    assert len(block_buildings) >= 100
    assert {
        building["district"] for building in block_buildings
    } >= {"poor", "artisan", "wealthy", "residential", "mixed", "civic"}
    for building in block_buildings:
        path = building.get("street_path", ())
        assert len(path) >= 2
        assert all(city.grid[y][x] in WALKABLE for x, y in path)
        assert city.grid[path[-1][1]][path[-1][0]] == ROAD

    outdoor_props = [
        item for item in city.city_furniture if item.get("outdoor")
    ]
    assert len(outdoor_props) >= 90
    assert {item["district"] for item in outdoor_props} >= {
        "poor", "artisan", "wealthy", "residential", "mixed", "civic",
    }
    assert all(not item.get("blocking", True) for item in outdoor_props)

    jobs = {entity.profession for entity in city.entities}
    shop_categories = {
        entity.shop_category for entity in city.entities
        if entity.shop_category is not None
    }
    assert {
        "city_weapon_merchant", "city_armor_merchant",
        "city_food_merchant", "city_material_merchant",
        "city_tool_merchant", "city_general_merchant",
        "city_guard", "city_captain", "city_gate_guard",
        "city_clerk", "city_magistrate", "city_scribe",
        "city_blacksmith", "city_carpenter",
        "city_leatherworker", "city_alchemist",
        "resident", "crop_farmer", "herder", "elder",
    } <= jobs
    assert shop_categories == {
        "weapons", "armor", "food", "materials", "tools", "general",
    }
    assert len(city.entities) >= 160
    assert len(city.city_buildings) >= 90
    assert len(city.city_furniture) >= 450
    assert sum(tile == FURNITURE for row in city.grid for tile in row) == sum(
        1 for item in city.city_furniture if item.get("blocking", True)
    )
    assert all(city.grid[entity.y][entity.x] in WALKABLE for entity in city.entities)
    household_members = [
        entity for entity in city.entities
        if getattr(entity, "home_building_id", None) is not None
    ]
    assert len(household_members) >= 110
    assert all(
        city.grid[entity.home_pos[1]][entity.home_pos[0]] == FLOOR
        for entity in household_members
    )

    homes = [
        building for building in city.city_buildings
        if building["kind"] == "residential"
    ]
    assert homes
    # A player should never walk through a straight chain of door tiles.
    for building in city.city_buildings:
        doorways = [building["door"], *building.get("internal_doors", ())]
        for index, first in enumerate(doorways):
            for second in doorways[index + 1:]:
                assert abs(first[0] - second[0]) + abs(first[1] - second[1]) >= 3
    assert all(building["room_count"] == 3 for building in homes)
    assert all(
        len(building["internal_doors"]) == 2
        and all(
            city.grid[y][x] == DOOR
            for x, y in building["internal_doors"]
        )
        and all(
            access in building["home_cells"]
            for access in building["walkable_room_access"]
        )
        for building in homes
    )
    for building in homes:
        room_items = [
            item for item in city.city_furniture
            if item["building_id"] == building["id"]
        ]
        assert {0, 1, 2} <= {item["room_id"] for item in room_items}
        assert any(item["type"] == "bed" and item["room_id"] == 0
                   for item in room_items)
        assert any(item["type"] == "hearth" and item["room_id"] == 1
                   for item in room_items)
        assert any(item["type"] == "table" and item["room_id"] == 2
                   for item in room_items)
    core_buildings = {
        building.get("object_id"): building for building in city.city_buildings
        if building.get("object_id")
    }
    assert {"town_hall", "barracks", "tavern", "forge"} <= set(core_buildings)
    assert all(core_buildings[name]["room_count"] == 3 for name in (
        "town_hall", "barracks", "tavern", "forge",
    ))
    assert all(
        city.grid[y][x] == FLOOR
        for building in core_buildings.values()
        for x, y in building.get("protected_cells", ())
    )
    for building in core_buildings.values():
        assert {0, 1, 2} <= {
            item["room_id"] for item in city.city_furniture
            if item["building_id"] == building["id"]
        }
    assert all(
        building["room_count"] == 3
        for building in city.city_buildings
        if building["kind"] == "civic"
        and building["width"] >= 14 and building["height"] >= 14
    )

    pets = [entity for entity in city.entities if entity.profession == "city_pet"]
    plaza_pets = [
        pet for pet in pets if getattr(pet, "city_district", None) == "plaza_pet"
    ]
    household_pets = [
        pet for pet in pets if getattr(pet, "city_district", None) == "residential"
    ]
    assert {pet.char for pet in pets} >= {"m", "j"}
    cats = [pet for pet in pets if pet.char == "m"]
    assert cats
    assert all(0 <= pet.coat_variant < 8 for pet in cats)
    assert len({pet.coat_variant for pet in cats}) > 1
    assert len(plaza_pets) == 4
    visible_cells = compute_visible(city.grid, *city.player_start, SIGHT)
    assert all((pet.x, pet.y) in visible_cells for pet in plaza_pets)
    assert {pet.char for pet in plaza_pets} == {"m", "j"}
    assert all(
        pet.kind == "animal" and not pet.angry
        and pet.home_pos != pet.work_pos
        and city.grid[pet.home_pos[1]][pet.home_pos[0]] == ROAD
        and city.grid[pet.work_pos[1]][pet.work_pos[0]] == ROAD
        and len(pet.patrol_route) >= 2
        and all(city.grid[y][x] == ROAD for x, y in pet.patrol_route)
        for pet in plaza_pets
    )
    assert household_pets
    assert all(
        pet.kind == "animal" and not pet.angry
        and pet.home_building_id is not None
        and city.grid[pet.home_pos[1]][pet.home_pos[0]] == FLOOR
        and city.grid[pet.work_pos[1]][pet.work_pos[0]] == ROAD
        and len(pet.patrol_route) >= 2
        and all(city.grid[y][x] == ROAD for x, y in pet.patrol_route)
        for pet in household_pets
    )



def test_capital_population_assigns_daily_destinations_and_guard_routes():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261229)
        city = generate_region("capital")
    finally:
        RNG.setstate(previous_rng_state)

    guards = [
        entity for entity in city.entities
        if entity.profession in CITY_GUARD_PROFESSIONS
    ]
    merchants = [
        entity for entity in city.entities
        if entity.shop_category is not None
    ]
    residents_and_workers = [
        entity for entity in city.entities
        if entity.profession not in CITY_GUARD_PROFESSIONS
    ]

    assert guards
    assert merchants
    assert all(len(entity.patrol_route) >= 2 for entity in guards)
    assert all(
        entity.home_pos != entity.work_pos
        for entity in merchants + residents_and_workers
    )
    assert all(
        city.grid[y][x] in (FLOOR, ROAD)
        for entity in merchants + residents_and_workers
        for x, y in (entity.home_pos,)
    )
    assert all(
        city.grid[y][x] == ROAD
        for entity in merchants + residents_and_workers
        for x, y in (entity.work_pos,)
    )
    assert all(
        city.grid[y][x] == ROAD
        for entity in guards
        for x, y in entity.patrol_route
    )


def test_all_four_border_passages_are_reachable_from_the_starting_village():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261228)
        world = generate_world()
    finally:
        RNG.setstate(previous_rng_state)

    reachable = reachable_from(world.grid, world.player_start)
    assert set(world.exits) == {
        (WORLD_W // 2, 0),
        (WORLD_W - 1, WORLD_H // 2),
        (WORLD_W // 2, WORLD_H - 1),
        (0, WORLD_H // 2),
    }
    assert set(world.exits) <= reachable
