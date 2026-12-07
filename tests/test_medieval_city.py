"""Regression tests for Esterholm's medieval character pass."""
from pathlib import Path
import sys

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from config import (  # noqa: E402
    CITY_TOWER, CITY_WALL, DIRT, DOOR, FARMLAND, FENCE, FENCE_GATE, GRASS,
    HOUSE, RNG, ROAD, REGION_GATE, WALKABLE, WATER, WORLD_H, WORLD_W,
)
from mechanics import reachable_from  # noqa: E402
from regions import REGIONS, generate_region  # noqa: E402


def _city(seed=20261227):
    previous = RNG.getstate()
    try:
        RNG.seed(seed)
        return generate_region("capital")
    finally:
        RNG.setstate(previous)


def test_wall_has_corner_and_intermediate_towers():
    grid = _city().grid
    for x0 in (0, WORLD_W - 3):
        for y0 in (0, WORLD_H - 3):
            footprint = [
                grid[y][x]
                for y in range(y0, y0 + 3)
                for x in range(x0, x0 + 3)
            ]
            assert all(tile in {CITY_WALL, CITY_TOWER} for tile in footprint)
            assert grid[y0 + 1][x0 + 1] == CITY_TOWER

    for centre in (58, 102, 146, 190):
        assert grid[1][centre] == CITY_TOWER
        assert grid[WORLD_H - 2][centre] == CITY_TOWER
        assert grid[centre][1] == CITY_TOWER
        assert grid[centre][WORLD_W - 2] == CITY_TOWER

    # Curtain-wall runs between towers use their own opaque tile, not house walls.
    assert grid[0][10] == CITY_WALL
    assert grid[WORLD_H - 1][10] == CITY_WALL
    assert grid[100][0] == CITY_WALL
    assert grid[100][WORLD_W - 1] == CITY_WALL


def test_gatehouse_flanks_an_open_five_wide_approach():
    city = _city()
    gate_x, gate_y = REGIONS["capital"]["gate"]
    assert city.grid[gate_y][gate_x] == REGION_GATE
    for y in range(gate_y - 2, gate_y + 3):
        assert all(
            city.grid[y][x] == ROAD for x in range(WORLD_W - 9, WORLD_W - 1)
        )
    for y in (*range(gate_y - 6, gate_y - 2), *range(gate_y + 3, gate_y + 7)):
        assert all(
            city.grid[y][x] in {CITY_WALL, CITY_TOWER}
            for x in range(gate_x - 2, gate_x + 1)
        )
    assert (gate_x - 1, gate_y) in reachable_from(city.grid, city.player_start)


def test_church_is_a_furnished_reachable_landmark():
    city = _city()
    churches = [
        b for b in city.city_buildings if b.get("object_id") == "church"
    ]
    assert len(churches) == 1
    church = churches[0]
    door_x, door_y = church["door"]
    assert city.grid[door_y][door_x] == DOOR
    assert (door_x, door_y + 1) in reachable_from(city.grid, city.player_start)
    furniture = [
        item for item in city.city_furniture
        if item["building_id"] == church["id"]
    ]
    assert sum(item["type"] == "bench" for item in furniture) >= 4
    assert church["door"] not in {(i["x"], i["y"]) for i in furniture}
    assert any(
        item["type"] == "well" and item.get("medieval")
        for item in city.city_furniture
    )


def test_kitchen_gardens_are_fenced_and_leave_paths_open():
    city = _city()
    grid = city.grid
    assert sum(t == FENCE_GATE for row in grid for t in row) >= 8
    assert sum(t == FARMLAND for row in grid for t in row) >= 40
    assert sum(t == FENCE for row in grid for t in row) >= 80
    for y in range(WORLD_H):
        for x in range(WORLD_W):
            if grid[y][x] != FENCE_GATE:
                continue
            neighbours = [
                grid[y + dy][x + dx]
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if 0 <= x + dx < WORLD_W and 0 <= y + dy < WORLD_H
            ]
            # Every gate is a working opening: soil on one side, open ground
            # (lane or yard) on the other.
            assert FARMLAND in neighbours
            assert any(
                tile not in (FENCE, FARMLAND) for tile in neighbours
            )
    for building in city.city_buildings:
        if building.get("block_id") is None:
            continue
        path = building.get("street_path", ())
        assert all(grid[y][x] in WALKABLE for x, y in path)
        assert grid[path[-1][1]][path[-1][0]] in (ROAD, DIRT)


