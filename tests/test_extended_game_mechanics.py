"""Extended regression coverage for reusable world and combat mechanics."""
from pathlib import Path
import sys
from types import SimpleNamespace

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

from config import FARMLAND, GRASS, OPAQUE  # noqa: E402
from data import CROPS, FERTILIZER_YIELD_BONUS  # noqa: E402
from entities import Level, Player  # noqa: E402
from economy import VillageEconomy  # noqa: E402
from inventory import Inventory  # noqa: E402
import logic as game_logic  # noqa: E402
from logic import (  # noqa: E402
    MODE_COMBAT, MODE_EXPLORE, _advance_crops, farm_plot, fertilize_plot,
    leave_combat, start_combat, use_item,
)
from mechanics import (  # noqa: E402
    angle_diff,
    angle_of,
    bfs_path,
    bfs_step,
    cell_dist,
    compute_visible,
    entity_at,
    has_los,
    in_reach,
    melee_cells,
    melee_target,
    provoke,
    ray_path,
    reachable_from,
    walkable,
)


def open_grid(width=9, height=7):
    return [[GRASS for _ in range(width)] for _ in range(height)]


def actor(x, y, *, kind="enemy", hp=5):
    return SimpleNamespace(x=x, y=y, kind=kind, hp=hp, angry=False)


def test_walkable_checks_map_edges_and_tile_type():
    grid = open_grid(3, 3)
    grid[1][1] = next(iter(OPAQUE))

    assert walkable(grid, 0, 0)
    assert not walkable(grid, 1, 1)
    assert not walkable(grid, -1, 0)
    assert not walkable(grid, 3, 0)
    assert not walkable(grid, 0, 3)


def test_entity_at_returns_only_living_entity_on_exact_cell():
    living = actor(2, 3)
    dead = actor(2, 3, hp=0)
    elsewhere = actor(3, 2)

    assert entity_at([dead, elsewhere, living], 2, 3) is living
    assert entity_at([dead, elsewhere], 2, 3) is None


def test_line_of_sight_is_symmetric_on_open_map():
    grid = open_grid()

    assert has_los(grid, 1, 1, 7, 5)
    assert has_los(grid, 7, 5, 1, 1)


def test_line_of_sight_is_blocked_by_opaque_tile_between_points():
    grid = open_grid()
    grid[2][3] = next(iter(OPAQUE))

    assert not has_los(grid, 1, 2, 5, 2)
    assert not has_los(grid, 5, 2, 1, 2)


def test_line_of_sight_allows_target_cell_itself_to_be_opaque():
    grid = open_grid()
    grid[2][4] = next(iter(OPAQUE))

    assert has_los(grid, 1, 2, 4, 2)


def test_visible_cells_respect_radius_and_map_bounds():
    visible = compute_visible(open_grid(5, 5), 0, 0, 2)

    assert (0, 0) in visible
    assert (2, 0) in visible
    assert (0, 2) in visible
    assert (2, 2) not in visible
    assert all(0 <= x < 5 and 0 <= y < 5 for x, y in visible)


def test_visible_cells_do_not_include_tiles_behind_wall():
    grid = open_grid(7, 5)
    wall = next(iter(OPAQUE))
    for y in range(5):
        grid[y][3] = wall

    visible = compute_visible(grid, 1, 2, 6)

    assert (2, 2) in visible
    assert (4, 2) not in visible


def test_bfs_path_returns_shortest_cardinal_route():
    path = bfs_path(open_grid(), (1, 1), (4, 3), set())

    assert len(path) == 5
    assert path[-1] == (4, 3)
    assert all(
        abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1
        for a, b in zip([(1, 1)] + path[:-1], path)
    )


def test_bfs_path_routes_around_blocked_cells():
    blocked = {(2, 1), (2, 2), (2, 3)}
    path = bfs_path(open_grid(), (1, 2), (3, 2), blocked)

    assert path
    assert path[-1] == (3, 2)
    assert not (set(path) & blocked)


def test_bfs_path_returns_empty_when_goal_is_unreachable():
    grid = open_grid(5, 5)
    wall = next(iter(OPAQUE))
    for y in range(5):
        grid[y][2] = wall

    assert bfs_path(grid, (1, 2), (3, 2), set()) == []


def test_bfs_path_respects_max_distance():
    assert bfs_path(open_grid(), (1, 1), (6, 1), set(), max_dist=3) == []


def test_bfs_step_returns_first_cardinal_step():
    step = bfs_step(open_grid(), (1, 1), (3, 2), set())

    assert step in {(1, 0), (0, 1)}


