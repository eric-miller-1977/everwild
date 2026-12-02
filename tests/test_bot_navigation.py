"""Tests for the standalone bot's pathfinding and house escape behavior."""
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from bot.agent import AutoPlayer
from bot.navigation import (
    DOOR_TILE, FLOOR_TILE, Navigator, find_path,
)


def open_map(width, height):
    cells = {(x, y): 0 for y in range(height) for x in range(width)}
    walkable = {0: True, 5: False, DOOR_TILE: True, FLOOR_TILE: True}
    return cells, walkable


def house_map():
    cells = {
        (1, 1): FLOOR_TILE,
        (2, 1): FLOOR_TILE,
        (3, 1): FLOOR_TILE,
        (4, 1): DOOR_TILE,
        (5, 1): 0,
        (6, 1): 0,
        (1, 0): 5, (2, 0): 5, (3, 0): 5, (4, 0): 5,
        (1, 2): 5, (2, 2): 5, (3, 2): 5, (4, 2): 5,
    }
    return cells, {0: True, 5: False, DOOR_TILE: True, FLOOR_TILE: True}


def test_pathfinder_does_not_cut_diagonal_between_walls():
    cells, walkable = open_map(3, 3)
    cells[(2, 1)] = 5
    cells[(1, 2)] = 5

    path = find_path(
        (1, 1), {(2, 2)}, cells, walkable, blocked=set(),
        allow_diagonal=True,
    )

    assert path is None


def test_pathfinder_allows_diagonal_when_both_sides_are_open():
    cells, walkable = open_map(3, 3)

    path = find_path(
        (1, 1), {(2, 2)}, cells, walkable, blocked=set(),
        allow_diagonal=True,
    )

    assert path == [(2, 2)]


def test_navigator_keeps_route_between_successful_steps():
    cells, walkable = open_map(6, 3)
    nav = Navigator()

    first = nav.step_to(
        (1, 1), {(4, 1)}, cells, walkable, set(), route_key="test",
    )
    second = nav.step_to(
        (2, 1), {(4, 1)}, cells, walkable, set(), route_key="test",
    )

    assert first == (1, 0)
    assert second == (1, 0)
    assert nav.routes["test"]["remaining"] == [(3, 1), (4, 1)]


def test_navigator_replans_when_the_next_cell_becomes_blocked():
    cells, walkable = open_map(5, 3)
    nav = Navigator()
    first = nav.step_to(
        (1, 1), {(3, 1)}, cells, walkable, set(), route_key="test",
    )
    blocked = {(2, 1)}
    second = nav.step_to(
        (1, 1), {(3, 1)}, cells, walkable, blocked, route_key="test",
    )

    assert first == (1, 0)
    assert second in {(0, -1), (0, 1)}
    assert second != (1, 0)


def test_bot_finds_house_door_and_then_steps_outside():
    cells, walkable = house_map()
    nav = Navigator()

    first = nav.escape_step(
        (2, 1), cells, walkable, set(), is_dungeon=False,
    )
    second = nav.escape_step(
        (3, 1), cells, walkable, set(), is_dungeon=False,
    )
    outside = nav.escape_step(
        (4, 1), cells, walkable, set(), is_dungeon=False,
    )

    assert first.active and first.step == (1, 0)
    assert second.active and second.step == (1, 0)
    assert outside.active and outside.step == (1, 0)
    assert nav.escape_step(
        (5, 1), cells, walkable, set(), is_dungeon=False,
    ).active is False


def test_bot_does_not_treat_dungeon_floor_as_a_house():
    cells, walkable = open_map(4, 4)
    cells[(1, 1)] = FLOOR_TILE
    nav = Navigator()

    result = nav.escape_step(
        (1, 1), cells, walkable, set(), is_dungeon=True,
    )

    assert result.active is False


def test_blocked_house_exit_does_not_cause_blind_wall_probing():
    cells, walkable = house_map()
    nav = Navigator()

    result = nav.escape_step(
        (4, 1), cells, walkable, {(5, 1)}, is_dungeon=False,
    )

    assert result.active is True
    assert result.step is None
    assert result.reason == "exit_blocked"


def test_agent_prioritizes_leaving_a_house():
    class DummyNet:
        def __init__(self):
            import queue
            self.inbox = queue.Queue()
            self.sent = []

        def send(self, **message):
            self.sent.append(message)

    rows = [
        "fffffff",
        "fiiigaa",
        "fffffff",
    ]
    agent = AutoPlayer(DummyNet(), "HouseBot", action_delay=0)
    agent.welcome = {
        "tiles": [
            {"id": 0, "walkable": True},
            {"id": 5, "walkable": False},
            {"id": DOOR_TILE, "walkable": True},
            {"id": FLOOR_TILE, "walkable": True},
        ]
    }
    agent.state = {
        "dead": False,
        "level": {"w": 7, "h": 3, "dungeon": False},
        "me": {"x": 2, "y": 1, "hp": 20, "maxhp": 20,
               "weapon": "sword", "inventory": []},
        "entities": [],
        "players": [],
        "view": {"x0": 0, "y0": 0, "rows": rows},
    }

    assert agent.decide() == {"t": "move", "dx": 1, "dy": 0}
    assert agent.current_goal == "navigation:escape_interior"