def test_street_props_are_rule_based_and_never_block():
    city = _city()
    props = [i for i in city.city_furniture if i.get("medieval")]
    lamps = [i for i in props if i["type"] == "lamp_post"]
    assert len(lamps) >= 60
    assert all(not item["blocking"] for item in props)
    occupied = {(e.x, e.y) for e in city.entities if e.hp > 0}
    assert not any((i["x"], i["y"]) in occupied for i in props)
    assert len({(i["x"], i["y"]) for i in props}) == len(props)
    # Lamps stand on the dirt shoulder beside a road, not on the carriageway.
    assert all(
        city.grid[i["y"]][i["x"]] != ROAD
        for i in lamps if i["district"] == "street"
    )
    assert {i["type"] for i in props} >= {
        "lamp_post", "well", "barrel", "cart", "woodpile", "notice_board",
    }


def test_medieval_pass_is_deterministic():
    first, second = _city(20261230), _city(20261230)
    assert first.grid == second.grid
    assert [
        (i["type"], i["x"], i["y"])
        for i in first.city_furniture if i.get("medieval")
    ] == [
        (i["type"], i["x"], i["y"])
        for i in second.city_furniture if i.get("medieval")
    ]


def test_street_hierarchy_has_three_two_and_one_tile_routes():
    city = _city()
    grid = city.grid
    # Streets still fall into three classes: wide trunks, ordinary side
    # streets and single-tile service lanes. They are measured, because the
    # network is grown rather than painted on a fixed plan.
    widths = {}
    for y in range(WORLD_H):
        for x in range(WORLD_W):
            if grid[y][x] != ROAD:
                continue
            if y and grid[y - 1][x] == ROAD:
                continue
            run = 0
            while y + run < WORLD_H and grid[y + run][x] == ROAD:
                run += 1
            widths[run] = widths.get(run, 0) + 1
    assert widths.get(1, 0) >= 20
    assert widths.get(2, 0) >= 100
    assert sum(count for width, count in widths.items() if width >= 3) >= 40
    # One-cell service lanes are carved through the deep parts of the blocks.
    assert sum(tile == DIRT for row in grid for tile in row) >= 1500


def test_two_gate_guards_are_stationed_at_the_eastern_gate():
    city = _city()
    gate_x, gate_y = REGIONS["capital"]["gate"]
    guards = [
        entity for entity in city.entities
        if entity.hp > 0 and entity.profession == "city_gate_guard"
    ]
    assert len(guards) >= 2
    near_gate = [
        guard for guard in guards
        if abs(guard.x - gate_x) <= 8 and abs(guard.y - gate_y) <= 5
    ]
    assert len(near_gate) >= 2
    assert len({(guard.x, guard.y) for guard in near_gate}) == len(near_gate)


def test_city_has_landmarks_and_a_river_bridge():
    city = _city()
    props = [item for item in city.city_furniture if item.get("medieval")]
    prop_types = {item["type"] for item in props}
    assert {"market_cross", "pillory", "windmill", "bridge"} <= prop_types
    assert sum(tile == WATER for row in city.grid for tile in row) >= 17
    assert any(
        building.get("object_id") == "church"
        for building in city.city_buildings
    )
    assert {
        building.get("object_id") for building in city.city_buildings
    } >= {"guild_merchants", "guild_craftsmen", "guild_scribes"}