def test_bfs_step_returns_none_when_no_path_exists():
    grid = open_grid(5, 5)
    wall = next(iter(OPAQUE))
    for y in range(5):
        grid[y][2] = wall

    assert bfs_step(grid, (1, 2), (3, 2), set()) is None


def test_reachable_from_excludes_disconnected_region():
    grid = open_grid(7, 5)
    wall = next(iter(OPAQUE))
    for y in range(5):
        grid[y][3] = wall

    reachable = reachable_from(grid, (1, 2))

    assert (2, 2) in reachable
    assert (4, 2) not in reachable


def test_provoke_only_angries_nearby_peaceful_entities():
    victim = actor(5, 5, kind="player")
    nearby = actor(8, 5, kind="peaceful")
    already_angry = actor(5, 8, kind="peaceful")
    already_angry.angry = True
    distant = actor(20, 20, kind="peaceful")
    animal = actor(5, 6, kind="animal")

    changed = provoke([nearby, already_angry, distant, animal], victim)

    assert changed is True
    assert nearby.angry is True
    assert already_angry.angry is True
    assert not getattr(distant, "angry", False)
    assert not getattr(animal, "angry", False)


def test_provoke_reports_false_when_no_new_peaceful_entity_is_alarmed():
    victim = actor(5, 5, kind="player")
    peaceful = actor(6, 5, kind="peaceful")
    peaceful.angry = True

    assert provoke([peaceful], victim) is False


def test_angle_of_uses_screen_coordinates_and_wraps_to_full_circle():
    assert angle_of(1, 0) == 0
    assert angle_of(0, 1) == 90
    assert angle_of(-1, 0) == 180
    assert angle_of(0, -1) == 270


def test_angle_diff_uses_shortest_distance_across_zero_degrees():
    assert angle_diff(350, 10) == 20
    assert angle_diff(10, 350) == 20
    assert angle_diff(90, 270) == 180


def test_cell_distance_and_reach_include_diagonals_within_radius():
    assert cell_dist(1, 1) > 1
    assert in_reach(1, 1, reach=1)
    assert not in_reach(2, 2, reach=1)
    assert not in_reach(0, 0, reach=1)


def test_melee_cells_respect_direction_and_reach():
    cells = melee_cells(open_grid(), 3, 3, angle=0, reach=2, spread=45)

    assert (4, 3) in cells
    assert (5, 3) in cells
    assert (2, 3) not in cells
    assert (3, 1) not in cells


def test_melee_cells_stop_at_opaque_tiles():
    grid = open_grid()
    grid[3][4] = next(iter(OPAQUE))

    cells = melee_cells(grid, 3, 3, angle=0, reach=3, spread=30)

    assert (4, 3) not in cells
    assert (5, 3) not in cells


def test_melee_target_selects_nearest_valid_target_in_attack_sector():
    near = actor(4, 3)
    far = actor(5, 3)

    target = melee_target(
        open_grid(), [far, near], 3, 3, angle=0, reach=3, spread=30
    )

    assert target is near


def test_melee_target_ignores_targets_outside_attack_sector():
    behind = actor(2, 3)

    target = melee_target(
        open_grid(), [behind], 3, 3, angle=0, reach=3, spread=30
    )

    assert target is None


def test_melee_target_does_not_select_target_hidden_behind_wall():
    grid = open_grid()
    grid[3][4] = next(iter(OPAQUE))
    hidden = actor(5, 3)

    target = melee_target(grid, [hidden], 3, 3, angle=0, reach=3, spread=30)

    assert target is None


def test_ray_path_hits_first_living_entity_on_its_line():
    first = actor(4, 3)
    second = actor(6, 3)

    cells, target = ray_path(open_grid(), [second, first], 3, 3, 0, 4)

    assert target is first
    assert cells[-1] == (4, 3)


def test_ray_path_stops_before_opaque_tile():
    grid = open_grid()
    grid[3][5] = next(iter(OPAQUE))

    cells, target = ray_path(grid, [], 3, 3, 0, 4)

    assert target is None
    assert (4, 3) in cells
    assert (5, 3) not in cells


def test_ray_path_does_not_hit_dead_entities():
    dead = actor(4, 3, hp=0)

    cells, target = ray_path(open_grid(), [dead], 3, 3, 0, 3)

    assert target is None
    assert (4, 3) in cells


def farming_state():
    player = Player(2, 2)
    player.inventory = Inventory()
    grid = open_grid(7, 7)
    grid[2][3] = FARMLAND
    world = Level("Farm test", grid)
    return {
        "player": player,
        "world": world,
        "current": world,
        "dungeons": {},
        "log": [],
    }


