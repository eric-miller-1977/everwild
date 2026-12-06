"""Focused tests for the optional graphical client (skipped without Pygame)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pygame = pytest.importorskip("pygame")
CLIENT_DIR = Path(__file__).resolve().parents[1] / "client"
if str(CLIENT_DIR) not in sys.path:
    sys.path.insert(0, str(CLIENT_DIR))

from pixel_client import PixelGame
from pixel_ui import PixelUI


def test_pixel_map_decoder_preserves_coordinates_and_fog_state():
    state = {
        "level": {"w": 20, "h": 20},
        "view": {"x0": 7, "y0": 9, "rows": ["aB ", " cD"]},
    }

    _level, cells = PixelGame._map_data(state)

    assert cells == [
        (7, 9, 0, True),
        (8, 9, 1, False),
        (8, 10, 2, True),
        (9, 10, 3, False),
    ]


def test_main_keyboard_direction_mapping_does_not_steal_ui_shortcuts():
    game = object.__new__(PixelGame)
    up = SimpleNamespace(key=pygame.K_UP, unicode="")
    b_key = SimpleNamespace(key=pygame.K_b, unicode="b")
    n_key = SimpleNamespace(key=pygame.K_n, unicode="n")
    diagonal = SimpleNamespace(key=pygame.K_b, unicode="B")

    assert game._direction(up) == (0, -1)
    assert game._direction(b_key) is None
    assert game._direction(n_key) is None
    assert game._diagonal_attack_direction(diagonal) == (-1, 1)


def test_crafting_status_checks_server_snapshot_inventory_and_station_range():
    state = {
        "me": {
            "x": 10, "y": 10,
            "inventory": [["wood", 3]],
            "gold": 0,
        },
        "level": {
            "structures": [{"type": "workbench", "x": 11, "y": 10}],
        },
    }
    ui = PixelUI(SimpleNamespace(state=state))

    status, allowed = ui._recipe_status(
        {"station": "workbench", "ingredients": {"wood": 2}}
    )

    assert allowed is True
    assert status == "Можно изготовить"


def test_crafting_status_rejects_missing_station_or_materials():
    state = {
        "me": {"x": 10, "y": 10, "inventory": [], "gold": 0},
        "level": {"structures": []},
    }
    ui = PixelUI(SimpleNamespace(state=state))

    station_status, station_allowed = ui._recipe_status(
        {"station": "forge", "ingredients": {"iron_ore": 3}}
    )
    material_status, material_allowed = ui._recipe_status(
        {"station": None, "ingredients": {"iron_ore": 3}}
    )

    assert station_allowed is False
    assert station_status.startswith("Нужна станция:")
    assert material_allowed is False
    assert material_status.startswith("Не хватает:")
