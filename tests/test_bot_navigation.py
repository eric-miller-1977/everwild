"""Tests for map-aware pathfinding and route memory."""
from bot.navigation import (Navigator, discover_room_exits, farthest_reachable,
                            find_path)


WALKABLE = {0: True, 5: False, 6: True, 8: True}


def test_pathfinder_matches_server_diagonal_movement_through_blocked_sides():
    cells = {
        (0, 0): 0,
        (1, 0): 5,
        (0, 1): 5,
        (1, 1): 0,
    }

    assert find_path((0, 0), {(1, 1)}, cells, WALKABLE) == [(1, 1)]


def test_pathfinder_takes_the_shortest_legal_diagonal_route_around_a_wall():
    cells = {
        (0, 0): 0, (1, 0): 5, (2, 0): 0,
        (0, 1): 0, (1, 1): 0, (2, 1): 0,
    }

    path = find_path((0, 0), {(2, 0)}, cells, WALKABLE)

    assert path is not None
    assert path[-1] == (2, 0)
    assert len(path) == 2
    assert path[0] == (1, 1)


def test_navigator_keeps_route_progress_between_successful_moves():
    cells = {(x, y): 0 for y in range(3) for x in range(4)}
    navigator = Navigator()

    assert navigator.next_step(
        (0, 1), {(3, 1)}, cells, WALKABLE, goal_key="test-route",
    ) == (1, 0)
    # Simulate an authoritative state update after the first move.
    assert navigator.next_step(
        (1, 1), {(3, 1)}, cells, WALKABLE, goal_key="test-route",
    ) == (1, 0)
    assert navigator.routes["test-route"]["path"] == [(2, 1), (3, 1)]


def test_navigator_replans_when_the_next_route_cell_becomes_blocked():
    cells = {(x, y): 0 for y in range(3) for x in range(4)}
    navigator = Navigator()
    navigator.next_step((0, 1), {(3, 1)}, cells, WALKABLE, goal_key="test-route")

    step = navigator.next_step(
        (1, 1), {(3, 1)}, cells, WALKABLE,
        blocked={(2, 1)}, goal_key="test-route",
    )

    assert step is not None
    assert step != (1, 0)
    assert navigator.routes["test-route"]["path"][-1] == (3, 1)


def test_room_exit_finds_the_door_and_the_cell_outside_it():
    cells = {}
    for y in range(5):
        for x in range(7):
            cells[(x, y)] = 0
    for y in range(1, 4):
        for x in range(1, 5):
            cells[(x, y)] = 5
    cells[(2, 2)] = 8
    cells[(3, 2)] = 8
    cells[(4, 2)] = 6
    cells[(5, 2)] = 0

    room = discover_room_exits((2, 2), cells, WALKABLE, 7, 5)

    assert room is not None
    assert room["floors"] == frozenset({(2, 2), (3, 2)})
    assert room["exits"] == {(4, 2): (5, 2)}


def test_room_exit_allows_an_unknown_exterior_cell_as_a_single_probe():
    cells = {
        (2, 2): 8,
        (3, 2): 6,
    }

    room = discover_room_exits((2, 2), cells, WALKABLE, 7, 5)

    assert room is not None
    assert room["exits"] == {(3, 2): (4, 2)}


def test_navigator_keeps_independent_routes_while_candidates_are_evaluated():
    cells = {(x, y): 0 for y in range(5) for x in range(7)}
    navigator = Navigator(max_routes=4)

    toward_resource = navigator.next_step(
        (1, 2), {(5, 2)}, cells, WALKABLE, goal_key=("resource", 5, 2),
    )
    toward_frontier = navigator.next_step(
        (1, 2), {(1, 4)}, cells, WALKABLE, goal_key="explore:frontier",
    )
    continue_resource = navigator.next_step(
        (2, 2), {(5, 2)}, cells, WALKABLE, goal_key=("resource", 5, 2),
    )

    assert toward_resource == (1, 0)
    assert toward_frontier == (0, 1)
    assert continue_resource == (1, 0)
    assert ("resource", 5, 2) in navigator.routes
    assert "explore:frontier" in navigator.routes
    assert navigator.stats["route_progress"] == 1
    assert navigator.stats["cache_hits"] >= 1