def test_use_item_heals_without_exceeding_max_hp():
    state = farming_state()
    player = state["player"]
    player.hp = 15
    player.inventory.add("potion", 2)

    assert use_item(state, "potion") is True
    assert player.hp == player.maxhp
    assert player.inventory.count("potion") == 1


def test_use_item_at_full_health_preserves_consumable():
    state = farming_state()
    player = state["player"]
    player.hp = player.maxhp
    player.inventory.add("potion", 1)

    assert use_item(state, "potion") is False
    assert player.inventory.count("potion") == 1


def test_use_item_without_required_item_does_not_consume_turn():
    state = farming_state()

    assert use_item(state, "potion") is False
    assert state["player"].hp == state["player"].maxhp
    assert state["log"]


def test_farm_plot_planting_consumes_one_selected_seed():
    state = farming_state()
    player = state["player"]
    player.selected_crop = "wheat"
    player.inventory.add("wheat_seed", 2)

    assert farm_plot(state, 1, 0) is True
    assert player.inventory.count("wheat_seed") == 1
    assert state["current"].crops[(3, 2)] == {
        "crop_id": "wheat", "growth": 0, "moisture": 0, "fertilized": False
    }


def test_farm_plot_without_seeds_leaves_plot_empty():
    state = farming_state()

    assert farm_plot(state, 1, 0) is False
    assert (3, 2) not in state["current"].crops


def test_fertilize_plot_consumes_fertilizer_once():
    state = farming_state()
    player = state["player"]
    player.inventory.add("fertilizer", 1)
    state["current"].crops[(3, 2)] = {
        "crop_id": "wheat", "growth": 2, "moisture": 0, "fertilized": False
    }

    assert fertilize_plot(state, 1, 0) is True
    assert player.inventory.count("fertilizer") == 0
    assert state["current"].crops[(3, 2)]["fertilized"] is True
    assert fertilize_plot(state, 1, 0) is False


def test_fertilize_plot_without_fertilizer_preserves_crop_state():
    state = farming_state()
    crop = {
        "crop_id": "wheat", "growth": 2, "moisture": 1, "fertilized": False
    }
    state["current"].crops[(3, 2)] = dict(crop)

    assert fertilize_plot(state, 1, 0) is False
    assert state["current"].crops[(3, 2)] == crop


def test_wet_crops_grow_twice_as_fast_and_lose_one_moisture_tick():
    state = farming_state()
    state["current"].crops[(3, 2)] = {
        "crop_id": "wheat", "growth": 4, "moisture": 1, "fertilized": False
    }

    _advance_crops(state)

    crop = state["current"].crops[(3, 2)]
    assert crop["growth"] == 6
    assert crop["moisture"] == 0


def test_harvesting_mature_fertilized_crop_grants_bonus_and_seeds(monkeypatch):
    state = farming_state()
    player = state["player"]
    crop_config = CROPS["wheat"]
    state["current"].crops[(3, 2)] = {
        "crop_id": "wheat",
        "growth": crop_config["grow_ticks"],
        "moisture": 0,
        "fertilized": True,
    }
    monkeypatch.setattr(game_logic.RNG, "randint", lambda low, _high: low)

    assert farm_plot(state, 1, 0) is True
    assert player.inventory.count("wheat") == (
        crop_config["yield_range"][0] + FERTILIZER_YIELD_BONUS
    )
    assert player.inventory.count("wheat_seed") == 2
    assert (3, 2) not in state["current"].crops


def test_combat_mode_transitions_are_idempotent():
    state = farming_state()

    assert start_combat(state, "test threat") is True
    assert state["mode"] == MODE_COMBAT
    assert state["combat_turn"] == 0
    assert start_combat(state) is False
    assert leave_combat(state) is True
    assert state["mode"] == MODE_EXPLORE
    assert leave_combat(state) is False


def test_dead_player_cannot_start_combat():
    state = farming_state()
    state["player"].hp = 0

    assert start_combat(state) is False
    assert state.get("mode") != MODE_COMBAT



def test_village_ledger_retains_last_500_entries():
    village = VillageEconomy(0, center=(4, 4), bounds=(0, 0, 8, 8))

    for sequence in range(501):
        village.ledger.append({"sequence": sequence})

    assert village.ledger.maxlen == 500
    assert len(village.ledger) == 500
    assert village.ledger[0]["sequence"] == 1
    assert village.ledger[-1]["sequence"] == 500
