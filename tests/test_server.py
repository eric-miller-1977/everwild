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
    assert {
        "t": "error",
        "code": "cooldown",
        "req_id": "cooldown-1",
        "retry_after": pytest.approx(session.writer.messages[0]["retry_after"]),
        "text": session.writer.messages[0]["text"],
    } == session.writer.messages[0]
    assert session.writer.messages[0]["retry_after"] > 0
    assert {"t": "ack", "req_id": "cooldown-1"} in session.writer.messages
