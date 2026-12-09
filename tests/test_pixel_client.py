"""Regression tests for the Pygame game client."""
from __future__ import annotations

import importlib.util
import queue
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import pygame
REPO_ROOT = Path(__file__).resolve().parents[1]
CLIENT_DIR = REPO_ROOT / "client"
SERVER_GAME_DIR = REPO_ROOT / "server" / "game"
if str(CLIENT_DIR) not in sys.path:
    sys.path.insert(0, str(CLIENT_DIR))


def _load_server_config():
    """Load server config by file path without relying on another test's sys.path."""
    spec = importlib.util.spec_from_file_location(
        "_everwild_server_config_for_tests", SERVER_GAME_DIR / "config.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load server/game/config.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

from pixel_client import (
    HUD_BOTTOM_MARGIN, MAX_PLAYER_NAME, MainMenu, Network, PixelGame,
    PROTOCOL_VERSION, TILE_SIZE, build_argument_parser,
    hud_vertical_metrics, resolve_player_name,
)
from pixel_ui import (
    PixelUI, centered_control_label, dialogue_panel_height,
    fit_control_label, inventory_content_layout, inventory_row_layout,
    inventory_tab_layout, quest_display_entries,
    centered_row_text_positions,
)
import pixel_ui
from keymap import normalize_pygame_event, pygame_control_rows


@pytest.mark.parametrize(
    ("raw_char", "expected_char"),
    [
        ("н", "y"), ("Н", "Y"),
        ("г", "u"), ("А", "F"), ("Ф", "A"),
        ("ё", "`"),
    ],
)


def test_pygame_key_normalization_uses_sdl_ascii_codes_without_init(
    raw_char, expected_char,
):
    event = SimpleNamespace(unicode=raw_char, key=pygame.K_UNKNOWN)

    key, char = normalize_pygame_event(event)

    assert key == ord(expected_char.lower())
    assert char == expected_char


def _welcome_game(version):
    closed = []
    inbox = queue.Queue()
    inbox.put({"t": "welcome", "version": version})
    game = object.__new__(PixelGame)
    game.welcome = None
    game.protocol_error = None
    game.closed = False
    game.logs = []
    game.state = None
    game.auto_attack = None
    game.sound_enabled = False
    game._audio_ready = False
    game._ping_sent_at = None
    game.net = SimpleNamespace(
        inbox=inbox,
        last_ping=time.monotonic(),
        send=lambda **_message: None,
        close=lambda: closed.append(True),
    )
    game.ui = SimpleNamespace(
        notify=lambda *_args: None,
        update_entity_index=lambda: None,
        on_message=lambda *_args: None,
    )
    return game, closed


def test_client_accepts_matching_protocol_version():
    game, closed = _welcome_game(PROTOCOL_VERSION)

    game.pump()

    assert game.welcome["version"] == PROTOCOL_VERSION
    assert game.protocol_error is None
    assert game.closed is False
    assert closed == []


def test_client_rejects_mismatched_protocol_version():
    game, closed = _welcome_game(PROTOCOL_VERSION + 1)

    game.pump()

    assert "Несовместимая версия протокола" in game.protocol_error
    assert game.closed is True
    assert closed == [True]


def test_network_close_shuts_down_socket_once():
    calls = []

    class FakeSocket:
        def shutdown(self, how):
            calls.append(("shutdown", how))

        def close(self):
            calls.append(("close",))

    net = object.__new__(Network)
    net.sock = FakeSocket()
    net.lock = threading.Lock()
    net.closed = False

    net.close()
    net.close()

    assert calls == [
        ("shutdown", socket.SHUT_RDWR),
        ("close",),
    ]


def test_client_game_support_modules_are_package_scoped():
    import game_support.config as client_config
    import game_support.data as client_data
    import game_support.logic as client_logic
    import game_support.mechanics as client_mechanics

    support_dir = CLIENT_DIR / "game_support"
    assert Path(client_config.__file__).parent == support_dir
    assert Path(client_data.__file__).parent == support_dir
    assert Path(client_logic.__file__).parent == support_dir
    assert Path(client_mechanics.__file__).parent == support_dir
    server_config = _load_server_config()

    assert server_config is not client_config
    assert server_config.RNG is not client_config.RNG
    assert sys.modules.get("data") is not client_data
    assert sys.modules.get("logic") is not client_logic
    assert sys.modules.get("mechanics") is not client_mechanics


def test_client_config_mirrors_server_low_object_tile_semantics():
    import game_support.config as client_config
    server_config = _load_server_config()

    assert client_config.LOW_OBJECT == server_config.LOW_OBJECT == 26
    assert client_config.GLYPH[26] == server_config.GLYPH[26] == "▪"
    assert client_config.WALKABLE == server_config.WALKABLE
    assert client_config.OPAQUE == server_config.OPAQUE
    assert 26 not in client_config.WALKABLE
    assert 26 not in client_config.OPAQUE


def test_client_config_mirrors_server_city_furniture_tile():
    import game_support.config as client_config
    server_config = _load_server_config()

    assert client_config.FURNITURE == server_config.FURNITURE == 27
    assert client_config.GLYPH[27] == server_config.GLYPH[27] == "¤"
    assert client_config.WALKABLE == server_config.WALKABLE
    assert client_config.OPAQUE == server_config.OPAQUE
    assert 27 not in client_config.WALKABLE
    assert 27 not in client_config.OPAQUE


def test_pixel_map_decoder_preserves_coordinates_and_fog_state():
    state = {
        "level": {"w": 20, "h": 20},
        "view": {"x0": 7, "y0": 9, "rows": ["aB ", " cD"]},
    }

    _level, cells = PixelGame._map_data(state)

    assert cells == [
        (7, 9, 0, "visible"),
        (8, 9, 1, "remembered"),
        (8, 10, 2, "visible"),
        (9, 10, 3, "remembered"),
    ]


def test_main_keyboard_direction_mapping_is_vim_only():
    game = object.__new__(PixelGame)
    expected = {
        "h": (-1, 0), "j": (0, 1),
        "k": (0, -1), "l": (1, 0),
    }
    for char, direction in expected.items():
        assert game._direction(SimpleNamespace(
            key=getattr(pygame, f"K_{char}"), unicode=char,
        )) == direction

    russian = {"р": (-1, 0), "о": (0, 1), "л": (0, -1), "д": (1, 0)}
    for char, direction in russian.items():
        assert game._direction(SimpleNamespace(
            key=pygame.K_UNKNOWN, unicode=char,
        )) == direction

    for key, char in (
        (pygame.K_w, "w"), (pygame.K_a, "a"),
        (pygame.K_s, "s"), (pygame.K_d, "d"),
        (pygame.K_UP, ""), (pygame.K_DOWN, ""),
        (pygame.K_LEFT, ""), (pygame.K_RIGHT, ""),
        (pygame.K_HOME, ""), (pygame.K_END, ""),
        (pygame.K_PAGEUP, ""), (pygame.K_PAGEDOWN, ""),
    ):
        event = SimpleNamespace(key=key, unicode=char)
        assert game._direction(event) is None

    for char in "yubn":
        assert game._direction(SimpleNamespace(
            key=getattr(pygame, f"K_{char}"), unicode=char,
        )) is None


def test_crafting_direction_accepts_only_cardinal_vim_keys():
    ui = PixelUI(SimpleNamespace(state={}))
    expected = {
        "h": (-1, 0), "р": (-1, 0),
        "j": (0, 1), "о": (0, 1),
        "k": (0, -1), "л": (0, -1),
        "l": (1, 0), "д": (1, 0),
    }
    for char, direction in expected.items():
        assert ui._direction(SimpleNamespace(
            key=pygame.K_UNKNOWN, unicode=char,
        )) == direction

    for char in "yubnнгит":
        assert ui._direction(SimpleNamespace(
            key=pygame.K_UNKNOWN, unicode=char,
        )) is None


@pytest.mark.parametrize(
    ("char", "expected_tab"),
    [("h", "recipes"), ("H", "recipes"), ("l", "stations"), ("L", "stations")],
)
def test_crafting_tabs_switch_with_hl_shortcuts(char, expected_tab):
    ui = PixelUI(SimpleNamespace(state={}))
    ui.open("crafting")
    ui.modal["cursor"] = 3

    handled = ui._handle_modal_key(SimpleNamespace(
        key=pygame.K_UNKNOWN, unicode=char,
    ))

    assert handled is True
    assert ui.modal["tab"] == expected_tab
    assert ui.modal["cursor"] == 0


def test_crafting_hl_keep_direction_meaning_while_placing_station():
    ui = PixelUI(SimpleNamespace(state={}))
    ui.open("crafting")
    ui.modal["tab"] = "stations"
    ui.modal["placing"] = True
    sent = []
    ui._stations = lambda: [("workbench", {})]
    ui._selected = lambda _rows: ("workbench", {})
    ui.send = lambda action, **payload: sent.append((action, payload))

    handled = ui._handle_modal_key(SimpleNamespace(
        key=pygame.K_UNKNOWN, unicode="l",
    ))

    assert handled is True
    assert ui.modal["tab"] == "stations"
    assert ui.modal["placing"] is False
    assert sent == [("build", {"station": "workbench", "dx": 1, "dy": 0})]


def test_pixel_q_is_not_a_quit_shortcut_while_targeting():
    commands = []
    game = object.__new__(PixelGame)
    game.ui = SimpleNamespace(modal=False, side_panel=None)
    game.chat = None
    game.aim_angle = None
    game.pending_action = "tool"
    game.closed = False
    game.net = SimpleNamespace(send=lambda **message: commands.append(message))

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_q, unicode="q", mod=0,
    ))

    assert game.pending_action == "tool"
    assert game.closed is False
    assert commands == []


def test_pixel_pending_action_survives_unrelated_shortcut():
    commands = []
    game = object.__new__(PixelGame)
    game.ui = SimpleNamespace(
        modal=False, side_panel=None,
        open_inventory=lambda: None, open_crafting=lambda: None,
        open_skills=lambda: None, open_livestock=lambda: None,
        open_interaction=lambda: None,
    )
    game.chat = None
    game.aim_angle = None
    game.pending_action = "tool"
    game.net = SimpleNamespace(send=lambda **message: commands.append(message))

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_r, unicode="r", mod=0,
    ))

    assert commands == [{"t": "respawn"}]
    assert game.pending_action == "tool"


def test_removed_p_and_e_shortcuts_are_inert_in_both_layouts():
    commands = []
    game = object.__new__(PixelGame)
    game.ui = SimpleNamespace(modal=False, side_panel=None)
    game.chat = None
    game.aim_angle = None
    game.pending_action = None
    game.closed = False
    game.net = SimpleNamespace(send=lambda **message: commands.append(message))

    for key, char in (
        (pygame.K_p, "p"), (pygame.K_e, "e"),
        (pygame.K_UNKNOWN, "з"), (pygame.K_UNKNOWN, "у"),
    ):
        game.handle_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
        ))

    assert commands == []
    assert game.closed is False


def test_pixel_pending_action_rejects_diagonal_keys():
    for key, char in (
        (pygame.K_y, "y"), (pygame.K_u, "u"),
        (pygame.K_b, "b"), (pygame.K_n, "n"),
        (pygame.K_UNKNOWN, "н"), (pygame.K_UNKNOWN, "г"),
        (pygame.K_UNKNOWN, "и"), (pygame.K_UNKNOWN, "т"),
    ):
        commands = []
        game = object.__new__(PixelGame)
        game.ui = SimpleNamespace(modal=False, side_panel=None)
        game.chat = None
        game.aim_angle = None
        game.pending_action = "tool"
        game.state = {"me": {"tool": "pickaxe"}}
        game.net = SimpleNamespace(send=lambda **message: commands.append(message))
        game.handle_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
        ))
        assert commands == []
        assert game.pending_action == "tool"


def test_pixel_livestock_shortcuts_use_f_and_c_in_russian_layout():
    sent = []
    game = SimpleNamespace(
        state={},
        send_action=lambda command, **payload: sent.append((command, payload)),
    )
    ui = PixelUI(game)
    ui.open("livestock", cursor=2)

    ui._handle_modal_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_f, unicode="а", mod=0,
    ))
    ui._handle_modal_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_f, unicode="А", mod=pygame.KMOD_SHIFT,
    ))
    ui._handle_modal_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_s, unicode="с", mod=0,
    ))

    assert sent == [
        ("livestock", {"action": "feed", "index": 2}),
        ("livestock", {"action": "feed_all"}),
        ("livestock", {"action": "collect_all"}),
    ]

    ui._handle_modal_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_f, unicode="ф", mod=0,
    ))
    assert len(sent) == 3


def test_pixel_modal_close_shortcut_works_in_russian_layout():
    ui = PixelUI(SimpleNamespace(state={}, send_action=lambda *_args, **_kwargs: None))
    ui.open_inventory()

    ui._handle_modal_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_i, unicode="ш", mod=0,
    ))

    assert ui.modal is None


def test_main_menu_control_guide_uses_the_current_hotkey_table():
    from keymap import HOTKEYS

    rows = pygame_control_rows()
    keys = {key for key, _description in rows}
    descriptions = {description for _key, description in rows}

    assert HOTKEYS["move"] in keys
    assert HOTKEYS["interact"] in keys
    assert HOTKEYS["manual_aim"] in keys
    assert HOTKEYS["tool"] in keys
    assert HOTKEYS["farm"] in keys
    assert HOTKEYS["fertilize"] in keys
    assert HOTKEYS["inventory"] in keys
    assert "H/L" in keys
    assert "c" not in {key.lower() for key in keys}
    assert "b" not in {key.lower() for key in keys}
    assert "m" not in {key.lower() for key in keys}
    assert HOTKEYS["side_panels"] in keys
    assert HOTKEYS["journal"] in keys
    assert "WASD" not in keys
    assert "Q" not in keys
    assert "Перемещение по миру" in descriptions


