"""Tests for map-aware pathfinding and route memory."""
from bot.navigation import Navigator, discover_room_exits, find_path


WALKABLE = {0: True, 5: False, 6: True, 8: True}


def test_pathfinder_rejects_diagonal_move_through_a_blocked_corner():
    cells = {
        (0, 0): 0,
        (1, 0): 5,
        (0, 1): 5,
        (1, 1): 0,
    }

    assert find_path((0, 0), {(1, 1)}, cells, WALKABLE) is None


def test_pathfinder_routes_around_a_wall_instead_of_cutting_the_corner():
    cells = {
        (0, 0): 0, (1, 0): 5, (2, 0): 0,
        (0, 1): 0, (1, 1): 0, (2, 1): 0,
    }

    path = find_path((0, 0), {(2, 0)}, cells, WALKABLE)

    assert path is not None
    assert path[-1] == (2, 0)
    assert len(path) >= 4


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
    assert navigator.path == [(2, 1), (3, 1)]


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
    assert navigator.path[-1] == (3, 1)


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
