"""Tests for bounded NPC pathfinding and deterministic decision staggering."""
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

from ai.performance import (  # noqa: E402
    OccupancyView, PathfindingBudget, VersionedSet, decision_interval,
    rotated_entities, should_update_npc, without_occupancy_cells,
)


class Actor:
    def __init__(self, x=4, y=4, state="idle"):
        self.x, self.y = x, y
        self.home = (x, y)
        self.home_pos = (x, y)
        self.kind = "enemy"
        self.char = "s"
        self.ai_state = state


def test_path_budget_deduplicates_only_identical_path_queries():
    calls = []

    def bfs(grid, start, goal, blocked, max_dist=12):
        calls.append((start, goal, frozenset(blocked), max_dist))
        return (1, 0)

    budget = PathfindingBudget(bfs, max_requests=2)
    grid = [[0] * 4 for _ in range(4)]
    blocked = {(2, 2)}

    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert len(calls) == 1
    assert budget.requests == 1
    assert budget.cache_hits == 1

    budget.step(grid, (0, 1), (3, 1), blocked)
    assert budget.requests == 2
    assert len(calls) == 2


def test_path_budget_stops_expensive_searches_after_limit():
    calls = []
    budget = PathfindingBudget(
        lambda *args, **kwargs: calls.append(args) or (1, 0), max_requests=1,
    )
    grid = [[0] * 4 for _ in range(4)]

    assert budget.step(grid, (0, 0), (3, 0), set()) == (1, 0)
    assert budget.step(grid, (0, 1), (3, 1), set()) is None
    assert len(calls) == 1
    assert budget.budget_skips == 1


def test_nearby_npcs_are_updated_every_tick():
    npc = Actor()
    assert decision_interval(npc, distance=8, sight=8) == 1
    assert all(should_update_npc(npc, tick, 8, 8) for tick in range(8))


def test_far_patrol_decisions_are_staggered_without_randomness():
    npc = Actor()
    assert decision_interval(npc, distance=40, sight=8) == 4
    scheduled = [tick for tick in range(8)
                 if should_update_npc(npc, tick, 40, 8)]
    assert len(scheduled) == 2
    assert scheduled[1] - scheduled[0] == 4


def test_pursuit_states_keep_a_faster_update_interval():
    npc = Actor(state="chase")
    assert decision_interval(npc, distance=40, sight=8) == 2
    npc.ai_state = "return"
    assert decision_interval(npc, distance=40, sight=8) == 2
    npc.ai_state = "flee"
    assert decision_interval(npc, distance=40, sight=8) == 1


def test_rotated_processing_order_visits_every_entity_without_starvation():
    entities = [object() for _ in range(5)]
    seen = [rotated_entities(entities, tick)[0] for tick in range(5)]
    assert len({id(entity) for entity in seen}) == 5
    assert rotated_entities(entities, 0) == entities


def test_npc_reuses_route_tail_after_successful_movement():
    calls = []

    def bfs_path(grid, start, goal, blocked, max_dist=12):
        calls.append((start, goal))
        return [(1, 0), (2, 0), (3, 0)]

    npc = Actor(0, 0)
    grid = [[0] * 5 for _ in range(2)]
    budget = PathfindingBudget(lambda *args, **kwargs: None,
                               max_requests=2, bfs_path=bfs_path)
    can_walk = lambda _grid, x, y: 0 <= x < 5 and 0 <= y < 2

    assert budget.step_for_npc(
        npc, grid, (0, 0), (3, 0), set(), walkable=can_walk,
    ) == (1, 0)
    npc.x = 1
    assert budget.step_for_npc(
        npc, grid, (1, 0), (3, 0), set(), walkable=can_walk,
    ) == (1, 0)

    assert len(calls) == 1
    assert budget.requests == 1
    assert budget.route_reuses == 1


def test_npc_invalidates_cached_route_when_next_cell_becomes_blocked():
    calls = []

    def bfs_path(grid, start, goal, blocked, max_dist=12):
        calls.append((start, goal, frozenset(blocked)))
        return [(start[0] + 1, start[1]), (start[0] + 2, start[1]), goal]

    npc = Actor(0, 0)
    grid = [[0] * 5 for _ in range(2)]
    budget = PathfindingBudget(lambda *args, **kwargs: None,
                               max_requests=3, bfs_path=bfs_path)
    can_walk = lambda _grid, x, y: 0 <= x < 5 and 0 <= y < 2
    assert budget.step_for_npc(
        npc, grid, (0, 0), (3, 0), set(), walkable=can_walk,
    ) == (1, 0)
    npc.x = 1
    assert budget.step_for_npc(
        npc, grid, (1, 0), (3, 0), {(2, 0)}, walkable=can_walk,
    ) is None
    assert len(calls) == 2


def test_failed_route_is_retried_after_world_conditions_can_change():
    calls = []

    def bfs_path(grid, start, goal, blocked, max_dist=12):
        calls.append((start, goal))
        return [] if len(calls) == 1 else [(1, 0), (2, 0)]

    npc = Actor(0, 0)
    grid = [[0] * 4 for _ in range(2)]
    budget = PathfindingBudget(lambda *args, **kwargs: None,
                               max_requests=3, bfs_path=bfs_path)
    can_walk = lambda _grid, x, y: 0 <= x < 4 and 0 <= y < 2

    assert budget.step_for_npc(
        npc, grid, (0, 0), (2, 0), set(), walkable=can_walk,
    ) is None
    # A new budget represents the next simulation tick: failed searches are
    # deliberately not cached across ticks because occupancy/terrain can change.
    next_tick = PathfindingBudget(lambda *args, **kwargs: None,
                                  max_requests=3, bfs_path=bfs_path)
    assert next_tick.step_for_npc(
        npc, grid, (0, 0), (2, 0), set(), walkable=can_walk,
    ) == (1, 0)
    assert len(calls) == 2


