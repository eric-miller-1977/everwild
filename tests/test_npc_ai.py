"""Unit tests for the grid-based NPC finite-state controller."""
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
GAME_DIR = SERVER_DIR / "game"
sys.path.insert(0, str(SERVER_DIR))
sys.path.insert(0, str(GAME_DIR))

from ai.controller import decide_hostile_action  # noqa: E402
from config import GRASS  # noqa: E402
from mechanics import bfs_step, has_los, in_reach  # noqa: E402


class Actor:
    def __init__(self, x, y, reach=1):
        self.x = x
        self.y = y
        self.reach = reach


def open_grid(width=12, height=8):
    return [[GRASS for _ in range(width)] for _ in range(height)]


def decide(npc, target, tick, occupied=(), grid=None):
    return decide_hostile_action(
        npc, target, grid or open_grid(), occupied, tick,
        sight=8, memory_ticks=5, has_los=has_los,
        bfs_step=bfs_step, in_reach=in_reach,
    )


def test_visible_target_enters_chase_and_remembers_position():
    wolf = Actor(1, 1)
    player = Actor(5, 1)

    result = decide(wolf, player, 10)

    assert result.state == "chase"
    assert result.step == (1, 0)
    assert wolf.ai_last_seen_position == (5, 1)
    assert wolf.ai_last_seen_tick == 10


def test_adjacent_visible_target_enters_attack_state():
    wolf = Actor(1, 1)
    player = Actor(2, 1)

    result = decide(wolf, player, 10)

    assert result.state == "attack"
    assert result.should_attack is True
    assert result.target is player


def test_lost_target_is_investigated_at_last_known_position():
    wolf = Actor(1, 1)
    player = Actor(5, 1)
    decide(wolf, player, 10)

    result = decide(wolf, None, 12)

    assert result.state == "investigate"
    assert result.step == (1, 0)


def test_memory_expires_and_npc_returns_to_patrol():
    wolf = Actor(1, 1)
    player = Actor(5, 1)
    decide(wolf, player, 10)

    result = decide(wolf, None, 16)

    assert result.state == "patrol"
    assert result.step is None
    assert wolf.ai_last_seen_position is None


def test_investigation_does_not_walk_into_occupied_last_position():
    wolf = Actor(1, 1)
    player = Actor(5, 1)
    decide(wolf, player, 10)

    result = decide(wolf, None, 11, occupied={(5, 1)})

    assert result.state == "investigate"
    assert result.step is None


def test_chase_respects_walls_and_does_not_step_diagonally():
    wolf = Actor(1, 1)
    player = Actor(4, 1)
    grid = open_grid()
    # A vertical wall forces the path to go around its endpoint.
    for y in range(0, 5):
        grid[y][2] = 2  # ROCK: opaque and not walkable.

    result = decide(wolf, player, 10, grid=grid)

    assert result.state == "chase"
    assert result.step in ((0, 1), (0, -1))
    assert abs(result.step[0]) + abs(result.step[1]) == 1
