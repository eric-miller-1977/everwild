"""Regression tests for NPC/player cell occupancy in the network server."""
from pathlib import Path
import sys
from types import SimpleNamespace

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
GAME_DIR = SERVER_DIR / "game"
sys.path.insert(0, str(SERVER_DIR))
sys.path.insert(0, str(GAME_DIR))

import caravans  # noqa: E402
import village_sim  # noqa: E402
from config import GRASS  # noqa: E402


def make_world(width=4, height=3):
    grid = [[GRASS for _ in range(width)] for _ in range(height)]
    return SimpleNamespace(
        grid=grid, w=width, h=height, entities=[], settlements=[]
    )


def test_villager_pathfinding_treats_all_player_cells_as_occupied(monkeypatch):
    world = make_world()
    villager = SimpleNamespace(
        x=0, y=1, hp=10, profession="elder", caravan_status=None,
    )
    world.entities.append(villager)
    player_cell = (2, 1)
    captured = {}

    monkeypatch.setattr(
        village_sim, "_schedule_for",
        lambda _entity, _phase, _day_tick: ("work", player_cell),
    )
    monkeypatch.setattr(village_sim.RNG, "random", lambda: 0.0)

    def capture_blocked(_grid, _target, blocked):
        captured["blocked"] = set(blocked)
        return None

    monkeypatch.setattr(village_sim, "_nearest_free_destination", capture_blocked)

    village_sim.update_villagers({
        "world": world,
        "current": world,
        "player": SimpleNamespace(x=-999, y=-999),
        "player_cells": {player_cell},
        "day_phase": "day",
        "day_tick": 100,
    })

    assert player_cell in captured["blocked"]


def test_new_herd_animal_spawns_around_player_cells():
    world = make_world(width=4, height=2)
    settlement = SimpleNamespace(
        pens={"cow": {"interior": (1, 0, 2, 0)}},
        pen=None,
    )

    position = village_sim._free_cell_in_pen(
        world, settlement, "cow", player_cells={(1, 0)}
    )

    assert position == (2, 0)


def test_caravan_does_not_move_onto_player_cell():
    world = make_world()
    source = SimpleNamespace(name="Источник")
    destination = SimpleNamespace(name="Назначение")
    world.settlements = [source, destination]
    trader = SimpleNamespace(
        x=0, y=1, hp=10,
        caravan_status="outbound",
        caravan_source=0,
        caravan_destination=1,
        caravan_path=[(1, 1)],
        caravan_last_move=-100,
        caravan_blocked=0,
        current_task=None,
    )
    world.entities.append(trader)

    caravans.advance_caravans({
        "world": world,
        "player": SimpleNamespace(x=-999, y=-999),
        "current": world,
        "player_cells": {(1, 1)},
        "clock": 100,
        "log": [],
    })

    assert (trader.x, trader.y) == (0, 1)
    assert trader.caravan_path == [(1, 1)]
    assert trader.caravan_blocked == 1


def test_caravan_repath_avoids_every_player_cell():
    world = make_world(width=3, height=2)
    mover = SimpleNamespace(x=0, y=0, hp=10)
    blocked_player_cell = (1, 0)

    path = caravans._find_path(
        world, (0, 0), {(2, 0)}, mover,
        player_cells={blocked_player_cell},
    )

    assert path
    assert blocked_player_cell not in path
    assert path[-1] == (2, 0)