def test_stagger_phase_is_stable_and_spreads_distinct_spawn_positions():
    first = Actor(1, 1)
    second = Actor(2, 1)
    first_phases = {
        tick for tick in range(4) if should_update_npc(first, tick, 40, 8)
    }
    second_phases = {
        tick for tick in range(4) if should_update_npc(second, tick, 40, 8)
    }
    assert len(first_phases) == len(second_phases) == 1
    assert first_phases != second_phases


def test_cached_route_keeps_moving_between_decision_ticks():
    npc = Actor(0, 0)
    npc.ai_cached_path = [(1, 0), (2, 0), (3, 0)]
    npc.ai_cached_path_goal = (3, 0)
    npc.ai_cached_path_from = (0, 0)
    npc.ai_cached_path_max_dist = 12
    grid = [[0] * 5 for _ in range(2)]
    npc.ai_cached_path_grid = id(grid)
    budget = PathfindingBudget(lambda *args, **kwargs: None, max_requests=0)
    can_walk = lambda _grid, x, y: 0 <= x < 5 and 0 <= y < 2

    first = budget.cached_step(npc, grid, (0, 0), set(), can_walk)
    npc.x += first[0]
    npc.y += first[1]
    second = budget.cached_step(npc, grid, (1, 0), set(), can_walk)

    assert first == second == (1, 0)
    assert budget.requests == 0
    assert budget.route_reuses == 2



def test_step_cache_revalidates_when_a_cached_first_step_becomes_blocked():
    calls = []
    answers = iter(((1, 0), (0, 1)))

    def bfs(_grid, _start, _goal, _blocked, max_dist=12):
        calls.append(max_dist)
        return next(answers)

    grid = [[0] * 4 for _ in range(3)]
    budget = PathfindingBudget(bfs, max_requests=3)
    blocked = set()

    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    blocked.add((1, 0))
    assert budget.step(grid, (0, 0), (3, 0), blocked) == (0, 1)

    assert len(calls) == 2
    assert budget.requests == 2


def test_step_cache_does_not_iterate_the_blocked_collection():
    class MembershipOnly:
        version = 0

        def __contains__(self, _cell):
            return False

        def __iter__(self):
            raise AssertionError("cache lookup must not scan blocked cells")

    calls = []
    budget = PathfindingBudget(
        lambda *_args, **_kwargs: calls.append(True) or (1, 0),
        max_requests=2,
    )
    grid = [[0] * 4 for _ in range(2)]
    blocked = MembershipOnly()

    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert len(calls) == 1
    assert budget.cache_hits == 1


def test_path_cache_recomputes_when_a_later_cell_becomes_blocked():
    calls = []
    paths = iter((
        [(1, 0), (2, 0), (3, 0)],
        [(0, 1), (1, 1), (2, 1), (3, 0)],
    ))

    def bfs_path(_grid, _start, _goal, _blocked, max_dist=12):
        calls.append(True)
        return next(paths)

    first = Actor(0, 0)
    second = Actor(0, 0)
    grid = [[0] * 4 for _ in range(2)]
    budget = PathfindingBudget(
        lambda *_args, **_kwargs: None, max_requests=3, bfs_path=bfs_path,
    )
    can_walk = lambda _grid, x, y: 0 <= x < 4 and 0 <= y < 2

    assert budget.step_for_npc(
        first, grid, (0, 0), (3, 0), set(), walkable=can_walk,
    ) == (1, 0)
    assert budget.step_for_npc(
        second, grid, (0, 0), (3, 0), {(2, 0)}, walkable=can_walk,
    ) == (0, 1)

    assert len(calls) == 2
    assert budget.requests == 2



def test_versioned_occupancy_invalidates_cached_query_without_iteration():
    class NoIterVersionedSet(VersionedSet):
        def __iter__(self):
            raise AssertionError("versioned cache token must not iterate occupancy")

    calls = []
    answers = iter(((1, 0), (0, 1)))

    def bfs(_grid, _start, _goal, _blocked, max_dist=12):
        calls.append(True)
        return next(answers)

    grid = [[0] * 4 for _ in range(3)]
    budget = PathfindingBudget(bfs, max_requests=3)
    blocked = NoIterVersionedSet()

    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert len(calls) == 1
    assert budget.cache_hits == 1

    blocked.add((1, 0))
    assert budget.step(grid, (0, 0), (3, 0), blocked) == (0, 1)
    assert len(calls) == 2
    assert budget.requests == 2



def test_occupancy_view_cache_token_tracks_base_generation_without_copying():
    class NoIterVersionedSet(VersionedSet):
        def __iter__(self):
            raise AssertionError("occupancy views must not iterate the world set")

    base = NoIterVersionedSet()
    view = without_occupancy_cells(base, (9, 9))
    calls = []
    answers = iter(((1, 0), (0, 1)))
    budget = PathfindingBudget(
        lambda *_args, **_kwargs: calls.append(True) or next(answers),
        max_requests=3,
    )
    grid = [[0] * 4 for _ in range(3)]

    assert isinstance(view, OccupancyView)
    assert budget.step(grid, (0, 0), (3, 0), view) == (1, 0)
    equivalent_view = without_occupancy_cells(base, (9, 9))
    assert budget.step(grid, (0, 0), (3, 0), equivalent_view) == (1, 0)
    assert len(calls) == 1

    base.add((1, 0))
    assert budget.step(grid, (0, 0), (3, 0), view) == (0, 1)
    assert len(calls) == 2