def test_medieval_anchors_remain_reachable_across_seeds():
    gate_x, gate_y = REGIONS["capital"]["gate"]
    for seed in (20261228, 20261230):
        city = _city(seed)
        churches = [
            building for building in city.city_buildings
            if building.get("object_id") == "church"
        ]
        assert len(churches) == 1
        door_x, door_y = churches[0]["door"]
        reachable = reachable_from(city.grid, city.player_start)
        assert (door_x, door_y + 1) in reachable
        assert city.grid[gate_y][gate_x] == REGION_GATE
        assert (gate_x - 1, gate_y) in reachable
        gate_guards = [
            entity for entity in city.entities
            if entity.hp > 0
            and entity.profession == "city_gate_guard"
            and abs(entity.x - gate_x) <= 8
            and abs(entity.y - gate_y) <= 5
        ]
        assert len(gate_guards) >= 2
        assert all(city.grid[entity.y][entity.x] == ROAD for entity in gate_guards)


def _block_records(city):
    blocks = {}
    for building in city.city_buildings:
        block_id = building.get("block_id")
        if block_id is not None:
            blocks.setdefault(block_id, []).append(building)
    return blocks


def test_neighbourhood_blocks_are_packed_with_burgage_houses():
    city = _city()
    grid = city.grid
    blocks = _block_records(city)
    assert len(blocks) >= 25
    assert len(city.city_buildings) >= 300
    density = []
    for records in blocks.values():
        x0, y0, x1, y1 = records[0]["block_bounds"]
        built = sum(record["width"] * record["height"] for record in records)
        open_ground = sum(
            1
            for y in range(y0, y1 + 1)
            for x in range(x0, x1 + 1)
            if grid[y][x] in (GRASS, DIRT)
        )
        density.append(built / max(1, built + open_ground))
    density.sort()
    # Half of every quarter is built up; the rest is lanes, yards and gardens.
    assert density[len(density) // 2] >= 0.30


def test_no_street_runs_straight_across_the_whole_city():
    grid = _city().grid
    height, width = len(grid), len(grid[0])

    def long_run_share(transpose):
        total = 0
        long = 0
        for outer in range(height):
            inner = 0
            while inner < width:
                cell = grid[inner][outer] if transpose else grid[outer][inner]
                if cell != ROAD:
                    inner += 1
                    continue
                end = inner
                while end < width and (
                    grid[end][outer] if transpose else grid[outer][end]
                ) == ROAD:
                    end += 1
                run = end - inner
                total += run
                if run >= 30:
                    long += run
                inner = end
        return total, long

    straight = 0
    roads = 0
    for transpose in (False, True):
        total, long = long_run_share(transpose)
        roads += total
        straight += long
    # The old plan painted five roads across the map in each direction, so
    # two in five carriageway tiles sat on a ruler-straight run.
    assert straight / roads <= 0.25


def test_blocks_are_not_outlined_with_their_own_paved_ring():
    grid = _city().grid
    ring_cells = 0
    paved = 0
    for block in _block_records(_city()).values():
        x0, y0, x1, y1 = block[0]["block_bounds"]
        ring = [
            *((x, y0) for x in range(x0, x1 + 1)),
            *((x, y1) for x in range(x0, x1 + 1)),
            *((x0, y) for y in range(y0 + 1, y1)),
            *((x1, y) for y in range(y0 + 1, y1)),
        ]
        for x, y in ring:
            ring_cells += 1
            paved += grid[y][x] == ROAD
    # Every block used to be traced with its own carriageway, which doubled
    # the street grid and made the town read as a chessboard.
    assert paved / ring_cells <= 0.10


def test_every_house_steps_onto_a_lane_that_reaches_a_street():
    grid = _city().grid
    records = [record for block in _block_records(_city()).values() for record in block]
    assert records
    for record in records:
        path = record["street_path"]
        assert len(path) >= 2
        assert grid[path[-1][1]][path[-1][0]] in (ROAD, DIRT)
        assert all(
            grid[y][x] in (DIRT, ROAD) for x, y in path
        )


def test_courtyards_get_a_lane_kitchen_gardens_and_back_houses():
    city = _city()
    grid = city.grid
    blocks = _block_records(city)
    lane_blocks = 0
    for records in blocks.values():
        x0, y0, x1, y1 = records[0]["block_bounds"]
        if any(
            grid[y][x] == DIRT
            for y in range(y0 + 1, y1)
            for x in range(x0 + 1, x1)
        ):
            lane_blocks += 1
    assert lane_blocks >= len(blocks) * 0.6
    # Kitchen plots sit in the yards behind the housing rows.
    assert sum(tile == FENCE_GATE for row in grid for tile in row) >= 20
    assert sum(tile == FARMLAND for row in grid for tile in row) >= 120


def test_crowded_blocks_keep_the_population_and_gate_clear():
    city = _city()
    gate_x, gate_y = REGIONS["capital"]["gate"]
    # The town is denser than the old lattice, so it houses more people.
    assert 500 <= len(city.entities) <= 820
    for y in range(gate_y - 2, gate_y + 3):
        for x in range(WORLD_W - 9, WORLD_W - 1):
            assert city.grid[y][x] != HOUSE


def test_streets_branch_into_a_connected_web():
    grid = _city().grid
    # A grown town is a web, not a set of parallel lines: many junctions,
    # many dead ends, and every road reaches every other road.
    road_cells = {
        (x, y)
        for y in range(WORLD_H)
        for x in range(WORLD_W)
        if grid[y][x] == ROAD
    }
    assert len(road_cells) >= 1500
    branching = 0
    for x, y in road_cells:
        neighbours = sum(
            (x + dx, y + dy) in road_cells
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        )
        if neighbours >= 3:
            branching += 1
    assert branching >= 150
    # One web covers the town; a handful of paved landings at the end of
    # earthen lanes can stay off it without splitting the network.
    largest = 0
    remaining = set(road_cells)
    while remaining:
        start = remaining.pop()
        seen = {start}
        stack = [start]
        while stack:
            x, y = stack.pop()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cell = (x + dx, y + dy)
                if cell in remaining:
                    remaining.discard(cell)
                    seen.add(cell)
                    stack.append(cell)
        largest = max(largest, len(seen))
    assert largest >= len(road_cells) * 0.95


def _road_surface_component(grid, start):
    """Return the ROAD/DIRT component reachable from a known connected street."""
    from collections import deque

    width, height = len(grid[0]), len(grid)
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            cell = (nx, ny)
            if (
                0 <= nx < width and 0 <= ny < height
                and cell not in seen and grid[ny][nx] in (ROAD, DIRT)
            ):
                seen.add(cell)
                queue.append(cell)
    return seen


def test_every_building_street_path_connects_to_the_main_road_network():
    for seed in (20261227, 20261228, 20261230):
        city = _city(seed)
        connected = _road_surface_component(city.grid, city.player_start)
        assert (WORLD_W - 2, WORLD_H // 2) in connected
        buildings = [
            building for building in city.city_buildings
            if building.get("street_path")
        ]
        assert len(buildings) >= 80
        for building in buildings:
            path = building["street_path"]
            assert all(
                city.grid[y][x] in (ROAD, DIRT) and (x, y) in connected
                for x, y in path
            ), f"disconnected street path for building {building['id']}"


def test_residential_frontages_have_irregular_depths_and_setbacks():
    city = _city()
    grouped = {}
    setback_values = set()
    for building in city.city_buildings:
        if building.get("block_id") is None:
            continue
        x0, y0, x1, y1 = building["block_bounds"]
        side = building["door_side"]
        if side in ("north", "south"):
            depth = building["height"]
        else:
            depth = building["width"]
        grouped.setdefault((building["block_id"], side), set()).add(depth)

        if side == "north":
            setback_values.add(building["y"] - (y0 + 2))
        elif side == "south":
            setback_values.add(y1 - (building["y"] + building["height"] - 1) - 2)
        elif side == "west":
            setback_values.add(building["x"] - (x0 + 2))
        else:
            setback_values.add(x1 - (building["x"] + building["width"] - 1) - 2)

    assert any(len(depths) > 1 for depths in grouped.values())
    assert 0 in setback_values
    assert 1 in setback_values

