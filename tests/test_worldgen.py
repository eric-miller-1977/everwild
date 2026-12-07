"""Regression tests for procedural world generation."""
from pathlib import Path
import sys

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from config import (  # noqa: E402
    DIRT, DOOR, FLOOR, FURNITURE, GRASS, HOUSE, RNG, ROAD, REGION_GATE,
    SIGHT, TREE,
    WALKABLE, WORLD_W, WORLD_H, DUNGEON_W, DUNGEON_H, DUNGEON_DEPTH,
)
from dungeon import generate_dungeon  # noqa: E402
from mechanics import compute_visible, reachable_from  # noqa: E402
from worldgen import build_village, generate_world  # noqa: E402
from regions import REGIONS, generate_region  # noqa: E402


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
        "quarry": "g",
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

            if region_id == "quarry":
                guides = [
                    entity for entity in level.entities
                    if entity.profession == "quarry_guide"
                ]
                assert len(guides) == 1
                assert guides[0].name == "Бран, бывший каменотёс"
                assert {structure["type"] for structure in level.structures} == {
                    "campfire", "workbench",
                }
                assert {entity.tier for entity in level.entities
                        if entity.kind == "chest"} == {1, 2, 3}
    finally:
        RNG.setstate(previous_rng_state)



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
        (0, WORLD_H // 2),
        (WORLD_W - 1, WORLD_H // 2),
        (WORLD_W // 2, WORLD_H - 1),
    }
    assert set(world.exits) <= reachable
