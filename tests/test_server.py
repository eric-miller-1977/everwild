"""Focused unit tests for the network server.

Run from the repository root with:
    python -m pytest -q
"""
import json
import sys
from pathlib import Path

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
    # GameServer creates a fresh world and keeps all state in this instance.
    return server_module.GameServer(tick=0.01)


@pytest.fixture
def session(game):
    writer = FakeWriter()
    return game.join("Tester", writer, half_w=10, half_h=8)


def test_server_exposes_entity_module_for_server_side_helpers():
    assert server_module.entities.Entity is not None


def test_new_player_receives_only_the_normal_starting_inventory():
    player = server_module.Player(10, 10)

    assert player.gold == 10
    assert player.inventory.stacks() == [("potion", 1), ("sword", 1)]
    assert player.inventory.count("king_blade") == 0
    assert player.inventory.count("bow") == 0
    assert player.inventory.count("hatchet") == 0
    assert player.role is None


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("explorer", {"gold": 10, "potion": 3, "sword": 1,
                      "bow": 1, "arrow": 24}),
        ("hunter", {"gold": 10, "potion": 2, "sword": 1,
                    "bow": 1, "arrow": 40}),
        ("lumberjack", {"gold": 10, "potion": 2, "sword": 1,
                        "hatchet": 1}),
        ("miner", {"gold": 10, "potion": 2, "sword": 1,
                   "pickaxe": 1}),
    ],
)
def test_role_player_receives_only_its_profession_kit(role, expected):
    player = server_module.Player(10, 10, role=role)
    assert player.role == role
    assert player.gold == expected["gold"]
    expected_items = {item: count for item, count in expected.items()
                      if item != "gold"}
    assert dict(player.inventory.stacks()) == expected_items
    assert player.inventory.count("king_blade") == 0


def test_unknown_bot_role_is_rejected():
    with pytest.raises(ValueError, match="Неизвестная роль"):
        server_module.Player(10, 10, role="wizard")


def test_join_restores_existing_role_instead_of_reassigning_it(game):
    first = game.join("RoleKeeper", FakeWriter(), 10, 8, role="miner")
    player = first.player
    game.leave(first)
    restored = game.join("RoleKeeper", FakeWriter(), 10, 8, role="lumberjack")
    assert restored.player is player
    assert restored.player.role == "miner"
    assert restored.player.inventory.count("pickaxe") == 1
    assert restored.player.inventory.count("hatchet") == 0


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



def test_update_villagers_records_population_and_roles(game):
    profiler = server_module.ServerProfiler()
    expected = [
        entity for entity in game.world.entities
        if entity.hp > 0 and getattr(entity, "profession", None)
    ]

    server_module.update_villagers(game.shared, profiler)

    assert profiler.counters["villager_sample_ticks"] == 1
    assert profiler.counters["villager_population_sum"] == len(expected)
    role_total = sum(
        value for name, value in profiler.counters.items()
        if name.startswith("villager_role_") and name.endswith("_sum")
    )
    assert role_total == len(expected)



def test_server_sends_full_static_map_once_per_level(game, session):
    session.full_map_access = True
    session.writer.messages.clear()

    game.flush(session)

    messages = session.writer.messages
    map_events = [message for message in messages if message["t"] == "map"]
    assert len(map_events) == 1
    assert messages.index(map_events[0]) < next(
        index for index, message in enumerate(messages)
        if message["t"] == "state"
    )

    full_map = map_events[0]
    assert full_map["level"]["w"] == session.level.w
    assert full_map["level"]["h"] == session.level.h
    assert full_map["x0"] == full_map["y0"] == 0
    assert full_map["rows"] == [
        "".join(chr(97 + int(tile)) for tile in row)
        for row in session.level.grid
    ]

    session.dirty = True
    game.flush(session)
    assert not any(message["t"] == "map" for message in session.writer.messages)


def test_server_resends_full_static_map_after_level_change(game, session):
    session.full_map_access = True
    session.writer.messages.clear()
    game.flush(session)
    first_key = session.map_key_sent

    other_level = server_module.entities.Level(
        name="Test dungeon",
        grid=[[server_module.config.ROCK, server_module.config.CAVE],
              [server_module.config.CAVE, server_module.config.ROCK]],
        depth=1,
        is_dungeon=True,
    )
    session.view["current"] = other_level
    session.dirty = True
    session.writer.messages.clear()

    game.flush(session)

    map_events = [message for message in session.writer.messages
                  if message["t"] == "map"]
    assert len(map_events) == 1
    assert session.map_key_sent != first_key
    assert map_events[0]["level"]["name"] == "Test dungeon"
    assert map_events[0]["rows"] == ["cd", "dc"]



def test_regular_session_does_not_receive_full_static_map(game, session):
    session.writer.messages.clear()

    game.flush(session)

    assert not any(message["t"] == "map" for message in session.writer.messages)
