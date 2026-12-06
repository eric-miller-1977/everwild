"""Geometry and integration regression tests for Esterholm's city core."""
from pathlib import Path
import sys

import pytest

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from config import (  # noqa: E402
    DOOR, FLOOR, GRASS, HOUSE, LOW_OBJECT, OPAQUE, REGION_GATE, RNG, ROAD, WATER, WALKABLE,
)
from regions import REGIONS, _make_city_terrain, generate_region  # noqa: E402
from capital_layout import (  # noqa: E402
    BUILDINGS, CORE_BUILDING_CLEARANCE, CORE_ORIGIN, CORE_ROAD_CELLS,
    CORE_SIZE, FOUNTAIN_BLOCKED_CELLS, FOUNTAIN_WATER_CELLS, MARKET_STALLS,
    PLAZA_REVEAL_ZONE, TOWN_HALL_BASE, build_capital_core,
    plaza_bypass_path_length, plaza_bypass_path_lengths,
    plaza_reveal_has_los, validate_capital_layout,
)


def test_static_capital_layout_is_valid():
    assert validate_capital_layout() == ()


def test_building_interiors_and_interaction_cells_are_valid():
    for building in BUILDINGS:
        assert len(building.walkable_cells) >= 4
        assert building.entrance_cell in building.walkable_cells
        if building.interact_npc_id:
            assert building.interact_npc_cell in building.walkable_cells
            assert building.interaction_access_cell in building.walkable_cells


def test_market_stalls_have_counter_vendor_and_adjacent_customer_access():
    assert len(MARKET_STALLS) == 6
    assert len({stall.category for stall in MARKET_STALLS}) == 6
    for stall in MARKET_STALLS:
        counter = next(iter(stall.blocked_cells))
        assert len(stall.blocked_cells) == 1
        assert stall.vendor_cell.y < counter.y
        assert stall.front_access_cell in CORE_ROAD_CELLS
        assert max(
            abs(stall.vendor_cell.x - stall.front_access_cell.x),
            abs(stall.vendor_cell.y - stall.front_access_cell.y),
        ) == 1


def test_fountain_blocks_all_25_cells_and_keeps_three_by_three_water():
    assert len(FOUNTAIN_BLOCKED_CELLS) == 25
    assert len(FOUNTAIN_WATER_CELLS) == 9
    assert FOUNTAIN_WATER_CELLS <= FOUNTAIN_BLOCKED_CELLS


def test_plaza_bypasses_are_symmetric_and_connected_without_crossing_fountain():
    assert plaza_bypass_path_lengths() == (16, 16)
    assert plaza_bypass_path_length() == 16


def test_reveal_zone_contains_15_cells_within_sight_and_clear_los():
    assert len(PLAZA_REVEAL_ZONE) == 15
    assert all(
        (c.x - TOWN_HALL_BASE.x) ** 2 + (c.y - TOWN_HALL_BASE.y) ** 2 <= 8 ** 2
        for c in PLAZA_REVEAL_ZONE
    )
    assert plaza_reveal_has_los()


def test_build_capital_core_paints_geometry_and_uses_nonopaque_low_objects():
    grid = [[GRASS for _ in range(240)] for _ in range(240)]
    build_capital_core(grid, gate=(239, 120))
    assert grid[119][165] == ROAD
    assert grid[118][188] == LOW_OBJECT
    assert grid[119][189] == WATER
    assert grid[120][230] == ROAD
    assert grid[89][160] == GRASS
    assert LOW_OBJECT not in WALKABLE
    assert LOW_OBJECT not in OPAQUE


def test_build_capital_core_rejects_grid_too_narrow_for_gate_approach():
    grid = [[GRASS for _ in range(220)] for _ in range(240)]
    with pytest.raises(ValueError, match="gate approach"):
        build_capital_core(grid, gate=(239, 120))


def test_generate_region_integrates_core_and_preserves_regional_exit():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261206)
        capital = generate_region("capital")
    finally:
        RNG.setstate(previous_rng_state)
    assert capital.grid[119][165] == ROAD
    assert capital.grid[118][188] == LOW_OBJECT
    assert capital.grid[119][189] == WATER
    assert capital.grid[120][230] == ROAD
    assert capital.grid[118][118] == ROAD
    assert capital.grid[120][239] == REGION_GATE
    assert capital.player_start == REGIONS["capital"]["entry"]
    assert capital.exits == {
        REGIONS["capital"]["gate"]: (
            "heartlands", REGIONS["capital"]["home_entry"],
        ),
    }

    merchants = {
        entity.shop_category: entity
        for entity in capital.entities
        if entity.shop_category is not None
    }
    assert set(merchants) == {
        "weapons", "armor", "food", "materials", "tools", "general",
    }
    for stall in MARKET_STALLS:
        merchant = merchants[stall.category]
        assert stall.vendor_profession == merchant.profession
        assert (merchant.x, merchant.y) == (
            CORE_ORIGIN.x + stall.vendor_cell.x,
            CORE_ORIGIN.y + stall.vendor_cell.y,
        )
        assert merchant.current_task == "торгует на рынке"
        assert merchant.schedule_target == (merchant.x, merchant.y)
        assert merchant.village == 2
        assert capital.grid[merchant.y][merchant.x] == ROAD


def test_procedural_buildings_respect_the_core_clearance_buffer():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261206)
        grid = _make_city_terrain()
    finally:
        RNG.setstate(previous_rng_state)

    left = CORE_ORIGIN.x - CORE_BUILDING_CLEARANCE
    top = CORE_ORIGIN.y - CORE_BUILDING_CLEARANCE
    right = CORE_ORIGIN.x + CORE_SIZE - 1 + CORE_BUILDING_CLEARANCE
    bottom = CORE_ORIGIN.y + CORE_SIZE - 1 + CORE_BUILDING_CLEARANCE
    for y in range(top, bottom + 1):
        for x in range(left, right + 1):
            inside_core = (
                CORE_ORIGIN.x <= x < CORE_ORIGIN.x + CORE_SIZE
                and CORE_ORIGIN.y <= y < CORE_ORIGIN.y + CORE_SIZE
            )
            if not inside_core:
                assert grid[y][x] not in {HOUSE, FLOOR, DOOR}, (x, y, grid[y][x])
