"""Geometry and integration regression tests for Esterholm's city core."""
from dataclasses import replace
from math import hypot
from pathlib import Path
import sys

import pytest

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from config import (  # noqa: E402
    DOOR, FENCE_GATE, FLOOR, GRASS, HOUSE, LOW_OBJECT, OPAQUE, REGION_GATE, RNG, ROAD, WATER, WALKABLE,
)
from regions import (  # noqa: E402
    CITY_CENTER, CITY_INNER_WALL_RADIUS, CITY_MIDDLE_WALL_RADIUS,
    REGIONS, _make_city_terrain, generate_region,
)
import capital_layout  # noqa: E402
from capital_layout import (  # noqa: E402
    CAPITAL_START, CORE_BUILDING_CLEARANCE, CORE_ORIGIN, CORE_SIZE,
    MARKET_STALLS, build_capital_core, validate_capital_layout,
)


def test_validator_rejects_overlapping_market_stalls(monkeypatch):
    first, second, *remaining = MARKET_STALLS
    overlapping = replace(second, bounds=first.bounds)
    monkeypatch.setattr(
        capital_layout, "MARKET_STALLS", (first, overlapping, *remaining),
    )

    errors = validate_capital_layout()

    assert any("overlaps" in error for error in errors)


def test_validator_rejects_building_entrance_outside_footprint(monkeypatch):
    first, *remaining = capital_layout.BUILDINGS
    invalid = replace(first, entrance_cell=capital_layout.Cell(-1, -1))
    monkeypatch.setattr(capital_layout, "BUILDINGS", (invalid, *remaining))

    errors = validate_capital_layout()

    assert any("town_hall: entrance is blocked" in error for error in errors)


def test_validator_reports_empty_stall_counter_without_crashing(monkeypatch):
    monkeypatch.setattr(
        capital_layout.MarketStallSpec,
        "blocked_cells",
        property(lambda _stall: frozenset()),
    )

    errors = validate_capital_layout()

    assert any("invalid counter footprint" in error for error in errors)


def test_validator_detects_disconnected_stall_access(monkeypatch):
    northern_stall = next(
        stall for stall in MARKET_STALLS if stall.category == "weapons"
    )
    isolated_connector = capital_layout.Cell(
        northern_stall.front_access_cell.x,
        northern_stall.front_access_cell.y + 1,
    )
    broken_roads = capital_layout.CORE_ROAD_CELLS - {isolated_connector}
    monkeypatch.setattr(capital_layout, "CORE_ROAD_CELLS", broken_roads)

    errors = validate_capital_layout()

    assert any(
        f"{northern_stall.object_id}: customer access is disconnected" in error
        for error in errors
    )


def test_validator_detects_incomplete_fountain_footprint(monkeypatch):
    broken_fountain = capital_layout.FOUNTAIN_BLOCKED_CELLS - {
        capital_layout.Cell(
            capital_layout.FOUNTAIN_BOUNDS.left,
            capital_layout.FOUNTAIN_BOUNDS.top,
        ),
    }
    monkeypatch.setattr(
        capital_layout, "FOUNTAIN_BLOCKED_CELLS", broken_fountain,
    )

    errors = validate_capital_layout()

    assert any("fountain blocked footprint differs" in error for error in errors)


def test_static_capital_layout_is_valid():
    assert validate_capital_layout() == ()


def test_market_stalls_have_six_unique_categories():
    assert len(MARKET_STALLS) == 6
    assert len({stall.category for stall in MARKET_STALLS}) == 6


def test_build_capital_core_paints_geometry_and_uses_nonopaque_low_objects():
    grid = [[GRASS for _ in range(240)] for _ in range(240)]
    build_capital_core(grid, gate=(239, 120))
    ox, oy = CORE_ORIGIN.x, CORE_ORIGIN.y
    gate_x, gate_y = REGIONS["capital"]["gate"]
    assert grid[oy + 29][ox + 5] == ROAD
    assert grid[oy + 28][ox + 28] == LOW_OBJECT
    assert grid[oy + 29][ox + 29] == WATER
    assert grid[gate_y][gate_x - 9] == ROAD
    assert grid[oy - 1][ox] == GRASS
    assert LOW_OBJECT not in WALKABLE
    assert LOW_OBJECT not in OPAQUE


def test_build_capital_core_rejects_grid_too_narrow_for_gate_approach():
    grid = [[GRASS for _ in range(220)] for _ in range(240)]
    with pytest.raises(ValueError, match="gate approach"):
        build_capital_core(grid, gate=(239, 120))


def test_build_capital_core_rejects_gate_off_the_central_avenue():
    grid = [[GRASS for _ in range(240)] for _ in range(240)]
    with pytest.raises(ValueError, match="gate must align"):
        build_capital_core(grid, gate=(239, 119))


def test_generate_region_integrates_core_and_preserves_regional_exit():
    previous_rng_state = RNG.getstate()
    try:
        RNG.seed(20261206)
        capital = generate_region("capital")
    finally:
        RNG.setstate(previous_rng_state)
    ox, oy = CORE_ORIGIN.x, CORE_ORIGIN.y
    gate_x, gate_y = REGIONS["capital"]["gate"]
    assert capital.grid[oy + 29][ox + 5] == ROAD
    assert capital.grid[oy + 28][ox + 28] == LOW_OBJECT
    assert capital.grid[oy + 29][ox + 29] == WATER
    assert capital.grid[gate_y][gate_x - 9] == ROAD
    assert capital.grid[120][144] == FENCE_GATE
    assert capital.grid[120][212] == FENCE_GATE
    assert capital.grid[gate_y][gate_x] == REGION_GATE
    assert capital.player_start == (
        CORE_ORIGIN.x + CAPITAL_START.x,
        CORE_ORIGIN.y + CAPITAL_START.y,
    )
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

    helpers = [
        entity for entity in capital.entities
        if entity.profession_name == "Помощник торговца"
    ]
    assert len(helpers) == 11
    assert all(
        helper.profession == "resident" and helper.shop_category is None
        for helper in helpers
    )
    assert all(
        not (ox <= helper.x < ox + CORE_SIZE and oy <= helper.y < oy + CORE_SIZE)
        for helper in helpers
    )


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
            distance = hypot(x - CITY_CENTER[0], y - CITY_CENTER[1])
            defensive_wall = (
                abs(distance - CITY_INNER_WALL_RADIUS) <= 4
                or abs(distance - CITY_MIDDLE_WALL_RADIUS) <= 4
            )
            if not inside_core and not defensive_wall:
                assert grid[y][x] not in {HOUSE, FLOOR, DOOR}, (
                    x, y, grid[y][x],
                )
