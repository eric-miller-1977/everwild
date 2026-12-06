"""Geometry and integration regression tests for Esterholm's city core."""
from pathlib import Path
import sys

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from config import GRASS, HOUSE, REGION_GATE, RNG, ROAD, WATER  # noqa: E402
from regions import REGIONS, generate_region  # noqa: E402
from capital_layout import (  # noqa: E402
    BUILDINGS, CORE_ROAD_CELLS, FOUNTAIN_BLOCKED_CELLS, FOUNTAIN_WATER_CELLS,
    MARKET_STALLS, PLAZA_REVEAL_ZONE, TOWN_HALL_BASE, build_capital_core,
    plaza_bypass_path_length, plaza_reveal_has_los, validate_capital_layout,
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


def test_plaza_bypass_is_connected_without_crossing_fountain():
    assert plaza_bypass_path_length() > 10


def test_reveal_zone_contains_15_cells_within_sight_and_clear_los():
    assert len(PLAZA_REVEAL_ZONE) == 15
    assert all(
        (c.x - TOWN_HALL_BASE.x) ** 2 + (c.y - TOWN_HALL_BASE.y) ** 2 <= 8 ** 2
        for c in PLAZA_REVEAL_ZONE
    )
    assert plaza_reveal_has_los()


def test_build_capital_core_paints_geometry_and_gate_approach():
    grid = [[GRASS for _ in range(240)] for _ in range(240)]
    build_capital_core(grid)
    assert grid[119][165] == ROAD
    assert grid[119][187] == HOUSE
    assert grid[118][188] == WATER
    assert grid[120][230] == ROAD
    assert grid[89][160] == GRASS


def test_generate_region_integrates_core_and_preserves_regional_exit():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261206)
        capital = generate_region("capital")
    finally:
        RNG.setstate(previous_rng_state)
    assert capital.grid[119][165] == ROAD
    assert capital.grid[119][187] == HOUSE
    assert capital.grid[118][188] == WATER
    assert capital.grid[120][230] == ROAD
    assert capital.grid[120][239] == REGION_GATE
    assert capital.player_start == REGIONS["capital"]["entry"]
    assert capital.exits == {
        REGIONS["capital"]["gate"]: (
            "heartlands", REGIONS["capital"]["home_entry"],
        ),
    }