def test_character_menu_opens_with_i_and_hl_cycles_all_sections():
    sent = []
    game = SimpleNamespace(
        state={"me": {}, "level": {}},
        send_action=lambda command, **payload: sent.append((command, payload)),
    )
    ui = PixelUI(game)

    ui.open_activity_menu()
    assert ui.modal["kind"] == "activity_menu"
    assert ui.modal["category_index"] == 0

    for expected in (1, 2, 3, 0):
        ui.handle_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=pygame.K_l, unicode="l", mod=0,
        ))
        assert ui.modal["category_index"] == expected

    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_h, unicode="р", mod=0,
    ))
    assert ui.modal["category_index"] == 3
    assert sent == []

    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0,
    ))
    ui.open_activity_menu()
    assert ui.modal["category_index"] == 3


def test_character_menu_enter_opens_selected_submenu_and_escape_returns():
    game = SimpleNamespace(
        state={"me": {}, "level": {}},
        send_action=lambda *_args, **_payload: None,
    )
    ui = PixelUI(game)
    event = lambda key, char="": SimpleNamespace(
        type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
    )

    ui.open_activity_menu()
    ui.handle_key(event(pygame.K_l, "l"))
    ui.handle_key(event(pygame.K_RETURN))
    assert [modal["kind"] for modal in ui.stack] == [
        "activity_menu", "crafting",
    ]

    ui.handle_key(event(pygame.K_ESCAPE))
    assert ui.modal["kind"] == "activity_menu"
    assert ui.modal["category_index"] == 1

    ui.handle_key(event(pygame.K_h, "р"))
    ui.handle_key(event(pygame.K_RETURN))
    assert ui.modal["kind"] == "inventory"
    assert ui.modal["inventory_category"] == "all"

    ui.handle_key(event(pygame.K_i, "ш"))
    assert ui.modal["kind"] == "activity_menu"
    ui.handle_key(event(pygame.K_ESCAPE))
    assert ui.modal is None


def test_character_menu_farm_section_requests_livestock_once_and_respects_dungeons():
    sent = []
    game = SimpleNamespace(
        state={"me": {}, "level": {}},
        send_action=lambda command, **payload: sent.append((command, payload)),
    )
    ui = PixelUI(game)
    event = lambda key, char="": SimpleNamespace(
        type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
    )

    ui.open_activity_menu()
    ui.handle_key(event(pygame.K_l, "l"))
    ui.handle_key(event(pygame.K_l, "l"))
    ui.handle_key(event(pygame.K_RETURN))

    assert ui.modal["kind"] == "livestock"
    assert [modal["kind"] for modal in ui.stack] == [
        "activity_menu", "livestock",
    ]
    assert sent == [("livestock", {"action": "list"})]

    ui.handle_key(event(pygame.K_ESCAPE))
    game.state["level"]["dungeon"] = True
    ui.handle_key(event(pygame.K_RETURN))
    assert ui.modal["kind"] == "activity_menu"
    assert sent == [("livestock", {"action": "list"})]


def test_character_menu_draws_at_compact_and_wide_resolutions():
    pygame.font.init()
    game = SimpleNamespace(
        font=pygame.font.Font(None, 28),
        small_font=pygame.font.Font(None, 20),
        tiny_font=pygame.font.Font(None, 16),
        state={"me": {}},
    )
    ui = PixelUI(game)
    ui.open_activity_menu()

    for size in ((460, 380), (620, 520), (1280, 820)):
        surface = pygame.Surface(size)
        ui.draw(surface)
        assert surface.get_clip() == surface.get_rect()


def test_global_management_shortcuts_only_open_the_character_menu():
    calls = []
    game = object.__new__(PixelGame)
    game.ui = SimpleNamespace(
        modal=False, side_panel=None,
        open_activity_menu=lambda: calls.append("activity"),
        open_interaction=lambda: None,
    )
    game.chat = None
    game.aim_angle = None
    game.pending_action = None
    game.net = SimpleNamespace(send=lambda **_message: None)

    def press(key, char):
        game.handle_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
        ))

    press(pygame.K_i, "ш")
    press(pygame.K_c, "с")
    press(pygame.K_b, "и")
    press(pygame.K_m, "ь")

    assert calls == ["activity"]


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



def test_trade_b_requests_shop_from_server_and_x_opens_sell_screen():
    class DummyGame:
        state = {"me": {"inventory": [], "gold": 0}}

        def __init__(self):
            self.actions = []

        def send_action(self, kind, **payload):
            self.actions.append((kind, payload))

    game = DummyGame()
    ui = PixelUI(game)
    ui.active_npc = {"id": "city_weapon_merchant_1"}
    ui.push("trade", name="Торговец")

    for key, char in (
        (pygame.K_w, "w"), (pygame.K_a, "a"),
        (pygame.K_s, "s"), (pygame.K_d, "d"),
    ):
        ui.handle_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
        ))
        assert ui.modal["kind"] == "trade"

    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_x, unicode="x", mod=0,
    ))
    assert ui.modal["kind"] == "sell"

    ui.close()
    ui.push("trade", name="Торговец")
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_b, unicode="b", mod=0,
    ))
    # The client requests the shop; only the server response opens it.
    assert ui.modal["kind"] == "trade"
    assert game.actions == [
        ("trade", {"action": "shop", "npc_id": "city_weapon_merchant_1"})
    ]

    ui.on_message({
        "t": "shop",
        "title": "Оружейная лавка",
        "items": [{"id": "sword", "name": "Меч", "price": 25}],
    })
    assert ui.modal["kind"] == "shop"
    assert ui.modal["title"] == "Оружейная лавка"
    assert ui.modal["offers"] == [
        {"id": "sword", "name": "Меч", "price": 25}
    ]


def test_trade_jk_selection_and_enter_execute_selected_action():
    class DummyGame:
        state = {"me": {"inventory": [], "gold": 100}}

        def __init__(self):
            self.actions = []

        def send_action(self, kind, **payload):
            self.actions.append((kind, payload))

    ui = PixelUI(DummyGame())
    ui.push("trade", name="Торговец")
    for _ in range(2):
        ui.handle_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=pygame.K_j, unicode="j", mod=0,
        ))
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0,
    ))

    assert ui.game.actions == [("trade", {"action": "sell_meat"})]


def test_activity_submenus_return_to_category_menu_with_i_or_escape():
    game = SimpleNamespace(state=None, send_action=lambda *args, **kwargs: None)
    event = lambda key, char="": SimpleNamespace(
        type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
    )

    for kind in ("inventory", "crafting", "livestock", "skills"):
        ui = PixelUI(game)
        ui.open_activity_menu()
        ui.push(kind)
        ui.handle_key(event(pygame.K_ESCAPE))
        assert ui.modal["kind"] == "activity_menu"

        ui.push(kind)
        ui.handle_key(event(pygame.K_i, "i"))
        assert ui.modal["kind"] == "activity_menu"

    ui.handle_key(event(pygame.K_ESCAPE))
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
    assert entity_sprite_key({"ch": "m"}) == "entity_m"
    assert entity_sprite_key({"ch": "j"}) == "entity_j"
    assert entity_sprite_key({"ch": "G"}) == "entity_G"


def test_character_and_creature_sprites_have_distinct_pixel_art():
    from pixel_assets import make_sprite

    variants = [
        "player", "npc_resident", "npc_farmer", "npc_herder",
        "npc_trader", "npc_guard", "npc_elder",
        "entity_r", "entity_g", "entity_b", "entity_w",
        "entity_c", "entity_o", "entity_h", "entity_m", "entity_j",
        "entity_k", "entity_d", "entity_e", "entity_p", "entity_z",
        "entity_s", "entity_G", "entity_C", "entity_caravan",
    ]
    rendered = [pygame.image.tostring(make_sprite(key), "RGBA")
                for key in variants]

    assert len(set(rendered)) == len(variants)
    assert all(make_sprite(key).get_size() == (16, 16) for key in variants)
    assert all(make_sprite(key).get_bounding_rect().width > 0 for key in variants)



def _aim_test_state(weapon, entities):
    return {
        "level": {"w": 12, "h": 5},
        "me": {"x": 1, "y": 2, "weapon": weapon},
        "view": {
            "x0": 0, "y0": 0,
            "rows": ["a" * 12 for _ in range(5)],
        },
        "entities": entities,
    }


