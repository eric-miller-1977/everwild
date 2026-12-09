"""Focused unit tests for the network server.

Run from the repository root with:
    python -m pytest -q
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

import server as server_module  # noqa: E402


class FakeTransport:
    def get_write_buffer_size(self):
        return 0


class FakeWriter:
    def __init__(self):
        self.transport = FakeTransport()
        self.messages = []
        self.closed = False

    def write(self, data):
        self.messages.extend(
            json.loads(line)
            for line in data.decode("utf-8").splitlines()
            if line
        )

    def close(self):
        self.closed = True


@pytest.fixture
def game():
    # Most server unit tests exercise the original overworld explicitly.
    return server_module.GameServer(tick=0.01, start_region="heartlands")


@pytest.fixture
def session(game):
    writer = FakeWriter()
    return game.join("Tester", writer, half_w=10, half_h=8)


def test_new_players_spawn_in_the_home_region_by_default(monkeypatch):
    monkeypatch.setattr(server_module.config, "START_REGION", "heartlands")
    game = server_module.GameServer(tick=0.01)
    session = game.join("HomeStarter", FakeWriter(), half_w=10, half_h=8)

    assert session.level is game.start_level
    assert session.level.region_id == "heartlands"
    assert (session.player.x, session.player.y) == session.level.player_start
    assert server_module.walkable(
        session.level.grid, session.player.x, session.player.y,
    )


def test_respawn_returns_player_to_configured_start_region(monkeypatch):
    monkeypatch.setattr(server_module.config, "START_REGION", "heartlands")
    game = server_module.GameServer(tick=0.01)
    session = game.join("HomeRespawn", FakeWriter(), half_w=10, half_h=8)
    session.view["current"] = game.world
    session.player.x, session.player.y = game.world.player_start

    game.respawn(session)

    assert session.level is game.start_level
    assert session.level.region_id == "heartlands"
    assert (session.player.x, session.player.y) == session.level.player_start
    assert session.player.hp == session.player.maxhp


def test_server_exposes_entity_module_for_server_side_helpers():
    assert server_module.entities.Entity is not None


def test_new_player_receives_only_the_normal_starting_inventory():
    player = server_module.Player(10, 10)

    assert player.gold == 10
    assert player.inventory.stacks() == [("potion", 1), ("sword", 1)]
    assert player.inventory.count("king_blade") == 0
    assert player.inventory.count("bow") == 0
    assert player.inventory.count("hatchet") == 0

def test_creative_chat_command_is_per_player_and_persists_through_reconnect():
    game = server_module.GameServer(tick=0.01)
    writer = FakeWriter()
    observer_writer = FakeWriter()
    session = game.join("CreativeTester", writer, 10, 8)
    observer = game.join("OrdinaryTester", observer_writer, 10, 8)

    assert session.creative is False
    assert observer.creative is False

    game.handle(session, {"t": "chat", "text": ":CrEaTiVe ON"})

    assert session.creative is True
    assert observer.creative is False
    for item_id in server_module.ITEMS:
        assert session.player.inventory.count(item_id) >= server_module.CREATIVE_ITEM_COUNT
    latest_state = next(
        message for message in reversed(writer.messages)
        if message.get("t") == "state"
    )
    assert latest_state["me"]["creative"] is True
    assert not any(message.get("t") == "chat" for message in observer_writer.messages)

    session.player.inventory.remove("wood", 100)
    session.player.inventory.set("gold", server_module.CREATIVE_ITEM_COUNT + 1)
    game.leave(session)

    restored = game.join("CreativeTester", FakeWriter(), 10, 8)
    assert restored.creative is True
    for item_id in server_module.ITEMS:
        expected = (
            server_module.CREATIVE_ITEM_COUNT + 1
            if item_id == "gold" else server_module.CREATIVE_ITEM_COUNT
        )
        assert restored.player.inventory.count(item_id) == expected


def test_creative_chat_command_can_be_disabled_without_removing_items(game, session):
    game.handle(session, {"t": "chat", "text": ":creative on"})
    assert session.creative is True
    original_inventory = session.player.inventory.count("wood")

    game.handle(session, {"t": "chat", "text": ":creative off"})

    assert session.creative is False
    assert session.player.inventory.count("wood") == original_inventory
    state = next(
        message for message in reversed(session.writer.messages)
        if message.get("t") == "state"
    )
    assert state["me"]["creative"] is False

    original_level = session.level
    game.handle(session, {"t": "chat", "text": ":tp snow"})
    assert session.level is original_level


@pytest.mark.parametrize("text", [":creative", ":creative maybe", ":creative on extra"])
def test_creative_chat_command_rejects_invalid_arguments(text, game, session):
    game.handle(session, {"t": "chat", "text": text})

    assert session.creative is False
    assert any(
        message.get("t") == "log"
        and any("Использование: :creative on|off" in line
                for line in message.get("lines", []))
        for message in session.writer.messages
    )

def test_teleport_chat_command_is_rejected_outside_creative_mode(game, session):
    observer_writer = FakeWriter()
    game.join("ChatObserver", observer_writer, 10, 8)
    original_level = session.level
    original_position = (session.player.x, session.player.y)

    game.handle(session, {"t": "chat", "text": ":tp quarry"})

    assert session.level is original_level
    assert (session.player.x, session.player.y) == original_position
    assert any(
        message.get("t") == "log"
        and any(":creative on" in line.lower() for line in message.get("lines", []))
        for message in session.writer.messages
    )
    assert not any(message.get("t") == "chat" for message in observer_writer.messages)


def test_creative_chat_teleport_supports_remaining_region_aliases_and_reuses_regions():
    game = server_module.GameServer(tick=0.01)
    writer = FakeWriter()
    observer_writer = FakeWriter()
    session = game.join("CreativeTeleporter", writer, 10, 8)
    game.join("TeleportObserver", observer_writer, 10, 8)
    game.handle(session, {"t": "chat", "text": ":creative on"})

    destinations = (
        ("snow", "frostlands"),
        ("swamp", "swamp"),
        ("sand", "desert"),
        ("quarry", "quarry"),
        ("forest", "heartlands"),
    )
    saved_region = None
    saved_entity = None
    saved_hp = None

    for alias, expected_region in destinations:
        game.handle(session, {"t": "chat", "text": f":tp {alias}"})
        if expected_region == "heartlands":
            assert session.level is game.world
        else:
            assert session.level.region_id == expected_region
        assert server_module.walkable(
            session.level.grid, session.player.x, session.player.y,
        )

        if alias == "snow":
            saved_region = session.level
            saved_entity = saved_region.entities[0]
            saved_entity.hp -= 1
            saved_hp = saved_entity.hp

    game.handle(session, {"t": "chat", "text": ":TP   SNOW"})
    assert session.level is saved_region
    assert saved_region.entities[0] is saved_entity
    assert saved_entity.hp == saved_hp

    assert not any(message.get("t") == "chat" for message in observer_writer.messages)
    assert any(
        message.get("t") == "log"
        and any("Северные пустоши" in line for line in message.get("lines", []))
        for message in writer.messages
    )


@pytest.mark.parametrize("text", [":tp", ":tp city", ":tp city extra", ":tp moon"])
def test_creative_chat_teleport_rejects_invalid_arguments(text):
    game = server_module.GameServer(tick=0.01)
    writer = FakeWriter()
    session = game.join("CreativeTeleporterInvalid", writer, 10, 8)
    game.handle(session, {"t": "chat", "text": ":creative on"})
    original_level = session.level
    original_position = (session.player.x, session.player.y)

    game.handle(session, {"t": "chat", "text": text})

    assert session.level is original_level
    assert (session.player.x, session.player.y) == original_position
    assert any(message.get("t") == "log" for message in writer.messages)
    assert not any(message.get("t") == "chat" for message in writer.messages)


def test_dead_creative_player_cannot_use_chat_teleport():
    game = server_module.GameServer(tick=0.01)
    writer = FakeWriter()
    session = game.join("DeadCreativeTeleporter", writer, 10, 8)
    game.handle(session, {"t": "chat", "text": ":creative on"})
    original_level = session.level
    session.player.hp = 0

    game.handle(session, {"t": "chat", "text": ":tp quarry"})

    assert session.level is original_level
    assert any(
        message.get("t") == "log"
        and any("возродись" in line.lower() for line in message.get("lines", []))
        for message in writer.messages
    )


def test_player_view_keeps_personal_state_separate(game):
    shared_log = game.shared["log"]
    view_a = server_module.PlayerView(game.shared, player="A", log=[])
    view_b = server_module.PlayerView(game.shared, player="B", log=[])

    view_a["player"] = "A2"
    view_a["clock"] = 12
    view_a["log"].append("private")

    assert view_a["player"] == "A2"
    assert view_b["player"] == "B"
    assert game.shared["clock"] == 12
    assert view_a["log"] == ["private"]
    assert view_b["log"] == []
    assert game.shared["log"] is shared_log


def test_player_view_iteration_does_not_duplicate_shadowed_shared_keys():
    shared = {"world": object(), "clock": 10}
    view = server_module.PlayerView(
        shared, player="local", clock=20, log=[],
    )

    keys = list(view)

    assert keys == ["world", "clock", "player", "log"]
    assert len(view) == len(keys)
    assert dict(view) == {
        "world": shared["world"], "clock": 20, "player": "local", "log": [],
    }


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"dx": 1, "dy": 0}, (1, 0)),
        ({"dx": -1, "dy": 1}, (-1, 1)),
        ({"dx": 0, "dy": -1}, (0, -1)),
        ({"dx": 0, "dy": 0}, None),
        ({"dx": 2, "dy": 0}, None),
        ({"dx": True, "dy": 0}, None),
        ({"dx": 1, "dy": "0"}, None),
        ({}, None),
    ],
)
def test_direction_validation(message, expected):
    assert server_module.GameServer._dir(message) == expected


@pytest.mark.parametrize(
    ("resource_tile", "tool_id", "cleared_tile", "resource_id"),
    [
        (server_module.config.ROCK, "pickaxe", server_module.config.CAVE, "stone"),
        (server_module.config.TREE, "hatchet", server_module.config.GRASS, "wood"),
    ],
)
def test_move_automatically_uses_matching_tool_and_enters_cleared_tile(
    game, session, monkeypatch, resource_tile, tool_id, cleared_tile, resource_id,
):
    level = server_module.entities.Level(
        "Automatic resource gathering",
        [[server_module.config.GRASS for _ in range(7)] for _ in range(7)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    level.grid[3][4] = resource_tile
    session.player.inventory.add(tool_id, 1)
    session.player.equipped_tool = tool_id
    session.vis_cache = (level, 3, 3, {(3, 3)})

    # Make resource yields deterministic for both mining and chopping.
    monkeypatch.setattr(server_module.RNG, "random", lambda: 0.0)
    monkeypatch.setattr(server_module.RNG, "randint", lambda _low, _high: 2)

    game.act_move(session, {"dx": 1, "dy": 0})

    assert level.grid[3][4] == cleared_tile
    assert (session.player.x, session.player.y) == (4, 3)
    assert session.player.inventory.count(resource_id) == 2
    assert session.vis_cache is None
    expected_message = (
        "Ты разбиваешь скалу киркой"
        if tool_id == "pickaxe" else "Ты срубаешь дерево"
    )
    assert any(expected_message in line for line in session.view["log"])


def test_move_automatically_opens_chest_and_enters_its_cell(
    game, session, monkeypatch,
):
    level = server_module.entities.Level(
        "Automatic chest looting",
        [[server_module.config.GRASS for _ in range(7)] for _ in range(7)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    chest = server_module.entities.spawn(4, 3, "C")
    chest.tier = 1
    level.entities.append(chest)
    session.vis_cache = (level, 3, 3, {(3, 3)})
    before_potions = session.player.inventory.count("potion")
    before_gold = session.player.gold
    session.player.quest = "chests"
    session.player.quest_progress = 0

    # Make the chest yield deterministic: one potion and the minimum gold.
    monkeypatch.setattr(server_module.RNG, "randint", lambda low, _high: low)
    monkeypatch.setattr(
        server_module.RNG,
        "choices",
        lambda population, weights=None: [population[0]],
    )

    game.act_move(session, {"dx": 1, "dy": 0})

    assert chest not in level.entities
    assert (session.player.x, session.player.y) == (4, 3)
    assert session.player.inventory.count("potion") == before_potions + 1
    assert session.player.gold == before_gold + 8
    assert session.player.quest_progress == 1
    assert session.vis_cache is None
    assert any("Ты открываешь сундук:" in line for line in session.view["log"])


def test_move_onto_down_stairs_descends_immediately(game, session):
    level = server_module.entities.Level(
        "Stair entrance",
        [[server_module.config.GRASS for _ in range(7)] for _ in range(7)],
    )
    level.grid[3][4] = server_module.config.STAIRS_DOWN
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3

    game.act_move(session, {"dx": 1, "dy": 0})

    dungeon = session.level
    assert dungeon.is_dungeon
    assert dungeon.depth == 1
    assert (session.player.x, session.player.y) == dungeon.up_stair
    assert any("Ты спускаешься" in line for line in session.view["log"])


@pytest.mark.parametrize("depth", [1, 2])
def test_move_onto_up_stairs_ascends_immediately(game, session, depth):
    surface = server_module.entities.Level(
        "Surface",
        [[server_module.config.GRASS for _ in range(9)] for _ in range(9)],
    )
    dungeon = server_module.entities.Level(
        f"Dungeon {depth}",
        [[server_module.config.GRASS for _ in range(9)] for _ in range(9)],
        depth=depth,
        is_dungeon=True,
    )
    dungeon.grid[3][4] = server_module.config.STAIRS_UP
    session.view["current"] = dungeon
    session.player.x, session.player.y = 3, 3

    if depth == 1:
        game.world = surface
        game.shared["world"] = surface
        game.shared["dungeons"] = {1: dungeon}
        session.view["overworld_return"] = (6, 6)
        expected_level = surface
        expected_position = (6, 6)
    else:
        previous = server_module.entities.Level(
            "Dungeon 1",
            [[server_module.config.GRASS for _ in range(9)] for _ in range(9)],
            depth=1,
            is_dungeon=True,
        )
        previous.grid[5][5] = server_module.config.STAIRS_DOWN
        previous.down_stair = (5, 5)
        game.shared["dungeons"] = {1: previous, 2: dungeon}
        expected_level = previous
        expected_position = previous.down_stair

    game.act_move(session, {"dx": 1, "dy": 0})

    assert session.level is expected_level
    assert (session.player.x, session.player.y) == expected_position
    assert any("Ты поднимаешься" in line or "возвращаешься на поверхность" in line
               for line in session.view["log"])


def test_interact_on_stair_landing_does_not_trigger_another_transition(game, session):
    surface = server_module.entities.Level(
        "Surface",
        [[server_module.config.GRASS for _ in range(9)] for _ in range(9)],
    )
    dungeon = server_module.entities.Level(
        "Dungeon 1",
        [[server_module.config.GRASS for _ in range(9)] for _ in range(9)],
        depth=1,
        is_dungeon=True,
    )
    dungeon.up_stair = (4, 4)
    dungeon.grid[4][4] = server_module.config.STAIRS_UP
    game.world = surface
    game.shared["world"] = surface
    game.shared["dungeons"] = {1: dungeon}
    session.view["current"] = dungeon
    session.view["overworld_return"] = (6, 6)
    session.player.x, session.player.y = dungeon.up_stair

    game.act_interact(session, {})

    assert session.level is dungeon
    assert (session.player.x, session.player.y) == dungeon.up_stair


def test_move_onto_surface_up_stair_does_not_relocate_without_transition(
    game, session, monkeypatch,
):
    surface = server_module.entities.Level(
        "Surface",
        [[server_module.config.GRASS for _ in range(7)] for _ in range(7)],
    )
    surface.grid[3][4] = server_module.config.STAIRS_UP
    session.view["current"] = surface
    session.player.x, session.player.y = 3, 3
    relocations = []
    monkeypatch.setattr(
        game, "free_cell_near",
        lambda *_args, **_kwargs: relocations.append(True) or (1, 1),
    )

    game.act_move(session, {"dx": 1, "dy": 0})

    assert session.level is surface
    assert (session.player.x, session.player.y) == (4, 3)
    assert relocations == []


def test_move_onto_last_floor_down_stairs_does_not_leave_dungeon(game, session):
    level = server_module.entities.Level(
        "Dungeon 3",
        [[server_module.config.GRASS for _ in range(7)] for _ in range(7)],
        depth=server_module.config.DUNGEON_DEPTH,
        is_dungeon=True,
    )
    level.grid[3][4] = server_module.config.STAIRS_DOWN
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3

    game.act_move(session, {"dx": 1, "dy": 0})

    assert session.level is level
    assert (session.player.x, session.player.y) == (4, 3)
    assert any("Ниже лестницы нет." in line for line in session.view["log"])


@pytest.mark.parametrize(
    ("resource_tile", "wrong_tool"),
    [
        (server_module.config.ROCK, "hatchet"),
        (server_module.config.TREE, "pickaxe"),
    ],
)
def test_move_does_not_gather_resource_with_wrong_tool(
    game, session, resource_tile, wrong_tool,
):
    level = server_module.entities.Level(
        "Wrong resource tool",
        [[server_module.config.GRASS for _ in range(7)] for _ in range(7)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    level.grid[3][4] = resource_tile
    session.player.inventory.add(wrong_tool, 1)
    session.player.equipped_tool = wrong_tool

    game.act_move(session, {"dx": 1, "dy": 0})

    assert level.grid[3][4] == resource_tile
    assert (session.player.x, session.player.y) == (3, 3)
    assert session.player.inventory.count("stone") == 0
    assert session.player.inventory.count("iron_ore") == 0
    assert session.player.inventory.count("wood") == 0


@pytest.mark.parametrize(
    ("profession", "dialogue_id"),
    [
        ("elder", "elder"),
        ("guard", "guard"),
        ("crop_farmer", "crop_farmer"),
        ("herder", "herder"),
        ("resident", "resident"),
        ("quarry_guide", "quarry_guide"),
        (None, "resident"),
    ],
)
def test_moving_into_friendly_villager_opens_their_dialogue(
    game, session, monkeypatch, profession, dialogue_id,
):
    level = server_module.entities.Level(
        "Friendly villager approach",
        [[server_module.config.GRASS for _ in range(8)] for _ in range(8)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    npc = server_module.entities.Entity(
        4, 3, "v", "Дружественный житель", 10, (1, 2), kind="peaceful",
    )
    npc.profession = profession
    level.entities.append(npc)
    started = []
    monkeypatch.setattr(
        game, "start_npc_dialogue",
        lambda current, target, dialogue: started.append((current, target, dialogue)),
    )

    game.act_move(session, {"dx": 1, "dy": 0})

    assert (session.player.x, session.player.y) == (3, 3)
    assert started == [(session, npc, dialogue_id)]


def test_moving_into_friendly_villager_talks_to_that_exact_npc(
    game, session, monkeypatch,
):
    level = server_module.entities.Level(
        "Choose contacted villager",
        [[server_module.config.GRASS for _ in range(8)] for _ in range(8)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    contacted = server_module.entities.Entity(
        4, 3, "v", "Житель впереди", 10, (1, 2), kind="peaceful",
    )
    contacted.profession = "resident"
    nearby = server_module.entities.Entity(
        3, 4, "v", "Другой житель", 10, (1, 2), kind="peaceful",
    )
    nearby.profession = "guard"
    level.entities.extend((nearby, contacted))
    started = []
    monkeypatch.setattr(
        game, "start_npc_dialogue",
        lambda _current, target, dialogue: started.append((target, dialogue)),
    )

    game.act_move(session, {"dx": 1, "dy": 0})

    assert started == [(contacted, "resident")]
    assert (session.player.x, session.player.y) == (3, 3)


def test_moving_into_open_trader_opens_trade_dialogue(game, session):
    level = server_module.entities.Level(
        "Approach trader",
        [[server_module.config.GRASS for _ in range(8)] for _ in range(8)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    trader = server_module.entities.Entity(
        4, 3, "v", "Торговец", 10, (1, 2), kind="peaceful",
    )
    trader.profession = "trader"
    trader.current_task = "торгует на рынке"
    trader.schedule_target = (4, 3)
    level.entities.append(trader)
    game.shared["day_phase"] = "day"

    game.act_move(session, {"dx": 1, "dy": 0})

    assert (session.player.x, session.player.y) == (3, 3)
    trader_packet = next(
        message for message in session.writer.messages
        if message.get("t") == "dialog" and message.get("kind") == "trader"
    )
    assert trader_packet["name"] == "Торговец"
    assert trader_packet["shop_category"] == "general"
    assert trader_packet["npc_id"] == game.entity_target_id(level, trader)


@pytest.mark.parametrize(
    ("kind", "owner"),
    [
        ("livestock", "player"),
        ("animal", "player"),
        ("peaceful", None),
    ],
)
def test_moving_into_owned_animal_or_hostile_npc_does_not_start_dialogue(
    game, session, monkeypatch, kind, owner,
):
    level = server_module.entities.Level(
        "Non-friendly contact",
        [[server_module.config.GRASS for _ in range(8)] for _ in range(8)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    target = server_module.entities.Entity(
        4, 3, "c" if kind != "peaceful" else "v",
        "Животное или враждебный житель", 10, (1, 2), kind=kind,
    )
    target.owner = owner
    if kind == "peaceful":
        target.angry = True
    level.entities.append(target)
    started = []
    monkeypatch.setattr(
        game, "start_npc_dialogue",
        lambda *_args: started.append(True),
    )

    game.act_move(session, {"dx": 1, "dy": 0})

    assert started == []
    assert (session.player.x, session.player.y) == (3, 3)


def test_join_places_players_on_distinct_cells(game):
    first = game.join("One", FakeWriter(), 10, 8)
    second = game.join("Two", FakeWriter(), 10, 8)

    assert first.level is second.level
    assert first.player is not second.player
    assert (first.player.x, first.player.y) != (second.player.x, second.player.y)
    assert game.players_on(first.level) == [first, second]


def test_leave_and_rejoin_restores_same_player(game):
    writer = FakeWriter()
    original = game.join("Reconnect", writer, 10, 8)
    player = original.player
    player.gold += 17

    game.leave(original)

    assert "Reconnect" not in game.sessions
    assert "Reconnect" in game.offline

    restored = game.join("Reconnect", FakeWriter(), 10, 8)
    assert restored.player is player
    assert restored.player.gold == player.gold
    assert "Reconnect" not in game.offline


def test_unknown_command_returns_error_and_ack(game, session):
    session.writer.messages.clear()

    game.handle(session, {"t": "does_not_exist", "req_id": "req-7"})

    messages = session.writer.messages
    assert messages[0]["t"] == "error"
    assert messages[1] == {"t": "ack", "req_id": "req-7"}


def test_interact_boolean_index_selects_first_nearby_entity(game, session, monkeypatch):
    first = server_module.entities.Entity(
        1, 1, "a", "First", 1, (0, 0), kind="animal",
    )
    second = server_module.entities.Entity(
        2, 1, "b", "Second", 1, (0, 0), kind="animal",
    )
    selected = []
    monkeypatch.setattr(game, "adjacent_entities", lambda _session: [first, second])
    monkeypatch.setattr(
        game, "send_entity_info",
        lambda _session, target: selected.append(target),
    )
    player = session.player
    session.level.grid[player.y][player.x] = server_module.GRASS

    game.act_interact(session, {"index": True})

    assert selected == [first]


def test_chat_is_trimmed_and_limited_to_200_chars(game):
    writer = FakeWriter()
    session = game.join("ChatUser", writer, 10, 8)
    writer.messages.clear()

    game.act_chat(session, {"text": "  " + "x" * 250 + "  "})

    assert writer.messages == [{
        "t": "chat",
        "from": "ChatUser",
        "text": "x" * 200,
    }]


def test_cooldown_acknowledges_without_running_action(game, session, monkeypatch):
    session.writer.messages.clear()
    session.last_action["wait"] = server_module.time.monotonic()

    called = False

    def unexpected_action(_session, _message):
        nonlocal called
        called = True

    monkeypatch.setattr(game, "act_wait", unexpected_action)

    game.handle(session, {"t": "wait", "req_id": "cooldown-1"})

    assert called is False
    error = session.writer.messages[0]
    assert error["t"] == "error"
    assert error["code"] == "cooldown"
    assert error["req_id"] == "cooldown-1"
    assert 0 < error["retry_after"] <= server_module.DEFAULT_COOLDOWN
    assert "Подожди ещё" in error["text"]
    assert {"t": "ack", "req_id": "cooldown-1"} in session.writer.messages




def _melee_test_arena(session, *, enemy_position, hp=100, reach=1):
    level = server_module.entities.Level(
        "Melee recovery test",
        [[server_module.config.GRASS for _ in range(12)] for _ in range(12)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 3
    enemy = server_module.entities.Entity(
        enemy_position[0], enemy_position[1], "r", "Гоблин",
        hp, (1, 2), kind="enemy", reach=reach,
    )
    level.entities.append(enemy)
    return level, enemy


def test_melee_hit_locks_movement_until_adjacent_enemy_gets_attack_turn(
    game, session,
):
    level, enemy = _melee_test_arena(session, enemy_position=(4, 3))
    game.shared["clock"] = 12
    player_hp = session.player.hp

    game.act_attack(session, {"angle": 0.0})

    assert enemy.hp < enemy.maxhp
    assert session.move_locked_until_tick == 13
    assert game.build_state(session)["me"]["move_locked_until_tick"] == 13

    game.act_move(session, {"dx": -1, "dy": 0})
    assert (session.player.x, session.player.y) == (3, 3)

    game.tick()

    assert game.shared["clock"] == 13
    assert session.player.hp < player_hp  # The adjacent enemy answered.
    assert session.move_locked_until_tick == 13

    game.act_move(session, {"dx": -1, "dy": 0})
    assert (session.player.x, session.player.y) == (2, 3)


def test_spear_recovery_covers_enemy_closing_step_and_attack(
    game, session,
):
    _level, enemy = _melee_test_arena(
        session, enemy_position=(5, 3), reach=1,
    )
    session.player.equipped_weapon = "spear"
    game.shared["clock"] = 20
    player_hp = session.player.hp

    game.act_attack(session, {"angle": 0.0})

    assert enemy.hp < enemy.maxhp
    assert session.move_locked_until_tick == 22

    game.tick()
    assert (enemy.x, enemy.y) == (4, 3)
    assert session.player.hp == player_hp
    assert game.shared["clock"] == 21
    game.act_move(session, {"dx": -1, "dy": 0})
    assert (session.player.x, session.player.y) == (3, 3)

    game.tick()
    assert session.player.hp < player_hp
    assert game.shared["clock"] == 22
    game.act_move(session, {"dx": -1, "dy": 0})
    assert (session.player.x, session.player.y) == (2, 3)


@pytest.mark.parametrize(
    ("weapon_id", "ammo_id", "weapon_range"),
    [("bow", "arrow", 5), ("crossbow", "bolt", 6),
     ("stone_weapon", "stone", 4)],
)
def test_ranged_attack_does_not_lock_movement(
    game, session, weapon_id, ammo_id, weapon_range,
):
    _level, enemy = _melee_test_arena(
        session, enemy_position=(3 + weapon_range, 3),
    )
    session.player.equipped_weapon = weapon_id
    session.player.inventory.add(ammo_id, 1)

    game.act_attack(session, {"angle": 0.0})

    assert enemy.hp < enemy.maxhp
    assert session.move_locked_until_tick == 0
    game.act_move(session, {"dx": 0, "dy": 1})
    assert (session.player.x, session.player.y) == (3, 4)


def test_lethal_melee_hit_does_not_apply_movement_recovery(game, session):
    _level, enemy = _melee_test_arena(
        session, enemy_position=(4, 3), hp=1,
    )

    game.act_attack(session, {"angle": 0.0})

    assert enemy not in session.level.entities
    assert session.move_locked_until_tick == 0


def test_successful_hammer_stun_does_not_apply_melee_recovery(
    game, session, monkeypatch,
):
    _level, enemy = _melee_test_arena(session, enemy_position=(4, 3))
    session.player.equipped_weapon = "hammer"
    monkeypatch.setattr(server_module.RNG, "random", lambda: 0.0)

    game.act_attack(session, {"angle": 0.0})

    assert enemy.hp < enemy.maxhp
    assert enemy.stunned == 1
    assert session.move_locked_until_tick == 0


def test_resize_updates_session_viewport_and_clamps_values(game, session):
    game.handle(session, {"t": "resize", "half_w": 500, "half_h": -10})

    assert session.half_w == server_module.MAX_HALF_W
    assert session.half_h == 5
    state = next(message for message in session.writer.messages
                 if message.get("t") == "state")
    rows = state["view"]["rows"]
    assert len(rows) <= 2 * session.half_h + 1
    assert all(len(row) <= 2 * session.half_w + 1 for row in rows)


def test_resize_accepts_the_wide_monitor_viewport(game, session):
    game.handle(session, {"t": "resize", "half_w": 46, "half_h": 26})

    assert session.half_w == 46
    assert session.half_h == 26


def test_resize_is_allowed_for_dead_players_and_not_rate_limited(game, session):
    session.player.hp = 0

    game.handle(session, {"t": "resize", "half_w": 12, "half_h": 9})
    game.handle(session, {"t": "resize", "half_w": 15, "half_h": 11})

    assert session.half_w == 15
    assert session.half_h == 11


def test_resize_ignores_boolean_and_non_integer_dimensions(game, session):
    original = (session.half_w, session.half_h)

    game.act_resize(session, {"half_w": True, "half_h": "18"})

    assert (session.half_w, session.half_h) == original



def test_state_packet_contains_authoritative_session_mode_and_combat_turn(game, session):
    session.view["mode"] = "combat"
    session.view["combat_turn"] = 7

    packet = game.build_state(session)

    assert packet["mode"] == "combat"
    assert packet["combat_turn"] == 7



def test_visibility_cache_can_be_invalidated_for_changed_level(game, session):
    session.vis_cache = (
        session.level, session.player.x, session.player.y, {(session.player.x, session.player.y)}
    )

    game.invalidate_visibility(session.level)

    assert session.vis_cache is None


@pytest.mark.parametrize(
    "angle", [float("nan"), float("inf"), "90", True, 10 ** 400],
)
def test_invalid_attack_angle_is_rejected(game, session, monkeypatch, angle):
    called = []
    monkeypatch.setattr(
        server_module, "aim_preview",
        lambda *_args: called.append(True),
    )

    game.act_attack(session, {"angle": angle})

    assert called == []


def test_ping_and_chat_do_not_build_full_state_snapshots(game, session):
    session.writer.messages.clear()

    game.handle(session, {"t": "ping"})
    assert session.writer.messages == [{"t": "pong"}]

    session.writer.messages.clear()
    game.handle(session, {"t": "chat", "text": "hello"})
    assert any(message.get("t") == "chat" for message in session.writer.messages)
    assert not any(message.get("t") == "state" for message in session.writer.messages)


def test_action_result_is_correlated_and_sent_before_ack(game, session, monkeypatch):
    session.writer.messages.clear()
    monkeypatch.setattr(
        game, "act_wait",
        lambda current, _message: current.view["log"].append("Действие выполнено."),
    )

    game.handle(session, {"t": "wait", "req_id": "Tester:9"})

    result_index = next(
        i for i, message in enumerate(session.writer.messages)
        if message.get("t") == "result"
    )
    ack_index = next(
        i for i, message in enumerate(session.writer.messages)
        if message.get("ack") == "Tester:9"
        or (message.get("t") == "ack" and message.get("req_id") == "Tester:9")
    )
    assert session.writer.messages[result_index] == {
        "t": "result", "req_id": "Tester:9", "text": "Действие выполнено."
    }
    assert result_index < ack_index


def test_tick_flushes_sessions_even_when_a_subsystem_fails(game, session, monkeypatch):
    session.writer.messages.clear()

    def broken_clock(_state):
        raise RuntimeError("simulated clock failure")

    monkeypatch.setattr(server_module, "advance_day_clock", broken_clock)

    game.tick()

    assert any(message.get("t") == "state" for message in session.writer.messages)


def test_seen_cells_survive_disconnect_and_reconnect(game):
    writer = FakeWriter()
    session = game.join("FogUser", writer, 10, 8)
    seen = {"world": {(2, 3), (4, 5)}}
    session.seen = seen

    game.leave(session)
    restored = game.join("FogUser", FakeWriter(), 10, 8)

    assert restored.seen is seen



def test_client_and_server_protocol_documents_are_identical():
    root = Path(__file__).resolve().parents[1]
    client_protocol = (root / "client" / "PROTOCOL.md").read_text(encoding="utf-8")
    server_protocol = (root / "server" / "PROTOCOL.md").read_text(encoding="utf-8")

    assert client_protocol == server_protocol



def test_rate_limit_also_applies_to_unknown_commands(game, session):
    session.writer.messages.clear()

    for _ in range(41):
        game.handle(session, {"t": "not_a_real_command"})

    assert len(session.writer.messages) == 40
    assert all(message.get("t") == "error" for message in session.writer.messages)


def test_owned_livestock_is_filtered_by_explicit_network_account(game):
    alice = game.join("AliceFarm", FakeWriter(), 5, 5)
    bob = game.join("BobFarm", FakeWriter(), 5, 5)
    game.world.entities.clear()

    alice_animal = server_module.entities.Entity(
        10, 10, "c", "Корова Алисы", 5, (1, 1), kind="livestock",
    )
    alice_animal.owner_account = alice.name
    bob_animal = server_module.entities.Entity(
        11, 10, "c", "Корова Боба", 5, (1, 1), kind="livestock",
    )
    bob_animal.owner_account = bob.name
    game.world.entities.extend((alice_animal, bob_animal))

    assert server_module.husbandry.owned_livestock(alice.view) == [alice_animal]
    assert server_module.husbandry.owned_livestock(
        alice.view, account=bob.name,
    ) == [bob_animal]
    assert server_module.husbandry.owned_livestock(bob.view) == [bob_animal]


def test_owned_livestock_keeps_single_player_net_id_compatibility(game):
    player = server_module.Player(10, 10)
    player.net_id = 7
    local_animal = server_module.entities.Entity(
        10, 11, "c", "Домашнее животное", 5, (1, 1), kind="livestock",
    )
    local_animal.owner_net_id = 7
    other_animal = server_module.entities.Entity(
        11, 11, "c", "Чужое животное", 5, (1, 1), kind="livestock",
    )
    other_animal.owner_net_id = 8
    game.world.entities.clear()
    game.world.entities.extend((local_animal, other_animal))
    view = server_module.PlayerView(game.shared, player=player)

    assert server_module.husbandry.owned_livestock(view) == [local_animal]


def test_session_send_closes_writer_after_write_failure(game):
    class BrokenWriter(FakeWriter):
        def write(self, data):
            raise ConnectionError("peer disconnected")

    writer = BrokenWriter()
    session = game.join("BrokenConnection", writer, 5, 5)

    session.send({"t": "ping"})

    assert session.closed
    assert writer.closed



def test_network_livestock_purchase_assigns_owner_when_created(
    game, session, monkeypatch,
):
    session.player.gold = 10000
    monkeypatch.setattr(
        server_module.husbandry, "_player_village",
        lambda *_args: (1, 1, 20, 20),
    )
    monkeypatch.setattr(
        server_module.husbandry, "_free_animal_tile",
        lambda *_args: (session.player.x + 5, session.player.y + 5),
    )
    livestock_id = next(iter(server_module.LIVESTOCK))
    existing_ids = {id(entity) for entity in game.world.entities}

    game.act_livestock(session, {"action": "buy", "kind": livestock_id})

    created = [
        entity for entity in game.world.entities
        if id(entity) not in existing_ids and entity.kind == "livestock"
    ]
    assert len(created) == 1
    animal = created[0]
    assert animal.owner_account == session.name
    assert animal.owner_name == session.name
    assert server_module.husbandry.owned_livestock(
        session.view, account=session.name,
    ) == [animal]


def test_step_level_shares_alarms_from_all_players_and_uses_shared_livestock_ai(
    game, session, monkeypatch,
):
    level = server_module.entities.Level(
        "Multi-player wildlife alarm",
        [[server_module.GRASS for _ in range(24)] for _ in range(24)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 3, 0

    second = game.join("SecondPlayer", FakeWriter(), half_w=8, half_h=8)
    second.view["current"] = level
    second.player.x, second.player.y = 18, 21

    source_a = server_module.entities.spawn(3, 3, "k")
    receiver_a = server_module.entities.spawn(3, 9, "k")
    source_b = server_module.entities.spawn(18, 18, "k")
    receiver_b = server_module.entities.spawn(18, 12, "k")
    livestock = server_module.entities.Entity(
        11, 10, "C", "Корова", 10, (1, 1), kind="livestock",
    )
    livestock.home = (11, 10)
    penned = server_module.entities.Entity(
        7, 1, "A", "Животное в загоне", 10, (1, 1), kind="animal",
    )
    penned.pen_bounds = (6, 0, 8, 2)
    level.entities.extend((source_a, receiver_a, source_b, receiver_b, livestock, penned))

    urgent_calls = {}
    original_scheduler = server_module.should_update_npc
    original_livestock_step = server_module._livestock_ai_step
    original_penned_step = server_module._penned_animal_ai_step
    livestock_players = {}
    penned_calls = []

    def track_scheduler(npc, tick, distance, sight, *, urgent=False):
        urgent_calls[id(npc)] = urgent
        return original_scheduler(
            npc, tick, distance, sight, urgent=urgent,
        )

    def track_livestock_step(animal, lvl, occupied, players, tick, budget):
        livestock_players["players"] = players
        return original_livestock_step(
            animal, lvl, occupied, players, tick, budget,
        )

    monkeypatch.setattr(server_module, "should_update_npc", track_scheduler)
    def track_penned_step(animal, lvl, occupied, tick, budget):
        penned_calls.append(animal)
        return original_penned_step(animal, lvl, occupied, tick, budget)

    monkeypatch.setattr(server_module, "_livestock_ai_step", track_livestock_step)
    monkeypatch.setattr(server_module, "_penned_animal_ai_step", track_penned_step)

    game.step_level(level, [session, second])

    assert receiver_a.ai_last_seen_position == (3, 0)
    assert receiver_b.ai_last_seen_position == (18, 21)
    assert receiver_a.ai_last_seen_tick == game.shared["clock"]
    assert receiver_b.ai_last_seen_tick == game.shared["clock"]
    assert receiver_a.ai_state == "flee"
    assert receiver_b.ai_state == "flee"
    assert urgent_calls[id(receiver_a)] is True
    assert urgent_calls[id(receiver_b)] is True
    assert livestock_players["players"] == (session.player, second.player)
    assert penned in penned_calls



def test_step_level_uses_versioned_occupancy_for_shared_ai(game, session, monkeypatch):
    level = server_module.entities.Level(
        "Versioned occupancy test",
        [[server_module.GRASS for _ in range(16)] for _ in range(16)],
    )
    session.view["current"] = level
    session.player.x, session.player.y = 2, 2
    wolf = server_module.entities.Entity(
        6, 6, "s", "Волк", 10, 2, kind="enemy",
    )
    level.entities.append(wolf)

    captured = {}

    def fake_decide(_npc, _visible, _grid, occupied, _tick, **_kwargs):
        captured["occupied"] = occupied
        captured["version_before_move"] = occupied.version
        return SimpleNamespace(
            should_attack=False, step=(1, 0), target=None,
        )

    monkeypatch.setattr(
        server_module, "should_update_npc", lambda *_args, **_kwargs: True,
    )
    monkeypatch.setattr(
        server_module, "perceive_target",
        lambda *_args, **_kwargs: (None, float("inf")),
    )
    monkeypatch.setattr(server_module, "decide_npc_action", fake_decide)

    game.step_level(level, [session])

    occupied = captured["occupied"]
    assert isinstance(occupied, server_module.VersionedSet)
    assert captured["version_before_move"] == 1
    assert occupied.version == captured["version_before_move"] + 2
    assert (2, 2) in occupied  # The living player remains part of occupancy.
    assert (6, 6) not in occupied
    assert (7, 6) in occupied
    assert (wolf.x, wolf.y) == (7, 6)



def test_craft_command_uses_generic_recipe_and_returns_request_result(game, session):
    player = session.player
    player.inventory._items.clear()
    player.inventory.add("wood", 2)
    session.level.structures.append({
        "type": "workbench", "x": player.x + 1, "y": player.y,
    })

    game.handle(session, {
        "t": "craft", "recipe": "wooden_board", "req_id": "craft-board-1",
    })

    assert player.inventory.count("wood") == 0
    assert player.inventory.count("board") == 1
    assert any(
        message.get("t") == "result"
        and message.get("req_id") == "craft-board-1"
        and message.get("text") == "Создано: Доска x1."
        for message in session.writer.messages
    )
    assert any(
        message.get("t") == "state" and message.get("ack") == "craft-board-1"
        for message in session.writer.messages
    )


def test_legacy_cook_handler_delegates_to_generic_recipe_engine(game, session):
    player = session.player
    player.inventory._items.clear()
    player.inventory.add("wheat", 2)
    player.inventory.add("wood", 1)
    session.level.structures.append({
        "type": "campfire", "x": player.x + 1, "y": player.y,
    })

    game.act_cook(session, {"recipe": "bread"})

    assert player.inventory.count("wheat") == 0
    assert player.inventory.count("wood") == 0
    assert player.inventory.count("bread") == 1
    assert session.view["log"][-1] == "Приготовлено: Хлеб x1."



def test_build_command_places_station_and_includes_it_in_state_packet(game, session):
    player = session.player
    level = session.level
    x, y = player.x + 1, player.y
    level.grid[y][x] = server_module.config.GRASS
    level.entities[:] = [
        entity for entity in level.entities if (entity.x, entity.y) != (x, y)
    ]
    player.inventory._items.clear()
    player.inventory.add("wood", 4)
    player.inventory.add("stone", 2)

    game.handle(session, {
        "t": "build", "station": "campfire",
        "dx": 1, "dy": 0, "req_id": "build-campfire-1",
    })

    assert level.structures == [{
        "type": "campfire", "x": x, "y": y,
        "name": "Костёр", "glyph": "🔥",
    }]
    assert player.inventory.count("wood") == 0
    assert player.inventory.count("stone") == 0
    assert any(
        message.get("t") == "result"
        and message.get("req_id") == "build-campfire-1"
        and message.get("text") == "Установлена станция: Костёр."
        for message in session.writer.messages
    )
    packet = game.build_state(session)
    assert packet["level"]["structures"] == [{
        "type": "campfire", "x": x, "y": y,
        "name": "Костёр", "glyph": "🔥",
    }]



def test_four_randomized_border_gates_connect_regions_and_return_home(game, session):
    center = server_module.config.WORLD_W // 2
    middle = server_module.config.WORLD_H // 2
    cases = {
        "north": ((center, 1), (0, -1)),
        "east": ((server_module.config.WORLD_W - 2, middle), (1, 0)),
        "south": ((center, server_module.config.WORLD_H - 2), (0, 1)),
        "west": ((1, middle), (-1, 0)),
    }
    side_steps = {
        "north": (0, -1),
        "east": (1, 0),
        "south": (0, 1),
        "west": (-1, 0),
    }

    assert set(game.region_layout) == set(cases)
    assert set(game.region_layout.values()) == set(server_module.REGIONS)

    for world_side, region_id in game.region_layout.items():
        home_start, outward = cases[world_side]
        region_entry = game.world.exits[
            {
                "north": (center, 0),
                "east": (server_module.config.WORLD_W - 1, middle),
                "south": (center, server_module.config.WORLD_H - 1),
                "west": (0, middle),
            }[world_side]
        ][1]

        session.view["current"] = game.world
        session.player.x, session.player.y = home_start
        game.act_move(session, {"dx": outward[0], "dy": outward[1]})

        assert session.level.region_id == region_id
        assert (session.player.x, session.player.y) == region_entry

        home_side = session.level.home_side
        return_step = side_steps[home_side]
        game.act_move(session, {"dx": return_step[0], "dy": return_step[1]})

        assert session.level is game.world
        assert (session.player.x, session.player.y) == home_start


def test_region_state_reports_region_identity(game, session):
    session.view["current"] = game.get_region("desert")
    session.player.x, session.player.y = session.level.player_start

    state = game.build_state(session)

    assert state["level"]["region_id"] == "desert"
    assert state["level"]["place_name"] == "Пылающие пески"
    assert state["level"]["w"] == state["level"]["h"] == 240






def test_quarry_mining_improves_with_depth_and_can_find_crystals(
    game, session, monkeypatch,
):
    quarry = game.get_region("quarry")
    quarry.entities.clear()
    session.view["current"] = quarry
    session.player.equipped_tool = "pickaxe"
    session.player.y = 120

    roll = [0.50]
    monkeypatch.setattr(server_module.RNG, "random", lambda: roll[0])
    monkeypatch.setattr(
        server_module.RNG, "randint", lambda low, _high: low,
    )

    for distance, value, expected_item in (
        (38, 0.50, "stone"),
        (88, 0.10, "iron_ore"),
        (158, 0.05, "crystal"),
    ):
        if quarry.home_side == "east":
            x, y, dx, dy = quarry.w - 2 - distance, 120, -1, 0
        elif quarry.home_side == "west":
            x, y, dx, dy = 1 + distance, 120, 1, 0
        elif quarry.home_side == "south":
            x, y, dx, dy = 120, quarry.h - 2 - distance, 0, -1
        else:
            x, y, dx, dy = 120, 1 + distance, 0, 1

        session.player.x, session.player.y = x - dx, y - dy
        quarry.grid[y][x] = server_module.config.ROCK
        roll[0] = value
        before = session.player.inventory.count(expected_item)

        assert server_module.use_tool(session.view, dx, dy)
        assert quarry.grid[y][x] == server_module.config.CAVE
        assert session.player.inventory.count(expected_item) == before + 1


@pytest.mark.parametrize(
    ("armor_id", "defense"),
    [("leather_armor", 1), ("chainmail", 2), ("crystal_plate", 3)],
)
def test_equipped_armor_reduces_incoming_damage(game, session, monkeypatch, armor_id, defense):
    player = session.player
    player.inventory.add(armor_id)
    game.act_equip(session, {"item": armor_id})
    assert player.equipped_armor == armor_id

    monkeypatch.setattr(server_module.RNG, "randint", lambda _low, _high: 6)
    attacker = SimpleNamespace(atk=(6, 6), weapon=0, skills={})
    before = player.hp

    damage = server_module.hit(attacker, player)

    assert damage == 6 - defense
    assert player.hp == before - damage


def test_selling_last_equipped_armor_unequips_it(session):
    player = session.player
    player.inventory.add("leather_armor")
    player.equipped_armor = "leather_armor"

    message = server_module.sell_item({"player": player}, "leather_armor", 1)

    assert message.startswith("Продано: Кожаный доспех")
    assert player.equipped_armor is None
    assert player.inventory.count("leather_armor") == 0


def test_armor_merchant_sells_armor_items_by_shop_tier(session):
    npc = SimpleNamespace(shop_category="armor", village=1)

    offers = server_module.GameServer.merchant_offers(npc, session.player)
    offer_ids = {offer["id"] for offer in offers}

    assert "leather_armor" in offer_ids
    assert "chainmail" in offer_ids
    assert "crystal_plate" not in offer_ids
    assert "__upgrade_armor__" not in offer_ids
    assert server_module.GameServer.merchant_item_allowed(npc, "chainmail")
    assert not server_module.GameServer.merchant_item_allowed(npc, "sword")


def test_player_state_exposes_equipped_armor_and_defense(game, session):
    session.player.inventory.add("chainmail")
    session.player.equipped_armor = "chainmail"

    state = game.build_state(session)

    assert state["me"]["armor"] == "chainmail"
    assert state["me"]["armor_defense"] == 2


def test_all_buyable_items_sell_for_no_more_than_their_buy_price():
    from data import SELL_PRICES

    for item_id, info in server_module.ITEMS.items():
        if "price" not in info:
            continue
        buy_price = info["price"]
        sell_price = SELL_PRICES.get(
            item_id, max(1, info.get("price", 2) // 2),
        )
        assert sell_price <= buy_price, (
            f"{item_id}: sells for {sell_price}, buys for {buy_price}"
        )

    assert SELL_PRICES["wheat"] == 2


@pytest.mark.parametrize(
    ("rank", "expected_cost"),
    [(0, 40), (1, 70), (2, 100)],
)
def test_weapon_upgrade_costs_are_40_70_and_100(session, rank, expected_cost):
    session.player.weapon = rank

    assert server_module.weapon_upgrade_cost(session.player) == expected_cost


def test_weapon_upgrade_stops_at_plus_three_without_spending_gold(session):
    player = session.player
    player.inventory.set("gold", 210)

    for expected_rank, expected_cost in ((1, 40), (2, 70), (3, 100)):
        before = player.gold
        message = server_module.upgrade_weapon({"player": player})

        assert message == "Оружие улучшено: +1 к урону."
        assert player.weapon == expected_rank
        assert player.gold == before - expected_cost

    remaining_gold = player.gold
    message = server_module.upgrade_weapon({"player": player})

    assert "предел" in message.lower()
    assert player.weapon == server_module.MAX_WEAPON_UPGRADE
    assert player.gold == remaining_gold


def test_weapon_merchant_hides_upgrade_offer_at_maximum_rank(session):
    merchant = SimpleNamespace(shop_category="weapons", village=0)
    player = session.player

    player.weapon = server_module.MAX_WEAPON_UPGRADE - 1
    offers_before_cap = server_module.GameServer.merchant_offers(merchant, player)
    upgrade_offer = next(
        offer for offer in offers_before_cap
        if offer["id"] == "__upgrade_weapon__"
    )
    assert upgrade_offer["price"] == 100

    player.weapon = server_module.MAX_WEAPON_UPGRADE
    offers_at_cap = server_module.GameServer.merchant_offers(merchant, player)
    assert all(offer["id"] != "__upgrade_weapon__" for offer in offers_at_cap)


def test_early_quest_chain_grants_hatchet_then_pickaxe_before_wheat(game, session):
    player = session.player
    assert player.inventory.count("hatchet") == 0
    assert player.inventory.count("pickaxe") == 0

    # Complete the first quest and receive the tool needed to gather wood.
    server_module.quest_action(session.view)
    assert player.quest == "rats"
    player.quest_progress = server_module.QUESTS["rats"]["target"]
    server_module.quest_action(session.view)
    assert player.inventory.count("hatchet") == 1

    # Wood is now the next delivery quest; handing it in grants the pickaxe.
    server_module.quest_action(session.view)
    assert player.quest == "wood"
    player.inventory.add("wood", server_module.QUESTS["wood"]["target"])
    server_module.quest_action(session.view)
    assert player.inventory.count("wood") == 0
    assert player.inventory.count("pickaxe") == 1

    # Wheat follows only after both bootstrap gathering tools were awarded.
    server_module.quest_action(session.view)
    assert player.quest == "wheat"
    assert player.inventory.count("hatchet") == 1
    assert player.inventory.count("pickaxe") == 1
    assert player.gold == 55
