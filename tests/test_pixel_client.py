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



def test_range_line_of_sight_stops_at_opaque_tiles():
    clear = {(0, 0): 0, (1, 0): 0, (2, 0): 0}
    blocked = {(0, 0): 0, (1, 0): 1, (2, 0): 0}

    assert PixelGame._has_line_of_sight(clear, 0, 0, 2, 0) is True
    assert PixelGame._has_line_of_sight(blocked, 0, 0, 2, 0) is False


def test_trade_s_and_w_shortcuts_open_sell_and_shop_screens():
    class DummyGame:
        state = {"me": {"inventory": [], "gold": 0}}

        def __init__(self):
            self.actions = []

        def send_action(self, kind, **payload):
            self.actions.append((kind, payload))

    game = DummyGame()
    ui = PixelUI(game)
    ui.push("trade", name="Торговец")

    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_s, unicode="s", mod=0,
    ))
    assert ui.modal["kind"] == "sell"

    ui.close()
    ui.push("trade", name="Торговец")
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_w, unicode="w", mod=0,
    ))
    assert ui.modal["kind"] == "shop"


def test_original_modal_close_shortcuts_are_preserved():
    game = SimpleNamespace(state=None, send_action=lambda *args, **kwargs: None)
    ui = PixelUI(game)
    event = lambda key, char: SimpleNamespace(
        type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
    )

    for kind, key, char in (
        ("inventory", pygame.K_i, "i"),
        ("crafting", pygame.K_c, "c"),
        ("skills", pygame.K_b, "b"),
    ):
        ui.open(kind)
        ui.handle_key(event(key, char))
        assert ui.modal is None


def test_elder_dialogue_can_open_and_return_from_village_overview():
    class DummyGame:
        state = {"me": {"inventory": [], "gold": 0}}

        def __init__(self):
            self.actions = []

        def send_action(self, kind, **payload):
            self.actions.append((kind, payload))

    game = DummyGame()
    ui = PixelUI(game)
    ui.push("dialogue", event={"dialogue_id": "elder", "choices": []})
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_v, unicode="v", mod=0,
    ))

    assert ui.modal["kind"] == "village"
    assert game.actions == [("village", {})]
    ui.close()
    assert ui.modal["kind"] == "dialogue"



def test_entity_sprite_key_uses_server_role_and_entity_metadata():
    from pixel_assets import entity_sprite_key

    assert entity_sprite_key({"ch": "v"}) == "npc_resident"
    assert entity_sprite_key({"ch": "f"}) == "npc_farmer"
    assert entity_sprite_key({"ch": "v", "job": "guard"}) == "npc_guard"
    assert entity_sprite_key({"ch": "v", "job": "crop_farmer"}) == "npc_farmer"
    assert entity_sprite_key({"ch": "v", "elder": True}) == "npc_elder"
    assert entity_sprite_key({"ch": "v", "caravan_active": True}) == "entity_caravan"
    assert entity_sprite_key({"ch": "c"}) == "entity_c"
    assert entity_sprite_key({"ch": "G"}) == "entity_G"


def test_character_and_creature_sprites_have_distinct_pixel_art():
    from pixel_assets import make_sprite

    variants = [
        "player", "npc_resident", "npc_farmer", "npc_herder",
        "npc_trader", "npc_guard", "npc_elder",
        "entity_r", "entity_g", "entity_b", "entity_w",
        "entity_c", "entity_o", "entity_h", "entity_k",
        "entity_d", "entity_e", "entity_p", "entity_z",
        "entity_s", "entity_G", "entity_C", "entity_caravan",
    ]
    rendered = [pygame.image.tostring(make_sprite(key), "RGBA")
                for key in variants]

    assert len(set(rendered)) == len(variants)
    assert all(make_sprite(key).get_size() == (16, 16) for key in variants)
    assert all(make_sprite(key).get_bounding_rect().width > 0 for key in variants)