def test_ranged_aim_preview_stops_at_the_first_entity():
    game = object.__new__(PixelGame)
    game.state = _aim_test_state("bow", [
        {"x": 4, "y": 2, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
        {"x": 6, "y": 2, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game.aim_angle = 0

    cells, target, ranged = game._aim_preview()

    assert ranged is True
    assert (target.x, target.y) == (4, 2)
    assert cells == {(2, 2), (3, 2), (4, 2)}
    assert (5, 2) not in cells


def test_auto_aim_uses_original_game_geometry_and_weapon_snapping():
    game = object.__new__(PixelGame)
    game.state = _aim_test_state("sword", [
        {"x": 2, "y": 1, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game.last_angle = 0.0

    assert game._nearest_target_angle() == 315.0


def _aim_input_game(state):
    class DummyNetwork:
        def __init__(self):
            self.commands = []

        def send(self, **message):
            self.commands.append(message)

    game = object.__new__(PixelGame)
    game.state = state
    game.last_angle = 0.0
    game.aim_angle = None
    game.pending_action = None
    game.chat = None
    game.auto_attack = None
    game.name = "TestPlayer"
    game.request_seq = 0
    game.closed = False
    game.held_move_keys = {}
    game.next_move_at = 0.0
    game.ui = SimpleNamespace(modal=None)
    game.net = DummyNetwork()
    return game


def test_auto_attack_acquires_the_nearest_hostile_without_a_keypress():
    state = _aim_test_state("sword", [
        {"id": "enemy:g:Training Goblin:2:1",
         "x": 2, "y": 1, "ch": "g", "name": "Training Goblin",
         "kind": "enemy", "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)

    game.update_auto_attack(now=10.0)

    assert game.aim_angle is None
    assert game.auto_attack["target_id"] == "enemy:g:Training Goblin:2:1"
    assert game.net.commands == [{
        "t": "attack", "angle": 315.0,
        "target_id": "enemy:g:Training Goblin:2:1",
        "req_id": "TestPlayer:1",
    }]


@pytest.mark.parametrize(
    "entities",
    [
        [],
        [{"x": 5, "y": 2, "ch": "g", "kind": "enemy",
          "att": "hostile", "hp": 8}],  # outside sword reach
        [{"x": 2, "y": 1, "ch": "g", "kind": "enemy",
          "att": "neutral", "hp": 8}],  # nearby, but not hostile
        [{"x": 2, "y": 1, "ch": "l", "kind": "livestock",
          "att": "hostile", "hp": 8}],  # livestock is never an auto-attack target
        [{"x": 2, "y": 1, "ch": "g", "kind": "enemy",
          "att": "hostile", "owner": "player", "hp": 8}],
    ],
)


def test_auto_attack_waits_when_there_is_no_attackable_enemy(entities):
    game = _aim_input_game(_aim_test_state("sword", entities))

    game.update_auto_attack(now=10.0)

    assert game.auto_attack is None
    assert game.net.commands == []


def test_auto_attack_does_not_target_an_enemy_blocked_by_terrain():
    state = _aim_test_state("bow", [
        {"x": 4, "y": 2, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    rows = list(state["view"]["rows"])
    row = list(rows[2])
    row[3] = "b"  # Tree blocks line of sight to the enemy.
    rows[2] = "".join(row)
    state["view"]["rows"] = rows
    game = _aim_input_game(state)

    game.update_auto_attack(now=10.0)

    assert game.auto_attack is None
    assert game.net.commands == []


def test_auto_attack_retargets_another_hostile_when_the_current_target_dies():
    state = _aim_test_state("sword", [
        {"id": "enemy:g:TargetA:2:1", "x": 2, "y": 1,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
        {"id": "enemy:g:TargetB:2:3", "x": 2, "y": 3,
         "ch": "g", "name": "TargetB", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)
    game.update_auto_attack(now=10.0)
    assert game.auto_attack["target_id"] == "enemy:g:TargetA:2:1"

    game.auto_attack["pending_req_id"] = None
    game.state = {**state, "entities": [state["entities"][1]]}
    game._targeting_source = None
    game.update_auto_attack(now=10.6)

    assert game.auto_attack["target_id"] == "enemy:g:TargetB:2:3"
    assert len(game.net.commands) == 2


def test_auto_attack_pauses_during_manual_aim_and_resumes_afterward():
    state = _aim_test_state("bow", [
        {"id": "enemy:g:TargetA:4:2", "x": 4, "y": 2,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)
    game.aim_angle = 90.0

    game.update_auto_attack(now=10.0)
    assert game.auto_attack is None
    assert game.net.commands == []

    game.aim_angle = None
    game.update_auto_attack(now=10.1)
    assert game.auto_attack["target_id"] == "enemy:g:TargetA:4:2"
    assert len(game.net.commands) == 1



def test_auto_attack_backs_off_after_non_cooldown_server_rejection():
    game = _aim_input_game(_aim_test_state("sword", [
        {"id": "enemy:g:TargetA:2:1", "x": 2, "y": 1,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ]))
    game.update_auto_attack(now=50.0)
    pending = game.auto_attack["pending_req_id"]

    game._handle_auto_attack_error({
        "req_id": pending, "code": "invalid_target", "text": "invalid target",
    })
    assert game.auto_attack is None

    retry_at = game.auto_attack_retry_at
    game.update_auto_attack(now=retry_at - 0.01)
    assert len(game.net.commands) == 1

    game.update_auto_attack(now=retry_at + 0.01)
    assert len(game.net.commands) == 2


def test_enemy_health_bar_visibility_matches_original_and_selected_target():
    healthy = {"x": 4, "y": 2, "ch": "g", "kind": "enemy",
               "hp": 8, "maxhp": 8}
    damaged = {**healthy, "hp": 3}
    boss = {"x": 4, "y": 2, "ch": "G", "kind": "enemy",
            "hp": 35, "maxhp": 35}
    chest = {"x": 4, "y": 2, "ch": "C", "kind": "chest",
             "hp": 1, "maxhp": 1}

    assert PixelGame._should_draw_entity_hp(healthy) is False
    assert PixelGame._should_draw_entity_hp(
        healthy, SimpleNamespace(x=4, y=2)
    ) is True
    assert PixelGame._should_draw_entity_hp(damaged) is True
    assert PixelGame._should_draw_entity_hp(boss) is True
    assert PixelGame._should_draw_entity_hp(chest) is False



def test_ranged_aim_preview_stops_before_opaque_tiles():
    game = object.__new__(PixelGame)
    state = _aim_test_state("bow", [
        {"x": 4, "y": 2, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    rows = list(state["view"]["rows"])
    row = list(rows[2])
    row[3] = "b"  # tile id 1: tree, opaque to the original targeting code
    rows[2] = "".join(row)
    state["view"]["rows"] = rows
    game.state = state
    game.aim_angle = 0

    cells, target, ranged = game._aim_preview()

    assert ranged is True
    assert target is None
    assert cells == {(2, 2)}



def test_draw_world_overlays_unpacks_original_two_value_aim_preview():
    game = object.__new__(PixelGame)
    game.state = _aim_test_state("bow", [
        {"x": 4, "y": 2, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8, "maxhp": 8},
    ])
    game.aim_angle = 0
    game.pending_action = None
    surface = pygame.Surface((12 * 28, 5 * 28))

    # This exercises the actual map rendering path, not only _aim_preview().
    # The original logic helper returns exactly (affected_cells, target).
    game._draw_world_overlays(
        surface, game.state,
        x0=0, y0=0, offset_x=0, offset_y=0,
        view_w=12, view_h=5,
    )



def test_weapon_radius_is_hidden_normally_and_visible_during_manual_aim(monkeypatch):
    import pixel_client

    game = object.__new__(PixelGame)
    game.state = _aim_test_state("bow", [])
    game.aim_angle = None
    game.pending_action = None
    surface = pygame.Surface((12 * 28, 5 * 28))
    ring_calls = []
    monkeypatch.setattr(
        pixel_client, "game_reach_ring",
        lambda _state: ring_calls.append(True) or {(2, 2)},
    )

    game._draw_world_overlays(
        surface, game.state,
        x0=0, y0=0, offset_x=0, offset_y=0,
        view_w=12, view_h=5,
    )
    assert ring_calls == []

    game.aim_angle = 0
    game._draw_world_overlays(
        surface, game.state,
        x0=0, y0=0, offset_x=0, offset_y=0,
        view_w=12, view_h=5,
    )
    assert ring_calls == [True]


def test_v_no_longer_toggles_or_displays_the_weapon_radius():
    game = _aim_input_game(_aim_test_state("bow", []))

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_v, unicode="v", mod=0,
    ))

    assert not hasattr(game, "show_range")
    assert game.aim_angle is None
    assert game.net.commands == []



@pytest.mark.parametrize(
    ("fullscreen", "window_size", "expected_size", "expected_flags"),
    [
        (True, (900, 700), (0, 0), pygame.FULLSCREEN),
        (False, (900, 700), (900, 700), pygame.RESIZABLE),
    ],
)


def test_display_mode_uses_the_requested_mode(
    monkeypatch, fullscreen, window_size, expected_size, expected_flags,
):
    game = object.__new__(PixelGame)
    game.fullscreen = fullscreen
    expected_surface = pygame.Surface(window_size)
    calls = []

    def fake_set_mode(size, flags):
        calls.append((size, flags))
        return expected_surface

    monkeypatch.setattr(pygame.display, "set_mode", fake_set_mode)

    assert game._set_display_mode(window_size) is expected_surface
    assert game.screen is expected_surface
    assert calls == [(expected_size, expected_flags)]
    if not fullscreen:
        assert game.window_size == window_size



def test_windowed_mode_is_the_default_and_fullscreen_is_opt_in():
    from inspect import signature

    assert signature(PixelGame).parameters["fullscreen"].default is False
    assert MainMenu("127.0.0.1", 7777).fullscreen is False

    parser = build_argument_parser()
    assert parser.parse_args([]).fullscreen is False
    assert parser.parse_args(["--windowed"]).fullscreen is False
    assert parser.parse_args(["--fullscreen"]).fullscreen is True

    with pytest.raises(SystemExit):
        parser.parse_args(["--windowed", "--fullscreen"])


def _held_movement_game():
    class DummyNetwork:
        def __init__(self):
            self.commands = []

        def send(self, **message):
            self.commands.append(message)

    game = object.__new__(PixelGame)
    game.held_move_keys = {}
    game.next_move_at = 0.0
    game.net = DummyNetwork()
    game.ui = SimpleNamespace(modal=None)
    game.chat = None
    game.aim_angle = None
    game.pending_action = None
    game.closed = False
    return game


@pytest.mark.parametrize(
    ("key", "char", "direction"),
    [
        (pygame.K_h, "h", (-1, 0)),
        (pygame.K_j, "j", (0, 1)),
        (pygame.K_k, "k", (0, -1)),
        (pygame.K_l, "l", (1, 0)),
    ],
)


def test_shift_hjkl_no_longer_sends_directional_attack(key, char, direction):
    game = _held_movement_game()

    game.handle_key(SimpleNamespace(
        key=key, unicode=char.upper(), mod=pygame.KMOD_SHIFT,
    ))

    dx, dy = direction
    assert game.net.commands == [{"t": "move", "dx": dx, "dy": dy}]
    assert all(command["t"] != "attack" for command in game.net.commands)


def test_hjk_movement_repeats_while_key_is_held_and_stops_on_release():
    game = _held_movement_game()
    event = SimpleNamespace(
        key=pygame.K_h, unicode="h", mod=0,
    )

    game.handle_key(event)
    assert game.net.commands == [{"t": "move", "dx": -1, "dy": 0}]

    next_move = game.next_move_at
    game.handle_key(event)  # OS key-repeat must not send a duplicate move.
    game.update_held_movement(now=next_move - 0.001)
    assert len(game.net.commands) == 1

    game.update_held_movement(now=next_move)
    assert game.net.commands[-1] == {"t": "move", "dx": -1, "dy": 0}
    assert len(game.net.commands) == 2

    game.handle_key_up(SimpleNamespace(key=pygame.K_h))
    game.update_held_movement(now=next_move + 1.0)
    assert len(game.net.commands) == 2
    assert game.held_move_keys == {}


def test_held_movement_waits_for_server_melee_recovery_tick():
    game = _held_movement_game()
    game.state = {
        "tick": 10,
        "me": {"move_locked_until_tick": 11},
    }
    event = SimpleNamespace(key=pygame.K_h, unicode="h", mod=0)

    game.handle_key(event)

    assert game.net.commands == []
    assert game.held_move_keys == {pygame.K_h: (-1, 0)}

    game.update_held_movement(now=game.next_move_at + 1.0)
    assert game.net.commands == []
    assert game.held_move_keys == {pygame.K_h: (-1, 0)}

    # A state snapshot is sent only after the server has processed the NPC turn.
    game.state = {
        "tick": 11,
        "me": {"move_locked_until_tick": 11},
    }
    game.update_held_movement(now=game.next_move_at + 1.0)

    assert game.net.commands == [{"t": "move", "dx": -1, "dy": 0}]


def test_russian_layout_held_movement_releases_same_sdl_key_that_started_it():
    game = _held_movement_game()
    # Pygame reports the layout's logical key symbol (L) while unicode
    # identifies the physical K key under the Russian layout.
    game.handle_key(SimpleNamespace(
        key=pygame.K_l, unicode="л", mod=0,
    ))

    assert game.net.commands == [{"t": "move", "dx": 0, "dy": -1}]
    assert game.held_move_keys == {pygame.K_l: (0, -1)}

    game.handle_key_up(SimpleNamespace(key=pygame.K_l, unicode=""))
    assert game.held_move_keys == {}
    game.update_held_movement(now=game.next_move_at + 1.0)
    assert len(game.net.commands) == 1


def test_held_movement_uses_latest_direction_and_restores_previous_on_keyup():
    game = _held_movement_game()
    game.handle_key(SimpleNamespace(
        key=pygame.K_h, unicode="h", mod=0,
    ))
    game.handle_key(SimpleNamespace(
        key=pygame.K_k, unicode="k", mod=0,
    ))

    assert game.net.commands == [
        {"t": "move", "dx": -1, "dy": 0},
        {"t": "move", "dx": 0, "dy": -1},
    ]

    game.handle_key_up(SimpleNamespace(key=pygame.K_k))
    next_move = game.next_move_at
    game.update_held_movement(now=next_move)
    assert game.net.commands[-1] == {"t": "move", "dx": -1, "dy": 0}


def test_held_movement_clears_when_modal_or_focus_blocks_game_input():
    game = _held_movement_game()
    game.handle_key(SimpleNamespace(
        key=pygame.K_l, unicode="l", mod=0,
    ))
    game.ui.modal = {"kind": "inventory"}

    game.update_held_movement(now=game.next_move_at + 1.0)

    assert len(game.net.commands) == 1
    assert game.held_move_keys == {}
    assert game.next_move_at == 0.0

    game.ui.modal = None
    game.handle_key(SimpleNamespace(
        key=pygame.K_j, unicode="j", mod=0,
    ))
    game.clear_held_movement()  # Also used for WINDOWFOCUSLOST.
    game.update_held_movement(now=game.next_move_at + 1.0)
    assert len(game.net.commands) == 2
    assert game.held_move_keys == {}



def test_walk_animation_activates_on_position_change_then_returns_to_idle():
    game = object.__new__(PixelGame)
    game._movement_tracks = {}

    # Initial snapshots and unchanged positions do not animate.
    assert game._movement_frame(("entity", "wolf"), 4, 5, now=1.00) == 0
    assert game._movement_frame(("entity", "wolf"), 4, 5, now=1.15) == 0

    # A changed server position starts a short two-frame walk cycle.
    assert game._movement_frame(("entity", "wolf"), 5, 5, now=2.00) == 0
    assert game._movement_frame(("entity", "wolf"), 5, 5, now=2.13) == 1
    assert game._movement_frame(("entity", "wolf"), 5, 5, now=2.25) == 0

    # Once the movement window expires, the sprite stays in its idle pose.
    assert game._movement_frame(("entity", "wolf"), 5, 5, now=2.40) == 0


def test_walk_sprite_frames_are_distinct_and_keep_pixel_art_dimensions():
    from pixel_assets import make_sprite

    idle = make_sprite("player", frame=0)
    walking = make_sprite("player", frame=1)

    assert idle.get_size() == walking.get_size() == (16, 16)
    assert pygame.image.tostring(idle, "RGBA") != pygame.image.tostring(
        walking, "RGBA"
    )




def test_held_equipment_sprites_cover_weapons_and_tools_with_pixel_art():
    from pixel_assets import make_sprite

    item_ids = (
        "sword", "king_blade", "spear", "axe", "hammer",
        "bow", "crossbow", "stone_weapon",
        "pickaxe", "hatchet", "shovel", "rake",
    )
    sprites = [make_sprite(f"held_{item_id}") for item_id in item_ids]

    assert all(sprite.get_size() == (16, 16) for sprite in sprites)
    assert all(sprite.get_bounding_rect().width > 0 for sprite in sprites)
    assert pygame.image.tostring(sprites[0], "RGBA") != pygame.image.tostring(
        sprites[5], "RGBA"
    )
    assert pygame.image.tostring(sprites[8], "RGBA") != pygame.image.tostring(
        sprites[10], "RGBA"
    )


def test_automatic_melee_and_ranged_attacks_start_matching_animations():
    melee = _aim_input_game(_aim_test_state("sword", [
        {"x": 2, "y": 1, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ]))
    melee.update_auto_attack(now=1.0)

    assert melee.action_animation["kind"] == "melee"
    assert melee.action_animation["item_id"] == "sword"
    assert melee.facing_angle == 315.0

    ranged = _aim_input_game(_aim_test_state("bow", [
        {"x": 4, "y": 2, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ]))
    ranged.update_auto_attack(now=1.0)

    assert ranged.action_animation["kind"] == "shoot"
    assert ranged.action_animation["item_id"] == "bow"
    assert ranged.facing_angle == 0.0


def test_tool_direction_starts_a_tool_swing_and_faces_the_target():
    state = _aim_test_state("sword", [])
    state["me"]["tool"] = "pickaxe"
    game = _aim_input_game(state)
    game.pending_action = "tool"

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_l, unicode="l", mod=0,
    ))

    assert game.net.commands == [{"t": "tool", "dx": 1, "dy": 0}]
    assert game.action_animation["kind"] == "tool"
    assert game.action_animation["item_id"] == "pickaxe"
    assert game.facing_angle == 0.0


def test_player_feedback_draws_equipment_and_expires_action_animation():
    game = object.__new__(PixelGame)
    game.sprites = {}
    game._held_sprite_cache = {}
    game.facing_angle = 90.0
    game.action_animation = {
        "kind": "tool", "item_id": "pickaxe", "angle": 90.0,
        "started_at": 1.0, "duration": 0.32,
    }
    surface = pygame.Surface((80, 80), pygame.SRCALPHA)

    game._draw_player_feedback(
        surface, {"weapon": "sword", "tool": "pickaxe"},
        20, 20, now=1.10,
    )
    assert surface.get_bounding_rect().width > 0

    game._draw_player_feedback(
        surface, {"weapon": "sword", "tool": "pickaxe"},
        20, 20, now=1.50,
    )
    assert game.action_animation is None



def test_auto_attack_repeats_after_server_ack_and_keeps_the_locked_target():
    state = _aim_test_state("sword", [
        {"id": "enemy:g:TargetA:2:1", "x": 2, "y": 1,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
        {"id": "enemy:g:TargetB:4:2", "x": 4, "y": 2,
         "ch": "g", "name": "TargetB", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)

    assert game._start_auto_attack(now=10.0) is True
    assert game.net.commands[0]["angle"] == 315.0
    assert game.auto_attack["target_id"] == "enemy:g:TargetA:2:1"

    # No second command before the server cooldown window.
    game.auto_attack["pending_req_id"] = None  # simulate server ACK
    game.update_auto_attack(now=10.49)
    assert len(game.net.commands) == 1

    # The lock survives a moving target and adjusts the angle, but never
    # jumps to the nearer/other hostile.
    moved_state = {
        **state,
        "entities": [
            {**state["entities"][0], "x": 2, "y": 2, "hp": 5},
            state["entities"][1],
        ],
    }
    game.state = moved_state
    game._targeting_source = None
    game.update_auto_attack(now=10.51)
    assert len(game.net.commands) == 2
    assert game.net.commands[-1]["angle"] == 0.0
    assert game.auto_attack["target_id"] == "enemy:g:TargetA:2:1"


def test_auto_attack_stops_when_locked_target_dies_or_disappears():
    state = _aim_test_state("sword", [
        {"id": "enemy:g:TargetA:2:1", "x": 2, "y": 1,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)
    assert game._start_auto_attack(now=20.0) is True
    game.auto_attack["pending_req_id"] = None

    game.state = {**state, "entities": []}
    game._targeting_source = None
    game.update_auto_attack(now=20.6)

    assert game.auto_attack is None
    assert len(game.net.commands) == 1


def test_auto_attack_never_switches_to_another_enemy_when_locked_target_is_blocked():
    state = _aim_test_state("bow", [
        {"id": "enemy:g:TargetA:4:2", "x": 4, "y": 2,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
        {"id": "enemy:g:TargetB:6:2", "x": 6, "y": 2,
         "ch": "g", "name": "TargetB", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)
    assert game._start_auto_attack(now=30.0) is True
    game.auto_attack["pending_req_id"] = None

    rows = list(state["view"]["rows"])
    row = list(rows[2])
    row[3] = "b"  # Tree blocks the locked target and everything behind it.
    rows[2] = "".join(row)
    game.state = {**state, "view": {**state["view"], "rows": rows}}
    game._targeting_source = None
    game.update_auto_attack(now=30.6)

    assert game.auto_attack is None
    assert len(game.net.commands) == 1


def test_plain_f_does_not_toggle_auto_combat_and_movement_does_not_cancel_it():
    state = _aim_test_state("sword", [
        {"id": "enemy:g:TargetA:2:1", "x": 2, "y": 1,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_f, unicode="f", mod=0,
    ))
    assert game.auto_attack is None
    assert game.net.commands == []

    game.update_auto_attack(now=50.0)
    assert game.auto_attack is not None

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_f, unicode="f", mod=0,
    ))
    assert game.auto_attack is not None

    game._start_held_movement(pygame.K_l, (1, 0))
    assert game.auto_attack is not None


def test_auto_attack_waits_for_ack_and_respects_server_cooldown_response():
    state = _aim_test_state("sword", [
        {"id": "enemy:g:TargetA:2:1", "x": 2, "y": 1,
         "ch": "g", "name": "TargetA", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)
    assert game._start_auto_attack(now=40.0) is True
    original_count = len(game.net.commands)
    pending = game.auto_attack["pending_req_id"]

    game.update_auto_attack(now=41.0)
    assert len(game.net.commands) == original_count

    suppressed = game._handle_auto_attack_error({
        "req_id": pending, "code": "cooldown", "retry_after": 0.2,
        "text": "cooldown",
    })
    assert suppressed is True
    assert game.auto_attack["pending_req_id"] is None
    assert game.auto_attack["next_attack_at"] >= time.monotonic() + 0.19


def test_camera_eases_world_scroll_for_single_tile_movement():
    game = object.__new__(PixelGame)
    tile = 28
    map_w, map_h = 40 * tile, 24 * tile

    start_x, start_y = game._camera_position(10, 10, map_w, map_h, now=1.0)
    target_x = (11 + 0.5) * tile - map_w / 2
    target_y = (10 + 0.5) * tile - map_h / 2

    mid_x, mid_y = game._camera_position(11, 10, map_w, map_h, now=1.05)
    later_x, later_y = game._camera_position(11, 10, map_w, map_h, now=1.15)

    assert start_x < mid_x < later_x < target_x
    assert mid_y == later_y == start_y == target_y


def test_camera_snaps_after_large_discontinuity_and_resets_on_viewport_resize():
    game = object.__new__(PixelGame)
    tile = 28
    map_w, map_h = 40 * tile, 24 * tile

    game._camera_position(10, 10, map_w, map_h, now=1.0)
    teleported_x, teleported_y = game._camera_position(
        20, 10, map_w, map_h, now=1.05,
    )
    expected_x = (20 + 0.5) * tile - map_w / 2
    expected_y = (10 + 0.5) * tile - map_h / 2
    assert (teleported_x, teleported_y) == (expected_x, expected_y)

    resized_x, resized_y = game._camera_position(
        20, 10, map_w - tile, map_h, now=1.10,
    )
    assert resized_x == (20 + 0.5) * tile - (map_w - tile) / 2
    assert resized_y == expected_y



def test_camera_clamps_smoothly_at_world_edges():
    game = object.__new__(PixelGame)
    tile = 28
    map_w, map_h = 20 * tile, 12 * tile
    world_w, world_h = 60, 40

    # Start near the boundary without crossing the intentional camera snap threshold.
    game._camera_position(
        11, 7, map_w, map_h, now=1.0,
        world_w=world_w, world_h=world_h,
    )
    near_edge_x, near_edge_y = game._camera_position(
        0, 0, map_w, map_h, now=1.1,
        world_w=world_w, world_h=world_h,
    )
    assert near_edge_x > 0
    assert near_edge_y > 0

    # After enough time, camera reaches the boundary but never crosses it.
    edge_x, edge_y = game._camera_position(
        0, 0, map_w, map_h, now=3.0,
        world_w=world_w, world_h=world_h,
    )
    assert abs(edge_x) < 0.01
    assert abs(edge_y) < 0.01

    # Moving along the boundary moves the player within the viewport;
    # the camera remains clamped and does not expose out-of-world space.
    still_x, still_y = game._camera_position(
        1, 1, map_w, map_h, now=3.2,
        world_w=world_w, world_h=world_h,
    )
    assert 0.0 <= still_x <= edge_x
    assert 0.0 <= still_y <= edge_y
    assert still_x < 0.01
    assert still_y < 0.01


def test_camera_centers_levels_smaller_than_viewport():
    game = object.__new__(PixelGame)
    tile = 28
    map_w, map_h = 40 * tile, 24 * tile
    world_w, world_h = 12, 8

    camera_x, camera_y = game._camera_position(
        5, 4, map_w, map_h, now=1.0,
        world_w=world_w, world_h=world_h,
    )

    assert camera_x == (world_w * tile - map_w) / 2
    assert camera_y == (world_h * tile - map_h) / 2



def test_draw_map_keeps_centered_viewport_when_server_view_shrinks_at_edges():
    game = object.__new__(PixelGame)
    game.viewport_tiles_w = 45
    game.viewport_tiles_h = 19
    tile_surface = pygame.Surface((28, 28))
    game._sprite = lambda *args, **kwargs: tile_surface
    game._movement_frame = lambda *args, **kwargs: 0
    game._draw_entity_health_bars = lambda *args, **kwargs: None
    game._draw_world_overlays = lambda *args, **kwargs: None

    def state(y0, row_count, player_y):
        return {
            "level": {"w": 80, "h": 40, "structures": []},
            "view": {
                "x0": 0,
                "y0": y0,
                "rows": ["a" * 45 for _ in range(row_count)],
            },
            "me": {"x": 20, "y": player_y},
            "entities": [],
            "players": [],
            "crops": [],
            "day": {"phase": "day"},
        }

    surface = pygame.Surface((1280, 720))
    full_view_bottom = game.draw_map(surface, state(8, 19, 12))
    clipped_view_bottom = game.draw_map(surface, state(0, 10, 4))

    expected_bottom = (720 - 19 * TILE_SIZE) // 2 + 19 * TILE_SIZE
    assert full_view_bottom == expected_bottom
    assert clipped_view_bottom == expected_bottom




def test_terrain_tiles_have_coherent_variants_and_animated_water():
    from pixel_assets import make_sprite

    grass = [
        pygame.image.tostring(make_sprite("grass", variant=index), "RGBA")
        for index in range(4)
    ]
    assert len(set(grass)) == 4

    water_still = make_sprite("water", frame=0, variant=0)
    water_ripple = make_sprite("water", frame=1, variant=0)
    assert pygame.image.tostring(water_still, "RGBA") != pygame.image.tostring(
        water_ripple, "RGBA"
    )
    assert all(sprite.get_size() == (16, 16) for sprite in (
        make_sprite("grass", variant=0),
        make_sprite("tree", variant=1),
        make_sprite("rock", variant=2),
        water_still,
        water_ripple,
    ))


def test_pixel_game_sprite_cache_keeps_terrain_variants_separate():
    game = object.__new__(PixelGame)
    game.sprites = {}

    meadow_a = game._sprite("grass", variant=0)
    meadow_b = game._sprite("grass", variant=1)

    assert meadow_a is not meadow_b
    assert pygame.image.tostring(meadow_a, "RGBA") != pygame.image.tostring(
        meadow_b, "RGBA"
    )
    assert len(game.sprites) == 2



def test_cave_and_dungeon_surfaces_are_stone_not_grass():
    from pixel_assets import make_sprite

    sprites = [
        make_sprite("cave_floor", variant=0),
        make_sprite("dungeon_floor", variant=1),
        make_sprite("mountain_rock_15", variant=2),
        make_sprite("dungeon_wall_15", variant=3),
    ]
    assert all(sprite.get_size() == (16, 16) for sprite in sprites)

    for sprite in sprites:
        red, green, blue, _alpha = sprite.get_at((0, 0))
        # These surfaces must never inherit the grassy green underlay.
        assert not (green > red * 1.15 and green > blue * 1.12)

    assert pygame.image.tostring(sprites[0], "RGBA") != pygame.image.tostring(
        sprites[1], "RGBA"
    )
    assert pygame.image.tostring(sprites[2], "RGBA") != pygame.image.tostring(
        sprites[3], "RGBA"
    )


def test_connected_rock_walls_and_house_walls_have_directional_variants():
    from pixel_assets import make_sprite

    mountain_open = make_sprite("mountain_rock_0", variant=1)
    mountain_connected = make_sprite("mountain_rock_15", variant=1)
    cave_open = make_sprite("dungeon_wall_0", variant=1)
    cave_connected = make_sprite("dungeon_wall_15", variant=1)
    assert pygame.image.tostring(mountain_open, "RGBA") != pygame.image.tostring(
        mountain_connected, "RGBA"
    )
    assert pygame.image.tostring(cave_open, "RGBA") != pygame.image.tostring(
        cave_connected, "RGBA"
    )

    horizontal = make_sprite("house_wall_10", variant=0)
    vertical = make_sprite("house_wall_5", variant=0)
    corner = make_sprite("house_wall_6", variant=0)
    assert len({
        pygame.image.tostring(sprite, "RGBA")
        for sprite in (horizontal, vertical, corner)
    }) == 3

    doors = [
        pygame.image.tostring(make_sprite(f"house_door_{side}"), "RGBA")
        for side in ("n", "e", "s", "w")
    ]
    assert len(set(doors)) == 4


def _render_map_tile_keys(state):
    game = object.__new__(PixelGame)
    rendered_keys = []
    tile = pygame.Surface((28, 28))

    def sprite(key, frame=0, variant=0):
        rendered_keys.append(key)
        return tile

    game._sprite = sprite
    game._camera_position = lambda *args, **kwargs: (0.0, 0.0)
    game._movement_frame = lambda *args, **kwargs: 0
    game._draw_entity_health_bars = lambda *args, **kwargs: None
    game._draw_world_overlays = lambda *args, **kwargs: None
    surface = pygame.Surface((256, 192))
    game.draw_map(surface, state)
    return rendered_keys


def test_draw_map_selects_real_cave_floor_and_connected_dungeon_walls():
    state = {
        "level": {"w": 3, "h": 3, "dungeon": True, "structures": []},
        "view": {"x0": 0, "y0": 0, "rows": ["ccc", "cdc", "ccc"]},
        "me": {"x": 1, "y": 1},
        "entities": [], "players": [], "crops": [],
        "day": {"phase": "day"},
    }

    keys = _render_map_tile_keys(state)

    assert "dungeon_floor" in keys
    assert any(key.startswith("dungeon_wall_") for key in keys)
    assert "grass" not in keys
    assert "rock" not in keys
    assert "cave" not in keys


def test_draw_map_builds_house_walls_and_places_door_on_exterior_side():
    state = {
        "level": {"w": 4, "h": 3, "dungeon": False, "structures": []},
        # HOUSE=f, FLOOR=i, DOOR=g. Interior floor north of the door means
        # the doorway opens to the south edge of its wall tile.
        "view": {"x0": 0, "y0": 0, "rows": ["ffff", "fiif", "fgff"]},
        "me": {"x": 1, "y": 1},
        "entities": [], "players": [], "crops": [],
        "day": {"phase": "day"},
    }

    keys = _render_map_tile_keys(state)

    assert "house_door_s" in keys
    assert any(key.startswith("house_wall_") for key in keys)
    assert "house" not in keys
    assert "door" not in keys



def test_draw_map_replaces_grass_backed_mountain_rocks_with_connected_cliffs():
    state = {
        "level": {"w": 3, "h": 3, "dungeon": False, "structures": []},
        "view": {"x0": 0, "y0": 0, "rows": ["ccc", "cdc", "ccc"]},
        "me": {"x": 1, "y": 1},
        "entities": [], "players": [], "crops": [],
        "day": {"phase": "day"},
    }

    keys = _render_map_tile_keys(state)

    assert "cave_floor" in keys
    assert any(key.startswith("mountain_rock_") for key in keys)
    assert "grass" not in keys
    assert "rock" not in keys



def test_forest_ground_and_tree_species_have_distinct_pixel_art():
    from pixel_assets import make_sprite

    meadow = make_sprite("grass", variant=0)
    forest_floor = make_sprite("forest_floor", variant=0)
    trees = [make_sprite("tree", variant=index) for index in range(4)]

    assert meadow.get_size() == forest_floor.get_size() == (16, 16)
    assert pygame.image.tostring(meadow, "RGBA") != pygame.image.tostring(
        forest_floor, "RGBA"
    )
    assert len({
        pygame.image.tostring(tree, "RGBA") for tree in trees
    }) == 4
    assert all(tree.get_bounding_rect().width > 0 for tree in trees)


def test_connected_trails_and_fences_have_directional_shapes():
    from pixel_assets import make_sprite

    path_caps = make_sprite("path_0", variant=1)
    path_vertical = make_sprite("path_5", variant=1)
    path_horizontal = make_sprite("path_10", variant=1)
    path_cross = make_sprite("path_15", variant=1)
    assert len({
        pygame.image.tostring(sprite, "RGBA")
        for sprite in (path_caps, path_vertical, path_horizontal, path_cross)
    }) == 4

    fence_vertical = make_sprite("fence_5", variant=0)
    fence_horizontal = make_sprite("fence_10", variant=0)
    gate_horizontal = make_sprite("fence_gate_10", variant=0)
    assert len({
        pygame.image.tostring(sprite, "RGBA")
        for sprite in (fence_vertical, fence_horizontal, gate_horizontal)
    }) == 3


def test_draw_map_uses_forest_floor_and_connects_road_segments():
    state = {
        "level": {"w": 3, "h": 3, "dungeon": False, "structures": []},
        # b=tree, a=grass, h=road; the central meadow tile is enclosed by trees.
        "view": {"x0": 0, "y0": 0, "rows": ["bbb", "bab", "hhh"]},
        "me": {"x": 1, "y": 1},
        "entities": [], "players": [], "crops": [],
        "day": {"phase": "day"},
    }

    keys = _render_map_tile_keys(state)

    assert "forest_floor" in keys
    assert "path_10" in keys
    assert "road" not in keys


def test_draw_map_connects_fence_segments_and_animates_campfire_only():
    state = {
        "level": {"w": 3, "h": 2, "dungeon": False, "structures": [
            {"type": "campfire", "x": 1, "y": 1},
            {"type": "workbench", "x": 2, "y": 1},
        ]},
        "view": {"x0": 0, "y0": 0, "rows": ["nnn", "aaa"]},
        "me": {"x": 1, "y": 1},
        "entities": [], "players": [], "crops": [],
        "day": {"phase": "day"},
    }

    keys = _render_map_tile_keys(state)

    assert "fence_10" in keys
    assert "fence" not in keys
    from pixel_assets import make_sprite
    assert pygame.image.tostring(
        make_sprite("campfire", frame=0), "RGBA"
    ) != pygame.image.tostring(make_sprite("campfire", frame=1), "RGBA")
    assert pygame.image.tostring(
        make_sprite("workbench"), "RGBA"
    ) != pygame.image.tostring(make_sprite("forge"), "RGBA")



def _inventory_test_ui(inventory):
    ui = object.__new__(PixelUI)
    ui.game = SimpleNamespace(state={"me": {
        "inventory": inventory,
        "gold": 0,
        "weapon": "sword",
        "tool": "pickaxe",
    }})
    ui.stack = [{
        "kind": "inventory",
        "inventory_category": "all",
        "cursor": 0,
        "scroll": 0,
    }]
    return ui


def test_backpack_categories_separate_weapons_tools_food_materials_and_ammo():
    ui = _inventory_test_ui([
        ["sword", 1],
        ["pickaxe", 1],
        ["meat", 3],
        ["potion", 2],
        ["wood", 12],
        ["wheat_seed", 4],
        ["arrow", 8],
        ["bolt", 5],
        ["stone", 6],
        ["bread", 1],
    ])

    expected = {
        "weapon": {"sword"},
        "tool": {"pickaxe"},
        "food": {"meat", "potion", "bread"},
        "material": {"wood", "wheat_seed"},
        "ammo": {"arrow", "bolt", "stone"},
        "all": {
            "sword", "pickaxe", "meat", "potion", "wood",
            "wheat_seed", "arrow", "bolt", "stone", "bread",
        },
    }
    for category, item_ids in expected.items():
        assert {
            item_id for item_id, _amount in ui._inventory_items(category)
        } == item_ids

    tabs = {category: count for category, _label, count in ui._inventory_tabs()}
    assert tabs == {
        "all": 10,
        "weapon": 1,
        "tool": 1,
        "food": 3,
        "material": 2,
        "ammo": 3,
    }


def test_backpack_category_switching_uses_only_h_and_l():
    ui = _inventory_test_ui([
        ["sword", 1], ["pickaxe", 1], ["meat", 1],
        ["wood", 2], ["arrow", 5],
    ])

    def press(key, char=""):
        event = SimpleNamespace(type=pygame.KEYDOWN, key=key, unicode=char)
        assert ui.handle_key(event)

    press(pygame.K_RIGHT)
    assert ui.modal["inventory_category"] == "all"
    press(pygame.K_LEFT)
    assert ui.modal["inventory_category"] == "all"

    press(pygame.K_l, "l")
    assert ui.modal["inventory_category"] == "weapon"

    press(pygame.K_h, "р")
    assert ui.modal["inventory_category"] == "all"


def test_backpack_keyboard_categories_and_filtered_selection_stay_in_sync():
    sent = []
    ui = _inventory_test_ui([
        ["sword", 1], ["potion", 2], ["arrow", 6],
    ])
    ui.game.send_action = lambda command, **payload: sent.append((command, payload))

    for _ in range(3):
        ui.handle_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=pygame.K_l, unicode="l", mod=0,
        ))
    assert ui.modal["inventory_category"] == "food"

    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0,
    ))
    assert sent == [("use", {"item": "potion"})]


def test_backpack_shows_miscellaneous_tab_only_when_needed(monkeypatch):
    import pixel_ui

    monkeypatch.setitem(
        pixel_ui.ITEMS, "amulet", {"name": "Амулет", "kind": "trinket"},
    )
    ui = _inventory_test_ui([["amulet", 1], ["sword", 1]])

    tabs = {category for category, _label, _count in ui._inventory_tabs()}
    assert "other" in tabs
    assert ui._inventory_items("other") == [("amulet", 1)]

    normal_ui = _inventory_test_ui([["sword", 1]])
    assert "other" not in {
        category for category, _label, _count in normal_ui._inventory_tabs()
    }



def _fog_render_game():
    game = object.__new__(PixelGame)
    game.viewport_tiles_w = 5
    game.viewport_tiles_h = 1
    tile = pygame.Surface((28, 28))
    tile.fill((120, 140, 160))
    game._sprite = lambda *args, **kwargs: tile
    game._movement_frame = lambda *args, **kwargs: 0
    game._draw_entity_health_bars = lambda *args, **kwargs: None
    game._draw_world_overlays = lambda *args, **kwargs: None
    game._draw_player_feedback = lambda *args, **kwargs: None
    return game


def _fog_state(*, level_name="Field", x0=0, player_x=1, rows=("aaaa",)):
    return {
        "level": {
            "name": level_name, "depth": 0, "w": 10, "h": 1,
            "structures": [],
        },
        "view": {"x0": x0, "y0": 0, "rows": list(rows)},
        "me": {"x": player_x, "y": 0},
        "entities": [],
        "players": [],
        "crops": [],
        "day": {"phase": "day"},
    }


def test_draw_map_remembers_explored_tiles_outside_the_current_server_view():
    game = _fog_render_game()
    surface = pygame.Surface((5 * 28, 40))

    # At x=6 the server sends the five-cell window x=4..8.
    game.draw_map(
        surface,
        _fog_state(x0=4, player_x=6, rows=("aaaaa",)),
    )
    assert (4, 0) in game.seen
    explored_pixel = surface.get_at((10, 22))[:3]
    assert explored_pixel == (120, 140, 160)

    # At x=1 the server window shrinks against the left edge to x=0..3.
    # The previously explored x=4 tile is outside view.rows, but still inside
    # the Pygame viewport and must be shown as dimmed memory.
    game.draw_map(
        surface,
        _fog_state(x0=0, player_x=1, rows=("aaaa",)),
    )
    remembered_pixel = surface.get_at((4 * 28 + 10, 22))[:3]

    assert remembered_pixel != (120, 140, 160)
    assert remembered_pixel != (35, 51, 40)
    assert all(after < before for after, before in zip(
        remembered_pixel, (120, 140, 160)
    ))


def test_draw_map_clears_exploration_memory_when_level_changes():
    game = _fog_render_game()
    surface = pygame.Surface((5 * 28, 40))

    game.draw_map(
        surface,
        _fog_state(x0=4, player_x=6, rows=("aaaaa",)),
    )
    assert (4, 0) in game.seen

    game.draw_map(
        surface,
        _fog_state(level_name="Cave", x0=0, player_x=1, rows=("aaaa",)),
    )

    assert (4, 0) not in game.seen
    assert surface.get_at((4 * 28 + 10, 22))[:3] == (35, 51, 40)


def test_draw_map_leaves_never_seen_tiles_as_map_background():
    game = _fog_render_game()
    surface = pygame.Surface((5 * 28, 40))

    game.draw_map(
        surface,
        _fog_state(x0=0, player_x=0, rows=("a  ",)),
    )

    assert surface.get_at((28 + 10, 22))[:3] == (35, 51, 40)
    assert (1, 0) not in game.seen


def test_crop_sprite_key_selects_three_growth_stages():
    assert PixelGame._crop_sprite_key({
        "growth": 0, "limit": 90, "ready": False,
    }) == "crop_young"
    assert PixelGame._crop_sprite_key({
        "growth": 44, "limit": 90, "ready": False,
    }) == "crop_young"
    assert PixelGame._crop_sprite_key({
        "growth": 45, "limit": 90, "ready": False,
    }) == "crop_growing"
    assert PixelGame._crop_sprite_key({
        "growth": 90, "limit": 90, "ready": True,
    }) == "crop_mature"


def test_crop_growth_stages_use_three_distinct_pixel_art_sprites():
    from pixel_assets import make_sprite

    sprites = [
        pygame.image.tostring(make_sprite(name), "RGBA")
        for name in ("crop_young", "crop_growing", "crop_mature")
    ]

    assert len(set(sprites)) == 3


def test_event_journal_uses_semantic_colors_and_sound_categories():
    combat = "[БОЙ] Гоблин ударил тебя: -3"
    loot = "Добыча: найдено 5 дерева"
    quest = "Задание выполнено"

    assert PixelGame._log_color(combat) != PixelGame._log_color(loot)
    assert PixelGame._log_color(loot) != PixelGame._log_color(quest)
    assert PixelGame._sound_kind_for_log(combat) == "combat"
    assert PixelGame._sound_kind_for_log(loot) == "loot"
    assert PixelGame._sound_kind_for_log(quest) == "quest"


def test_place_name_prefers_server_value_and_falls_back_to_biome_or_depth():
    assert PixelGame._place_name({
        "level": {"name": "Мир", "place_name": "Деревня 2", "biome": 1},
    }) == "Деревня 2"
    assert PixelGame._place_name({
        "level": {"name": "Мир", "biome": 1},
    }) == "Лес · Мир"
    assert PixelGame._place_name({
        "level": {"name": "Пещера", "depth": 2, "dungeon": True},
    }) == "Пещера · глубина 2"


def test_pong_records_round_trip_latency():
    game = object.__new__(PixelGame)
    game._ping_sent_at = 10.0

    assert game._accept_pong(now=10.042) == 42
    assert game.ping_ms == 42
    assert game._ping_sent_at is None
    assert game._accept_pong(now=10.100) is None


def test_player_health_bar_draws_a_compact_ratio_indicator():
    surface = pygame.Surface((40, 40), pygame.SRCALPHA)

    PixelGame._draw_player_health_bar(
        surface, 0, 0, {"hp": 50, "maxhp": 100},
    )

    assert surface.get_at((6, 2))[:3] == (220, 166, 70)
    assert surface.get_at((18, 2))[:3] != (220, 166, 70)


def test_targeting_state_does_not_treat_remembered_tiles_as_visible():
    game = object.__new__(PixelGame)
    state = {
        "level": {"w": 3, "h": 1},
        "view": {"x0": 0, "y0": 0, "rows": ["aB "]},
        "me": {"x": 0, "y": 0, "weapon": "sword"},
        "entities": [],
    }

    targeting = game._build_targeting_state(state)

    assert targeting["current"].visible == {(0, 0)}


def test_pixel_ui_side_panels_switch_between_stats_and_quests():
    game = SimpleNamespace(
        state={"me": {}}, name="Tester",
        sound_enabled=True, fullscreen=False, closed=False,
    )
    ui = PixelUI(game)

    assert ui.toggle_side_panel() == "stats"
    assert ui.toggle_side_panel("quests") == "quests"
    assert ui.toggle_side_panel("quests") is None


def test_pause_menu_supports_keyboard_close_and_sound_toggle(monkeypatch):
    game = SimpleNamespace(
        state={"me": {}}, name="Tester",
        sound_enabled=True, fullscreen=False, closed=False,
    )
    game._toggle_sound = lambda: setattr(
        game, "sound_enabled", not game.sound_enabled,
    ) or game.sound_enabled
    ui = PixelUI(game)
    ui.notify = lambda _message: None

    ui.open_pause()
    assert ui.modal["kind"] == "pause"

    assert "controls" in [action for _label, action in ui._pause_items()]
    ui._pause_action("controls")
    assert ui.modal["kind"] == "controls"
    assert [modal["kind"] for modal in ui.stack] == ["pause", "controls"]

    event = SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_k, unicode="k", mod=0,
    )
    assert ui.handle_key(event) is True
    assert ui.modal["scroll"] == 1

    event = SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0,
    )
    assert ui.handle_key(event) is True
    assert ui.modal["kind"] == "pause"

    ui._pause_action("sound")
    assert game.sound_enabled is False
    assert ui.handle_key(event) is True
    assert ui.modal is None


def test_pause_menu_fits_all_five_actions_above_the_footer_in_compact_window():
    ui = PixelUI(SimpleNamespace(sound_enabled=True, fullscreen=False))
    button_rects = []
    footer_rows = []
    ui._draw_control = lambda _surface, _label, rect, **_kwargs: button_rects.append(rect)
    ui._draw_line = lambda _surface, label, _x, y, **_kwargs: footer_rows.append((label, y))

    ui._draw_pause(None, {"cursor": 0}, 20, 30, 420, 244)

    note_y = next(
        y for label, y in footer_rows
        if label.startswith("Управление и время мира")
    )
    assert len(button_rects) == 5
    assert button_rects[-1].bottom <= note_y



def test_shift_f_restores_manual_aim_without_a_target():
    game = _aim_input_game(_aim_test_state("bow", []))
    game.last_angle = 123.0

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_f, unicode="f",
        mod=pygame.KMOD_SHIFT,
    ))

    assert game.aim_angle == 123.0
    assert game.auto_attack is None
    assert game.net.commands == []


def test_shift_f_can_rotate_and_fire_manually():
    state = _aim_test_state("bow", [
        {"x": 4, "y": 2, "ch": "g", "kind": "enemy",
         "att": "hostile", "hp": 8},
    ])
    game = _aim_input_game(state)

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_f, unicode="f",
        mod=pygame.KMOD_SHIFT,
    ))
    assert game.aim_angle == 0.0

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_l, unicode="l", mod=0,
    ))
    assert game.aim_angle == 15.0

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_RETURN, unicode="",
        mod=0,
    ))
    assert game.aim_angle is None
    assert game.net.commands == [{"t": "attack", "angle": 15.0}]


def test_draw_keeps_keyboard_ui_after_map_and_hud():
    game = object.__new__(PixelGame)
    game.screen = pygame.Surface((320, 240))
    game.state = {"players": []}
    game.welcome = {"version": 3}
    game.chat = None
    game.pending_action = None
    game.aim_angle = None
    events = []
    game.draw_map = lambda _surface, _state: events.append("map") or 100
    game.draw_hud = lambda *_args: events.append("hud")
    game.ui = SimpleNamespace(
        draw=lambda _surface: events.append("ui"),
    )

    game.draw()

    assert events == ["map", "hud", "ui"]


def test_remote_player_renderer_uses_equipment_and_dead_sprite():
    game = _fog_render_game()
    surface = pygame.Surface((5 * 28, 40))
    sprites = []
    equipment = []
    tile = pygame.Surface((28, 28))
    game._sprite = lambda key, *args, **kwargs: sprites.append(key) or tile
    game._draw_held_equipment = (
        lambda _surface, _x, _y, item, angle: equipment.append((item, angle))
    )
    state = _fog_state(rows=("aaaaa",))
    state["players"] = [{
        "id": 2, "x": 2, "y": 0, "hp": 5, "maxhp": 10,
        "weapon": "bow", "tool": "pickaxe", "facing_angle": 90.0,
    }]

    game.draw_map(surface, state)

    assert ("bow", 90.0) in equipment
    assert "player" in sprites
    assert "player_dead" not in sprites

    sprites.clear()
    equipment.clear()
    state["players"][0]["hp"] = 0
    game.draw_map(surface, state)

    assert "player_dead" in sprites
    assert equipment == []


def test_dead_player_sprite_is_distinct_from_living_player():
    from pixel_assets import make_sprite

    alive = pygame.image.tostring(make_sprite("player"), "RGBA")
    dead = pygame.image.tostring(make_sprite("player_dead"), "RGBA")

    assert alive != dead
    assert make_sprite("player_dead").get_size() == (16, 16)


def test_fullscreen_toggle_restores_the_previous_window_size(monkeypatch):
    class FakeScreen:
        def __init__(self, size):
            self.size = size

        def get_size(self):
            return self.size

    calls = []

    def fake_set_mode(size, flags):
        calls.append((size, flags))
        actual = (1600, 900) if flags & pygame.FULLSCREEN else size
        return FakeScreen(actual)

    monkeypatch.setattr(pygame.display, "set_mode", fake_set_mode)
    game = object.__new__(PixelGame)
    game.screen = FakeScreen((960, 720))
    game.fullscreen = False
    game.window_size = (1280, 820)
    game.resize_viewport = lambda *_args: None

    assert game.toggle_fullscreen() is True
    assert game.window_size == (960, 720)
    assert game.toggle_fullscreen() is False
    assert calls[-1] == ((960, 720), pygame.RESIZABLE)
    assert game.screen.get_size() == (960, 720)


@pytest.mark.parametrize("fullscreen", [False, True])
@pytest.mark.parametrize("replace_surface", [False, True])
def test_window_manager_resize_syncs_surface_without_recreating_mode(
    monkeypatch, fullscreen, replace_surface,
):
    class FakeScreen:
        def __init__(self, size):
            self.size = size

        def get_size(self):
            return self.size

    class DummyNetwork:
        def __init__(self):
            self.messages = []

        def send(self, **message):
            self.messages.append(message)

    original = FakeScreen((1280, 820))
    game = object.__new__(PixelGame)
    game.screen = original
    game.fullscreen = fullscreen
    game.window_size = original.get_size()
    game._last_display_size = original.get_size()
    game.net = DummyNetwork()

    if replace_surface:
        current_surface = FakeScreen((960, 540))
    else:
        # Mirrors SDL/Pygame: the display Surface object stays the same while
        # the underlying display dimensions change.
        original.size = (960, 540)
        current_surface = original

    monkeypatch.setattr(
        pygame.display, "get_surface", lambda: current_surface,
    )

    def forbidden_set_mode(*_args, **_kwargs):
        raise AssertionError("resize notifications must not recreate the display")

    monkeypatch.setattr(pygame.display, "set_mode", forbidden_set_mode)

    assert game._sync_display_size() is True
    assert game.screen is current_surface
    assert game._last_display_size == (960, 540)
    assert game.window_size == (
        (1280, 820) if fullscreen else (960, 540)
    )
    assert len(game.net.messages) == 1
    assert game.net.messages[0] == {
        "t": "resize",
        "half_w": (game.viewport_tiles_w - 1) // 2,
        "half_h": (game.viewport_tiles_h - 1) // 2,
    }

    # Duplicate SDL/legacy events for the same dimensions must not resend.
    assert game._sync_display_size() is False
    assert len(game.net.messages) == 1


def test_main_menu_resize_reuses_the_existing_display_surface(monkeypatch):
    class FakeScreen:
        def __init__(self, size):
            self.size = size

        def get_size(self):
            return self.size

    resized = FakeScreen((960, 540))
    menu = MainMenu("127.0.0.1", 7777, fullscreen=False)
    menu.screen = FakeScreen((1280, 820))
    monkeypatch.setattr(pygame.display, "get_surface", lambda: resized)

    def forbidden_set_mode(*_args, **_kwargs):
        raise AssertionError("the main menu must not recreate the display on resize")

    monkeypatch.setattr(pygame.display, "set_mode", forbidden_set_mode)
    menu._sync_display_surface()

    assert menu.screen is resized


@pytest.mark.parametrize(
    ("fullscreen", "expected_size", "expected_flags"),
    [
        (False, (1280, 820), pygame.RESIZABLE),
        (True, (0, 0), pygame.FULLSCREEN),
    ],
)
def test_main_menu_initialization_uses_the_requested_display_mode(
    monkeypatch, fullscreen, expected_size, expected_flags,
):
    pygame.font.init()
    display = pygame.Surface((1280, 820))
    calls = []
    monkeypatch.setattr(
        pygame.display, "set_mode",
        lambda size, flags: calls.append((size, flags)) or display,
    )
    monkeypatch.setattr(pygame.display, "set_caption", lambda *_args: None)
    monkeypatch.setattr(pygame.mouse, "set_visible", lambda *_args: None)

    menu = MainMenu("127.0.0.1", 7777, fullscreen=fullscreen)

    assert menu.initialize() is display
    assert calls == [(expected_size, expected_flags)]


def test_pixel_game_initialization_reuses_the_menu_display(monkeypatch):
    pygame.font.init()
    display = pygame.Surface((960, 540))
    resize_calls = []

    game = object.__new__(PixelGame)
    game.fullscreen = False
    game.window_size = (1280, 820)
    game.net = SimpleNamespace(send=lambda **message: resize_calls.append(message))
    game._setup_audio = lambda: None

    monkeypatch.setattr(pygame.display, "get_surface", lambda: display)
    monkeypatch.setattr(
        pygame.display, "set_mode",
        lambda *_args, **_kwargs: pytest.fail("game startup must reuse the menu display"),
    )
    monkeypatch.setattr(pygame.display, "set_caption", lambda *_args: None)
    monkeypatch.setattr(pygame.mouse, "set_visible", lambda *_args: None)
    monkeypatch.setattr(pygame.event, "set_blocked", lambda *_args: None)

    game.initialize(screen=display)

    assert game.screen is display
    assert game.window_size == (960, 540)
    assert game._last_display_size == (960, 540)
    assert resize_calls


def test_menu_to_game_transition_uses_one_display_and_one_event_loop(monkeypatch):
    import pixel_client

    pygame.font.init()
    display = pygame.Surface((1280, 820))
    set_mode_calls = []
    closed_networks = []
    created_games = []
    menu_draws = []
    batches = iter([
        [],
        [SimpleNamespace(
            type=pygame.KEYDOWN, key=pygame.K_RETURN, unicode="", mod=0,
        )],
        [SimpleNamespace(type=pygame.QUIT)],
    ])

    class FakeClock:
        def tick(self, _fps):
            return None

    class FakeGame:
        def __init__(self, host, port, name, *, fullscreen):
            self.host = host
            self.port = port
            self.name = name
            self.fullscreen = fullscreen
            self.closed = False
            self.initialized_screen = None
            self.net = SimpleNamespace(close=lambda: closed_networks.append(True))
            created_games.append(self)

        def initialize(self, *, screen):
            self.initialized_screen = screen

        def pump(self):
            return None

        def handle_event(self, event):
            if event.type == pygame.QUIT:
                self.closed = True

        def update(self):
            return None

        def draw(self):
            return None

    original_menu_draw = pixel_client.MainMenu.draw

    def track_menu_draw(menu, surface):
        menu_draws.append(surface)
        return original_menu_draw(menu, surface)

    monkeypatch.setattr(pygame, "init", lambda: None)
    monkeypatch.setattr(pygame, "quit", lambda: None)
    monkeypatch.setattr(
        pygame.display, "set_mode",
        lambda size, flags: set_mode_calls.append((size, flags)) or display,
    )
    monkeypatch.setattr(pygame.display, "get_surface", lambda: display)
    monkeypatch.setattr(pygame.display, "set_caption", lambda *_args: None)
    monkeypatch.setattr(pygame.display, "flip", lambda: None)
    monkeypatch.setattr(pygame.mouse, "set_visible", lambda *_args: None)
    monkeypatch.setattr(pygame.key, "start_text_input", lambda: None)
    monkeypatch.setattr(pygame.key, "stop_text_input", lambda: None)
    monkeypatch.setattr(pygame.event, "set_blocked", lambda *_args: None)
    monkeypatch.setattr(pygame.event, "get", lambda: next(batches))
    monkeypatch.setattr(pygame.time, "Clock", FakeClock)
    monkeypatch.setattr(pixel_client.MainMenu, "draw", track_menu_draw)
    monkeypatch.setattr(pixel_client, "PixelGame", FakeGame)

    pixel_client.run_client("127.0.0.1", 7777, name="Tester")

    assert set_mode_calls == [((1280, 820), pygame.RESIZABLE)]
    assert menu_draws == [display]
    assert len(created_games) == 1
    assert created_games[0].initialized_screen is display
    assert created_games[0].name == "Tester"
    assert closed_networks == [True]


def test_viewport_requests_enough_odd_tiles_to_cover_the_full_window():
    class DummyNetwork:
        def __init__(self):
            self.message = None

        def send(self, **message):
            self.message = message

    game = object.__new__(PixelGame)
    game.net = DummyNetwork()

    width, height = 1280, 430
    game.resize_viewport(width, height)

    def expected_tiles(pixels, max_half):
        max_tiles = max_half * 2 + 1
        count = min(max_tiles, max(11, (pixels + TILE_SIZE - 1) // TILE_SIZE))
        if count % 2 == 0:
            count = count + 1 if count < max_tiles else count - 1
        return count

    for width, height in ((1280, 430), (2560, 1440)):
        game.resize_viewport(width, height)
        expected_w = expected_tiles(width, 48)
        expected_h = expected_tiles(height, 40)
        assert game.viewport_tiles_w == expected_w
        assert game.viewport_tiles_h == expected_h
        assert game.net.message == {
            "t": "resize",
            "half_w": (expected_w - 1) // 2,
            "half_h": (expected_h - 1) // 2,
        }

    assert game.viewport_tiles_w == 93


class ClipRecordingSurface(pygame.Surface):
    def __init__(self, size):
        super().__init__(size)
        self.applied_clips = []

    def set_clip(self, rect=None):
        if rect is not None:
            self.applied_clips.append(pygame.Rect(rect))
        return super().set_clip(rect)


def test_draw_map_clip_covers_the_entire_window_for_overlay_hud():
    game = _fog_render_game()
    game.viewport_tiles_w = 5
    game.viewport_tiles_h = 5
    surface = ClipRecordingSurface((84, 84))

    game.draw_map(
        surface,
        _fog_state(x0=0, player_x=1, rows=("aaaaa",)),
    )

    assert surface.applied_clips
    assert surface.applied_clips[0] == surface.get_rect()



def test_targeting_preview_uses_remembered_tiles_outside_current_view():
    game = object.__new__(PixelGame)
    game._seen_tiles = {(2, 0): 4}
    state = {
        "level": {"w": 3, "h": 1},
        "view": {"x0": 0, "y0": 0, "rows": ["a"]},
        "me": {"x": 0, "y": 0, "weapon": "bow"},
        "entities": [],
    }

    targeting = game._build_targeting_state(state)

    assert targeting["current"].grid[0][2] == 4


def test_journal_keeps_eighty_entries_and_scrolls():
    game = object.__new__(PixelGame)
    game.logs = []
    game.sound_enabled = False
    game._audio_ready = False
    for index in range(100):
        game.add_log(f"Событие {index}")

    assert len(game.logs) == 80
    assert game.logs[0] == "Событие 20"

    ui = PixelUI(SimpleNamespace(state={"me": {}}, name="Tester"))
    ui.open_journal()
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_k, unicode="k", mod=0,
    ))
    assert ui.modal["scroll"] == 1
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_k, unicode="k", mod=0,
    ))
    assert ui.modal["scroll"] == 2
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_j, unicode="j", mod=0,
    ))
    assert ui.modal["scroll"] == 1
    ui.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0,
    ))
    assert ui.modal is None


@pytest.mark.parametrize("packet", [
    {"t": "log", "lines": ["Получено 3 золота."]},
    {"t": "info", "text": "Получено 3 золота."},
])
def test_gameplay_messages_are_journaled_without_toasts(packet):
    game = object.__new__(PixelGame)
    game.logs = []
    game.sound_enabled = False
    game._audio_ready = False
    notifications = []
    inbox = queue.Queue()
    inbox.put(packet)
    game.net = SimpleNamespace(inbox=inbox, last_ping=time.monotonic())
    game.ui = SimpleNamespace(
        notify=notifications.append,
        update_entity_index=lambda: None,
    )
    game.auto_attack = None
    game.closed = False

    game.pump()

    expected = (
        packet["lines"] if packet["t"] == "log" else [packet["text"]]
    )
    assert game.logs == expected
    assert notifications == []


def test_finished_npc_dialogue_is_added_to_journal_without_toast():
    journal = []
    game = SimpleNamespace(add_log=journal.append)
    ui = PixelUI(game)

    ui.on_message({"t": "dialog_end", "reason": "finished"})

    assert journal == ["Разговор завершён."]
    assert ui.toast == ""


def test_error_messages_keep_marker_and_get_warning_color():
    game = object.__new__(PixelGame)
    game.logs = []
    game.sound_enabled = False
    game._audio_ready = False
    notifications = []
    inbox = queue.Queue()
    inbox.put({"t": "error", "text": "Недостаточно ресурсов."})
    game.net = SimpleNamespace(inbox=inbox, last_ping=time.monotonic())
    game.ui = SimpleNamespace(
        notify=notifications.append,
        update_entity_index=lambda: None,
    )
    game.auto_attack = None
    game.closed = False

    game.pump()

    assert game.logs == ["! Недостаточно ресурсов."]
    assert notifications == ["! Недостаточно ресурсов."]
    assert PixelGame._log_color(game.logs[0]) == (235, 103, 89)


def test_work_events_and_attack_events_use_different_journal_colors():
    work = PixelGame._log_color("Ты срубаешь дерево.")
    attack = PixelGame._log_color("Ты бьёшь гоблина.")
    assert work == (133, 200, 119)
    assert attack == (241, 190, 91)
    assert PixelGame._log_bold("Ты срубаешь дерево.")
    assert not PixelGame._log_bold("Ты бьёшь гоблина.")


def test_o_opens_journal_without_conflicting_with_hjkl_movement():
    opened = []
    game = object.__new__(PixelGame)
    game.ui = SimpleNamespace(
        modal=None, side_panel=None,
        open_journal=lambda: opened.append(True),
    )
    game.chat = None
    game.auto_attack = None
    game.aim_angle = None
    game.pending_action = None
    game.closed = False

    event = SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_o, unicode="o", mod=0,
    )
    assert game._direction(event) is None

    game.handle_key(event)

    assert opened == [True]



def test_low_object_sprite_can_be_created():
    from pixel_assets import make_sprite

    sprite = make_sprite("low_object")

    assert sprite.get_size() == (16, 16)
    assert sprite.get_flags() & pygame.SRCALPHA


def test_city_furniture_sprites_can_be_created():
    from pixel_assets import make_sprite

    kinds = (
        "bed", "table", "chair", "hearth", "shelf", "counter", "plant",
        "wardrobe", "bookcase", "barrel", "crate", "bench", "rug", "mat",
        "well", "cart", "woodpile", "flower_bed", "lamp_post", "notice_board",
    )
    sprites = [make_sprite(kind) for kind in kinds]
    assert all(sprite.get_size() == (16, 16) for sprite in sprites)
    assert all(sprite.get_flags() & pygame.SRCALPHA for sprite in sprites)
    assert all(sprite.get_bounding_rect().width > 0 for sprite in sprites)
    assert len({
        pygame.image.tostring(sprite, "RGBA") for sprite in sprites
    }) == len(kinds)


def test_map_decoder_accepts_extended_region_tile_ids():
    state = {
        "level": {"region_id": "swamp"},
        "view": {
            "x0": 7, "y0": 9,
            "rows": [
                "pZ{[|" + chr(ord("A") + 27)
                + chr(ord("a") + 28) + chr(ord("A") + 28)
                + chr(ord("a") + 29) + chr(ord("A") + 29)
            ],
        },
    }

    _level, cells = PixelGame._map_data(state)

    assert cells == [
        (7, 9, 15, "visible"),
        (8, 9, 25, "remembered"),
        (9, 9, 26, "visible"),
        (10, 9, 26, "remembered"),
        (11, 9, 27, "visible"),
        (12, 9, 27, "remembered"),
        (13, 9, 28, "visible"),
        (14, 9, 28, "remembered"),
        (15, 9, 29, "visible"),
        (16, 9, 29, "remembered"),
    ]



def test_city_cats_have_eight_distinct_coat_sprites():
    from pixel_assets import entity_sprite_key, make_sprite

    keys = [
        entity_sprite_key({
            "ch": "m", "job": "city_pet", "coat_variant": coat,
        })
        for coat in range(8)
    ]
    assert len(set(keys)) == 8
    sprites = [make_sprite(key) for key in keys]
    assert all(sprite.get_size() == (16, 16) for sprite in sprites)
    assert len({
        pygame.image.tostring(sprite, "RGBA") for sprite in sprites
    }) == 8


def test_city_professions_resolve_to_distinct_pixel_sprites():
    from pixel_assets import entity_sprite_key, make_sprite

    professions = (
        "city_weapon_merchant", "city_armor_merchant",
        "city_food_merchant", "city_material_merchant",
        "city_tool_merchant", "city_general_merchant",
        "city_guard", "city_captain", "city_gate_guard",
        "city_clerk", "city_magistrate", "city_scribe",
        "city_blacksmith", "city_carpenter",
        "city_leatherworker", "city_alchemist",
    )
    sprites = set()
    for profession in professions:
        key = entity_sprite_key({"job": profession, "ch": "v"})
        assert key.startswith("npc_city_")
        make_sprite(key)
        sprites.add(key)

    assert len(sprites) == len(professions)



@pytest.mark.parametrize(
    ("category", "expected_actions"),
    [
        ("weapons", ("shop", "upgrade_weapon", "sell_meat")),
        ("armor", ("shop", "sell_meat")),
        ("food", ("shop", "buy_potion", "sell_meat")),
        ("materials", ("shop", "sell_meat")),
        ("tools", ("shop", "sell_meat")),
    ],
)
def test_city_trade_modal_only_offers_specialty_actions(category, expected_actions):
    assert tuple(
        action for action, _label in PixelUI._trade_options(
            {"shop_category": category}
        )
    ) == expected_actions



def test_city_fortification_tiles_have_dedicated_sprites():
    from pixel_assets import make_sprite

    keys = ("city_wall_15", "city_tower_15", "city_gate", "city_house_wall_15")
    sprites = [make_sprite(key) for key in keys]
    assert all(sprite.get_size() == (16, 16) for sprite in sprites)
    assert all(sprite.get_flags() & pygame.SRCALPHA for sprite in sprites)
    assert len({pygame.image.tostring(sprite, "RGBA") for sprite in sprites}) == len(keys)


def test_launch_scripts_keep_executable_permissions():
    for path in (
        REPO_ROOT / "server" / "server.py",
        REPO_ROOT / "client" / "pixel_client.py",
    ):
        assert path.stat().st_mode & 0o111 == 0o111
        assert path.read_text(encoding="utf-8").splitlines()[0] == (
            "#!/usr/bin/env python3"
        )



def test_quest_display_entries_keep_ordinary_and_story_quests_visible():
    entries = quest_display_entries({
        "quest": {
            "id": "rats", "text": "Убей 5 крыс",
            "progress": 3, "target": 5,
        },
        "story_quest": {
            "id": "lost_caravan", "stage": "find_trader",
            "text": "Поговорить с торговцем",
        },
    })

    assert [entry["title"] for entry in entries] == [
        "Активное задание", "Сюжетное задание",
    ]
    assert entries[0]["text"] == "Убей 5 крыс"
    assert entries[0]["progress"] == 3
    assert entries[0]["target"] == 5
    assert entries[1]["text"] == "Поговорить с торговцем"
    assert entries[1]["progress"] is None


def test_quest_display_entries_show_no_active_quest_message():
    assert quest_display_entries({}) == []



@pytest.mark.parametrize("content_width", [240, 320, 376, 520, 772])
def test_inventory_tabs_wrap_without_overlaps_or_text_overflow(content_width):
    pygame.font.init()
    font = pygame.font.Font(None, 20)
    tabs = [
        ("all", "Все", 12),
        ("weapon", "Оружие", 2),
        ("tool", "Инструменты", 3),
        ("food", "Еда", 4),
        ("material", "Материалы", 6),
        ("ammo", "Боеприпасы", 2),
        ("other", "Прочее", 1),
    ]

    layout, rows = inventory_tab_layout(
        tabs, left=24, top=80, width=content_width, font=font,
    )

    assert len(layout) == len(tabs)
    assert rows >= 1
    assert max(rect.bottom for _category, _label, rect in layout) == (
        80 + (rows - 1) * 38 + 32
    )
    for index, (_category, label, rect) in enumerate(layout):
        assert rect.left >= 24
        assert rect.right <= 24 + content_width
        assert font.size(fit_control_label(font, label, rect.width - 14))[0] <= (
            rect.width - 14
        )
        for _other_category, _other_label, other_rect in layout[index + 1:]:
            assert not rect.colliderect(other_rect)


@pytest.mark.parametrize(
    ("content_height", "tab_rows"),
    [(560, 1), (420, 2), (300, 3), (240, 3)],
)
def test_inventory_content_areas_do_not_overlap(
    content_height, tab_rows,
):
    layout = inventory_content_layout(
        top=100, height=content_height, tab_rows=tab_rows,
    )
    list_rect = pygame.Rect(
        20, layout["list_top"], 300, layout["list_height"],
    )
    detail_rect = pygame.Rect(
        20, layout["detail_top"], 300, layout["detail_height"],
    )

    assert layout["tabs_height"] == tab_rows * 32 + (tab_rows - 1) * 6
    assert list_rect.bottom + 10 <= detail_rect.top
    assert detail_rect.bottom == 100 + content_height
    if content_height >= 300:
        assert list_rect.height >= 50
        assert detail_rect.height > 0


@pytest.mark.parametrize("size", [(1024, 768), (620, 520), (460, 380)])
def test_inventory_draws_without_control_or_text_layout_errors(size):
    pygame.font.init()
    font = pygame.font.Font(None, 28)
    small_font = pygame.font.Font(None, 20)
    tiny_font = pygame.font.Font(None, 16)
    game = SimpleNamespace(
        state={"me": {
            "inventory": [
                ["sword", 1], ["pickaxe", 1], ["meat", 3],
                ["potion", 2], ["wood", 12], ["wheat_seed", 4],
                ["arrow", 8], ["bolt", 5], ["stone", 6], ["bread", 1],
            ],
            "weapon": "sword", "tool": "pickaxe",
        }},
        name="Tester", font=font, small_font=small_font, tiny_font=tiny_font,
    )
    ui = PixelUI(game)
    ui.open("inventory")
    surface = pygame.Surface(size)

    ui.draw(surface)

    assert ui.modal["kind"] == "inventory"
    assert 0 <= ui.modal["cursor"] < len(ui._inventory_items())



def test_inventory_description_wrapping_respects_pixel_width_and_line_budget():
    pygame.font.init()
    font = pygame.font.Font(None, 20)
    lines = pixel_ui.wrap_ui_text(
        font,
        "Длинное описание предмета должно аккуратно переноситься между строками.",
        max_width=115,
        max_lines=2,
    )

    assert 1 <= len(lines) <= 2
    assert all(font.size(line)[0] <= 115 for line in lines)
    assert lines[-1].endswith("…")


@pytest.mark.parametrize("size", [(1024, 768), (620, 520), (460, 380)])
def test_all_modal_screens_render_with_long_content_without_leaking_clips(size):
    pygame.font.init()
    font = pygame.font.Font(None, 28)
    small_font = pygame.font.Font(None, 20)
    tiny_font = pygame.font.Font(None, 16)
    long_text = (
        "Очень длинное описание состояния и доступных действий должно "
        "аккуратно помещаться внутри своей области интерфейса без наложения "
        "на соседние строки и нижние подсказки."
    )
    game = SimpleNamespace(
        state={
            "me": {
                "name": "Путник с очень длинным именем персонажа",
                "inventory": [
                    ["sword", 1], ["pickaxe", 1], ["meat", 3],
                    ["potion", 2], ["wood", 12], ["arrow", 8],
                ],
                "weapon": "sword", "tool": "pickaxe", "gold": 125,
                "level": 12, "hp": 27, "maxhp": 35, "xp": 80, "xp_next": 120,
                "kills": 34, "skill_points": 2, "skills": {},
                "quests_done": [], "story_quests_done": [],
                "quest": {"text": long_text, "progress": 3, "target": 8},
                "story_quest": {"text": long_text},
            },
            "level": {"structures": []},
        },
        name="Tester", font=font, small_font=small_font, tiny_font=tiny_font,
        bold_tiny_font=tiny_font, logs=[long_text for _ in range(18)],
        sound_enabled=True, fullscreen=False, closed=False,
        _log_color=lambda _line: (240, 230, 210),
        _log_bold=lambda _line: False,
    )
    ui = PixelUI(game)
    ui.farm_data = {
        "gold": 125, "hay": 18, "max": 12,
        "animals": [
            {"name": "Очень длинное имя животного", "x": 10, "y": 12,
             "product_progress": 7, "status": long_text},
        ],
        "prices": {},
    }
    ui.village_data = {
        "name": "Очень длинное название поселения",
        "population": 18, "treasury": 250, "specialty": long_text,
        "houses": 8, "fields": 5, "pens": ["Куры", "Овцы"],
        "animals": {"Куры": 8, "Овцы": 4},
        "professions": {"Фермер": 3, "Торговец": 1},
        "stock": {"wood": 12, "meat": 8},
        "cargo": {"wood": 12}, "trader": long_text,
    }
    ui.active_npc = {"id": "elder", "elder": True, "job": "elder"}
    surface = pygame.Surface(size)
    event = {
        "name": "Житель с очень длинным именем",
        "text": long_text + " " + long_text,
        "dialogue_id": "elder",
        "choices": [{"text": long_text}, {"text": "Короткий ответ"}],
    }

    modal_cases = [
        ("journal", {}),
        ("pause", {}),
        ("controls", {}),
        ("inventory", {}),
        ("crafting", {}),
        ("skills", {}),
        ("livestock", {}),
        ("interaction", {"targets": [
            {"name": long_text, "kind": "существо", "att": "hostile",
             "hp": 10, "maxhp": 12},
        ]}),
        ("pet", {"name": long_text, "affection": 55}),
        ("dialogue", {"event": event}),
        ("trade", {"name": long_text, "specialty": long_text,
                   "shop_category": "general"}),
        ("sell", {}),
        ("shop", {"title": long_text, "offers": [
            {"id": "wood", "name": long_text, "price": 12},
        ]}),
        ("entity", {
            "entity": {"name": long_text, "kind": "livestock",
                       "profession_name": long_text, "cargo": {"wood": 12}},
            "info": {"name": long_text, "hp": 9, "maxhp": 12,
                     "task": long_text},
        }),
        ("village", {"data": ui.village_data}),
    ]
    for kind, values in modal_cases:
        ui.open(kind, **values)
        ui.draw(surface)
        assert surface.get_clip() == surface.get_rect(), kind

    ui.stack.clear()
    ui.side_panel = "stats"
    ui.draw(surface)
    assert surface.get_clip() == surface.get_rect()
    ui.side_panel = "quests"
    ui.draw(surface)
    assert surface.get_clip() == surface.get_rect()


def test_wrap_ui_text_breaks_long_unspaced_tokens_at_pixel_boundaries():
    pygame.font.init()
    font = pygame.font.Font(None, 20)
    lines = pixel_ui.wrap_ui_text(
        font, "А" * 120, max_width=72, max_lines=3,
    )

    assert len(lines) == 3
    assert all(font.size(line)[0] <= 72 for line in lines)
    assert lines[-1].endswith("…")



def test_livestock_buy_shortcuts_send_species_without_keyword_collision():
    sent = []
    game = object.__new__(PixelGame)
    game.name = "Tester"
    game.request_seq = 0
    game.net = SimpleNamespace(send=lambda **message: sent.append(message))
    ui = PixelUI(game)
    ui.open("livestock")

    for key, species in (
        (pygame.K_1, "chicken"),
        (pygame.K_2, "cow"),
        (pygame.K_3, "sheep"),
    ):
        ui._handle_modal_key(SimpleNamespace(
            type=pygame.KEYDOWN, key=key,
            unicode=str(key - pygame.K_0), mod=0,
        ))

    assert [message["t"] for message in sent] == [
        "livestock", "livestock", "livestock",
    ]
    assert [message["action"] for message in sent] == [
        "buy", "buy", "buy",
    ]
    assert [message["kind"] for message in sent] == [
        "chicken", "cow", "sheep",
    ]
    assert [message["req_id"] for message in sent] == [
        "Tester:1", "Tester:2", "Tester:3",
    ]


def test_q_is_inert_during_gameplay_and_does_not_exit():
    game = object.__new__(PixelGame)
    game.ui = SimpleNamespace(modal=False, side_panel=None)
    game.chat = None
    game.aim_angle = None
    game.pending_action = None
    game.closed = False
    game.net = SimpleNamespace(send=lambda **_message: None)

    game.handle_key(SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_q, unicode="q", mod=0,
    ))

    assert game.closed is False


def test_q_does_not_close_modal_screens():
    ui = PixelUI(SimpleNamespace(state={}, send_action=lambda *_args, **_kwargs: None))
    event = SimpleNamespace(
        type=pygame.KEYDOWN, key=pygame.K_q, unicode="q", mod=0,
    )
    for kind in ("journal", "controls", "inventory", "crafting", "skills", "pause"):
        ui.open(kind)
        ui.handle_key(event)
        assert ui.modal is not None
        assert ui.modal["kind"] == kind


def test_keymap_has_no_q_quit_binding_or_control_entry():
    from keymap import HOTKEYS, pygame_control_rows

    controls = " ".join(
        f"{keys}: {description}" for keys, description in pygame_control_rows()
    ).lower()
    assert "quit" not in HOTKEYS
    assert "q: выход" not in controls
    assert "q: " not in controls


def test_random_player_name_is_valid_and_blank_name_uses_it():
    import re

    generated = resolve_player_name("")
    assert generated
    assert len(generated) <= MAX_PLAYER_NAME
    assert re.fullmatch(r".+-\d{4}", generated)

    assert resolve_player_name("  Wanderer  ") == "Wanderer"
    assert resolve_player_name("   ") != ""


def test_main_menu_keyboard_navigation_and_optional_name():
    menu = MainMenu("127.0.0.1", 7777, name="")
    event = lambda key, char="": SimpleNamespace(
        type=pygame.KEYDOWN, key=key, unicode=char, mod=0,
    )

    assert menu.OPTIONS == ("Начать игру", "Выход")
    assert menu.selected == 0
    assert menu.handle_event(event(pygame.K_j, "j")) is None
    assert menu.selected == 0
    assert menu.handle_event(event(pygame.K_SPACE, " ")) is None
    assert menu.selected == 0
    assert menu.handle_event(SimpleNamespace(
        type=pygame.TEXTINPUT, text="J K",
    )) is None
    assert menu.name == "J K"

    assert menu.handle_event(event(pygame.K_DOWN)) is None
    assert menu.selected == 1
    assert menu.handle_event(event(pygame.K_RETURN)) == "exit"

    assert menu.handle_event(event(pygame.K_UP)) is None
    assert menu.selected == 0
    assert menu.handle_event(event(pygame.K_RETURN)) == "start"
    assert menu.handle_event(event(pygame.K_ESCAPE)) == "exit"


def test_main_menu_draws_at_compact_and_wide_resolutions():
    pygame.font.init()
    menu = MainMenu("127.0.0.1", 7777, name="")
    menu.title_font = pygame.font.Font(None, 56)
    menu.body_font = pygame.font.Font(None, 28)
    menu.small_font = pygame.font.Font(None, 19)

    for size in ((460, 380), (620, 520), (1280, 820)):
        surface = pygame.Surface(size)
        menu.draw(surface)
        assert surface.get_clip() == surface.get_rect()




def test_correlated_result_is_not_journaled_twice_but_updates_modal_footer():
    game = object.__new__(PixelGame)
    game.logs = []
    game.sound_enabled = False
    game._audio_ready = False
    inbox = queue.Queue()
    inbox.put({"t": "log", "lines": ["Получено 3 золота."]})
    inbox.put({
        "t": "result", "req_id": "Tester:12",
        "text": "Получено 3 золота.",
    })
    game.net = SimpleNamespace(
        inbox=inbox, last_ping=time.monotonic(),
        send=lambda **_message: None,
    )
    game.ui = PixelUI(game)
    game.ui.open("crafting")
    game.auto_attack = None
    game.closed = False

    game.pump()

    assert game.logs == ["Получено 3 золота."]
    assert game.ui.modal["message"] == "Получено 3 золота."
    assert game.ui.toast == ""


def test_inventory_control_and_row_labels_are_centered_in_their_cards():
    pygame.font.init()
    name_font = pygame.font.Font(None, 20)
    meta_font = pygame.font.Font(None, 16)
    rect = pygame.Rect(40, 80, 260, 45)

    _label, label_rect = centered_control_label(name_font, "Инструменты 3", rect)
    assert label_rect.center == rect.center
    assert rect.contains(label_rect)

    layout = inventory_row_layout(
        name_font, meta_font, "Железный меч", 2,
        "Оружие · экипировано", rect,
    )
    name_width = name_font.size(layout["name"])[0]
    quantity_width = name_font.size(layout["quantity"])[0]
    group_width = name_width + 8 + quantity_width
    assert layout["name_pos"][0] + group_width // 2 == rect.centerx
    meta_rect = pygame.Rect(layout["meta_pos"], meta_font.size(layout["meta"]))
    assert meta_rect.centerx == rect.centerx
    block_top = layout["name_pos"][1]
    block_bottom = layout["meta_pos"][1] + meta_font.get_linesize()
    assert abs((block_top + block_bottom) // 2 - rect.centery) <= 2



def test_modal_row_labels_are_vertically_centered_for_one_or_two_lines():
    pygame.font.init()
    font = pygame.font.Font(None, 22)
    line_height = font.get_linesize()
    rendered_height = font.get_height()

    single_line = pygame.Rect(20, 40, 320, 34)
    label_y, detail_y = centered_row_text_positions(
        font, single_line, has_detail=False,
    )
    label_rect = pygame.Rect(0, label_y, 100, rendered_height)
    assert abs(label_rect.centery - single_line.centery) <= 1
    assert detail_y is None

    two_lines = pygame.Rect(20, 90, 320, line_height * 2 + 4)
    label_y, detail_y = centered_row_text_positions(
        font, two_lines, has_detail=True,
    )
    first_line = pygame.Rect(0, label_y, 100, rendered_height)
    second_line = pygame.Rect(0, detail_y, 100, rendered_height)
    assert detail_y - label_y == line_height
    assert abs((first_line.top + second_line.bottom) // 2 - two_lines.centery) <= 1



def test_dialogue_panel_height_tracks_content_and_caps_long_choice_lists():
    pygame.font.init()
    font = pygame.font.Font(None, 20)
    short_event = {
        "text": "Выбери поручение.",
        "dialogue_id": "elder",
        "choices": [{"text": "Да"}, {"text": "Нет"}],
    }
    long_event = {
        "text": "Длинная реплика. " * 30,
        "dialogue_id": "elder",
        "choices": [{"text": f"Вариант {i}"} for i in range(12)],
    }
    short_height = dialogue_panel_height(short_event, 640, font, 700)
    long_height = dialogue_panel_height(long_event, 640, font, 700)
    assert short_height < long_height
    assert short_height < 380
    assert long_height <= 540


def test_quest_side_panel_height_follows_wrapped_description():
    pygame.font.init()
    game = SimpleNamespace(
        state={"me": {
            "name": "Tester", "quest": {
                "id": "rats", "text": "Убей 5 крыс.",
                "progress": 2, "target": 5,
            },
            "quests_done": [], "story_quests_done": [],
            "inventory": [],
        }},
        name="Tester",
        font=pygame.font.Font(None, 28),
        small_font=pygame.font.Font(None, 20),
        tiny_font=pygame.font.Font(None, 16),
    )
    ui = PixelUI(game)
    ui.side_panel = "quests"
    surface = pygame.Surface((1280, 720))
    short_rect = ui._draw_side_panel(surface)

    game.state["me"]["quest"]["text"] = "Принеси Старейшине 6 пшеницы. " * 8
    long_rect = ui._draw_side_panel(surface)

    assert 150 <= short_rect.height < 380
    assert short_rect.height < long_rect.height <= 380


def test_armor_inventory_action_equips_selected_item():
    actions = []
    game = SimpleNamespace(
        state={"me": {"inventory": [["leather_armor", 1]], "armor": None}},
        send_action=lambda kind, **payload: actions.append((kind, payload)),
    )
    ui = PixelUI(game)
    ui.open("inventory")

    assert ui._inventory_category_for_item("leather_armor") == "armor"
    assert "armor" in {category for category, _label, _count in ui._inventory_tabs()}
    ui._item_action()

    assert actions == [("equip", {"item": "leather_armor"})]


def test_armor_overlay_sprites_are_transparent_and_distinct():
    from pixel_assets import make_sprite

    sprites = [
        make_sprite("armor_leather"),
        make_sprite("armor_chain"),
        make_sprite("armor_plate"),
    ]
    assert all(sprite.get_size() == (16, 16) for sprite in sprites)
    assert all(sprite.get_flags() & pygame.SRCALPHA for sprite in sprites)
    assert len({pygame.image.tostring(sprite, "RGBA") for sprite in sprites}) == 3


def test_trade_header_labels_equipped_armor_separately_from_skill_defense():
    drawn_lines = []
    pygame.font.init()
    game = SimpleNamespace(
        state={},
        font=pygame.font.Font(None, 20),
        tiny_font=pygame.font.Font(None, 16),
    )
    ui = PixelUI(game)
    ui._draw_line = lambda _surface, text, *_args, **_kwargs: drawn_lines.append(text)
    ui._draw_rows = lambda *_args, **_kwargs: None

    ui._draw_trade(
        pygame.Surface((640, 480)),
        {"name": "Кузнец", "specialty": "Доспешник"},
        20, 20, 600, 360, 32,
        {
            "gold": 80,
            "weapon_bonus": 1,
            "armor_defense": 2,
            "skills": {"thick_skin": 3},
        },
    )

    header = next(line for line in drawn_lines if line.startswith("Золото:"))
    assert "Доспех +2" in header
    assert "Защита +" not in header


def test_weapon_trade_menu_hides_upgrade_at_maximum_rank():
    weapons_merchant = {"shop_category": "weapons"}

    before_cap = PixelUI._trade_options(weapons_merchant, weapon_bonus=2)
    at_cap = PixelUI._trade_options(weapons_merchant, weapon_bonus=3)

    assert "upgrade_weapon" in {action for action, _label in before_cap}
    assert "upgrade_weapon" not in {action for action, _label in at_cap}