def test_navigator_replans_when_a_later_route_cell_becomes_blocked():
    cells = {(x, y): 0 for y in range(3) for x in range(6)}
    navigator = Navigator()

    navigator.next_step(
        (0, 1), {(5, 1)}, cells, WALKABLE, goal_key="long-route",
    )
    step = navigator.next_step(
        (0, 1), {(5, 1)}, cells, WALKABLE,
        blocked={(3, 1)}, goal_key="long-route",
    )

    assert step is not None
    assert (3, 1) not in navigator.routes["long-route"]["path"]
    assert navigator.stats["route_invalidations"] == 1
    assert navigator.stats["replans"] == 1


def test_navigator_replans_after_unexpected_position_change():
    cells = {(x, y): 0 for y in range(5) for x in range(5)}
    navigator = Navigator()

    navigator.next_step(
        (0, 0), {(4, 4)}, cells, WALKABLE, goal_key="route",
    )
    navigator.next_step(
        (0, 1), {(4, 4)}, cells, WALKABLE, goal_key="route",
    )

    assert navigator.stats["route_invalidations"] == 1
    assert navigator.stats["replans"] == 1
    assert navigator.routes["route"]["position"] == (0, 1)


def test_navigator_evicts_least_recently_used_route_at_capacity():
    cells = {(x, y): 0 for y in range(5) for x in range(5)}
    navigator = Navigator(max_routes=2)

    navigator.next_step((0, 0), {(4, 0)}, cells, WALKABLE, goal_key="first")
    navigator.next_step((0, 0), {(0, 4)}, cells, WALKABLE, goal_key="second")
    # Touch the first route so the second becomes least recently used.
    navigator.next_step((0, 0), {(4, 0)}, cells, WALKABLE, goal_key="first")
    navigator.next_step((0, 0), {(4, 4)}, cells, WALKABLE, goal_key="third")

    assert "first" in navigator.routes
    assert "second" not in navigator.routes
    assert "third" in navigator.routes
    assert navigator.stats["cache_evictions"] == 1


def test_navigator_invalidates_only_routes_that_use_a_rejected_cell():
    navigator = Navigator()
    navigator.routes["affected"] = {
        "position": (0, 0), "path": [(1, 0), (2, 0)],
        "goals": frozenset({(2, 0)}),
    }
    navigator.routes["unrelated"] = {
        "position": (0, 0), "path": [(0, 1), (0, 2)],
        "goals": frozenset({(0, 2)}),
    }

    invalidated = navigator.invalidate_cell((1, 0))

    assert invalidated == 1
    assert "affected" not in navigator.routes
    assert "unrelated" in navigator.routes


def test_navigator_replans_when_the_same_goal_key_gets_new_goal_cells():
    cells = {(x, y): 0 for y in range(5) for x in range(5)}
    navigator = Navigator()

    first = navigator.next_step(
        (0, 2), {(4, 2)}, cells, WALKABLE, goal_key="dynamic-frontier",
    )
    second = navigator.next_step(
        (0, 2), {(0, 0)}, cells, WALKABLE, goal_key="dynamic-frontier",
    )

    assert first == (1, 0)
    assert second == (0, -1)
    assert navigator.stats["route_invalidations"] == 1
    assert navigator.stats["replans"] == 1
    assert navigator.routes["dynamic-frontier"]["goals"] == frozenset({(0, 0)})


def test_navigator_counts_a_replan_after_explicit_cell_invalidation():
    cells = {(x, y): 0 for y in range(3) for x in range(6)}
    navigator = Navigator()
    navigator.next_step(
        (0, 1), {(5, 1)}, cells, WALKABLE, goal_key="rejected-route",
    )

    assert navigator.invalidate_cell((2, 1)) == 1
    step = navigator.next_step(
        (0, 1), {(5, 1)}, cells, WALKABLE,
        blocked={(2, 1)}, goal_key="rejected-route",
    )

    assert step is not None
    assert navigator.stats["replans"] == 1
    assert (2, 1) not in navigator.routes["rejected-route"]["path"]



def test_farthest_reachable_prefers_a_distant_route_endpoint():
    cells = {(x, y): 0 for y in range(8) for x in range(12)}

    target = farthest_reachable((1, 1), cells, WALKABLE)

    assert target is not None
    assert max(abs(target[0] - 1), abs(target[1] - 1)) >= 6


def test_farthest_reachable_avoids_recent_destination_areas():
    cells = {(x, y): 0 for y in range(12) for x in range(16)}

    first = farthest_reachable((1, 1), cells, WALKABLE)
    second = farthest_reachable(
        first, cells, WALKABLE, avoid={first}, avoid_radius=3,
    )

    assert second is not None
    assert max(abs(second[0] - first[0]), abs(second[1] - first[1])) > 3
