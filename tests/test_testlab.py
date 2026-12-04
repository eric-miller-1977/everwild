"""Tests for the black-box Test Lab helpers and protocol client."""

import json
import sys
from pathlib import Path

# Keep imports reliable when pytest is launched via the standalone executable.
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from testlab.agent import CombatAgent, RandomAgent
from testlab.checks import check_state
from testlab.report import AgentMetrics, format_report
from testlab.runner import JsonlRecorder, build_parser, _state_summary


def make_state():
    return {
        "t": "state",
        "dead": False,
        "tick": 10,
        "level": {"w": 20, "h": 20, "name": "Test", "depth": 0},
        "view": {
            "x0": 4,
            "y0": 4,
            "rows": ["b" * 12 for _ in range(12)],
        },
        "entities": [],
        "players": [],
        "me": {
            "x": 10,
            "y": 10,
            "hp": 10,
            "maxhp": 10,
            "gold": 10,
            "kills": 0,
            "inventory": [["potion", 1], ["sword", 1]],
        },
    }


def make_welcome():
    return {
        "version": 1,
        "tiles": [
            {"id": 0, "glyph": ".", "walkable": False},
            {"id": 1, "glyph": ".", "walkable": True},
        ],
    }


def test_check_state_accepts_a_valid_client_snapshot():
    assert check_state(make_state()) == []


def test_check_state_reports_invalid_player_values():
    state = make_state()
    state["me"]["hp"] = 11
    state["me"]["gold"] = -1
    state["me"]["x"] = 20

    violations = check_state(state)

    assert any("me.hp" in item for item in violations)
    assert any("me.gold" in item for item in violations)
    assert any("me.x" in item for item in violations)


def test_check_state_reports_malformed_inventory():
    state = make_state()
    state["me"]["inventory"] = [["potion", -2], ["sword"]]

    violations = check_state(state)

    assert any("me.inventory[0]" in item for item in violations)
    assert any("me.inventory[1]" in item for item in violations)


def test_dead_agent_respawns():
    agent = RandomAgent(seed=1)
    state = make_state()
    state["dead"] = True
    state["me"]["hp"] = 0

    assert agent.choose_action(state, make_welcome()) == {"t": "respawn"}


def test_agent_selects_only_visible_walkable_unoccupied_moves():
    welcome = make_welcome()
    for seed in range(50):
        agent = RandomAgent(seed=seed)
        state = make_state()
        state["entities"] = [{"x": 11, "y": 10, "hp": 3, "kind": "enemy"}]
        action = agent.choose_action(state, welcome)
        if action["t"] != "move":
            continue

        dx, dy = action["dx"], action["dy"]
        assert max(abs(dx), abs(dy)) == 1
        target_x = state["me"]["x"] + dx
        target_y = state["me"]["y"] + dy
        assert (target_x, target_y) != (11, 10)
        row = state["view"]["rows"][target_y - state["view"]["y0"]]
        char = row[target_x - state["view"]["x0"]]
        assert "a" <= char <= "z"
        assert welcome["tiles"][ord(char) - ord("a")]["walkable"] is True


def test_agent_chooses_only_a_current_dialogue_choice():
    agent = RandomAgent(seed=2)
    agent.dialogue = {
        "kind": "npc",
        "choices": [{"id": "ask"}, {"id": "leave"}],
    }

    action = agent.choose_action(make_state(), make_welcome())

    assert action["t"] == "dialogue"
    assert action["choice"] in {"ask", "leave"}


def test_game_connection_handshake_and_matching_state_ack():
    import asyncio
    import json

    from testlab.protocol import GameConnection

    async def scenario():
        server_errors = []

        async def handle_client(reader, writer):
            try:
                hello = json.loads(await reader.readline())
                assert hello["t"] == "hello"
                writer.write(
                    (json.dumps({"t": "welcome", "version": 1}) + "\n"
                     + json.dumps({"t": "state", "tick": 0}) + "\n").encode("utf-8")
                )
                await writer.drain()

                action = json.loads(await asyncio.wait_for(reader.readline(), timeout=2))
                assert action["t"] == "wait"
                writer.write((json.dumps({
                    "t": "state",
                    "tick": 1,
                    "ack": action["req_id"],
                }) + "\n").encode("utf-8"))
                await writer.drain()
            except Exception as exc:
                server_errors.append(exc)
            finally:
                writer.close()
                await writer.wait_closed()

        tcp_server = await asyncio.start_server(handle_client, "127.0.0.1", 0)
        host, port = tcp_server.sockets[0].getsockname()[:2]
        connection = GameConnection(host, port, "Lab001")
        try:
            await connection.connect()
            assert connection.welcome["version"] == 1
            req_id = connection.next_request_id()
            messages = await connection.perform({"t": "wait"}, req_id)

            assert messages[-1]["t"] == "state"
            assert messages[-1]["ack"] == req_id
            assert connection.state["tick"] == 1
        finally:
            await connection.close()
            tcp_server.close()
            await tcp_server.wait_closed()

        assert server_errors == []

    asyncio.run(scenario())


def test_agent_metrics_track_observed_progress_and_action_attempts():
    metrics = AgentMetrics()
    metrics.observe_state(make_state())
    metrics.observe_action({"t": "move"})
    metrics.observe_action({"t": "attack"})
    metrics.observe_response(12.5)

    moved = make_state()
    moved["me"]["x"] = 11
    moved["me"]["kills"] = 1
    moved["entities"] = [
        {"x": 12, "y": 10, "name": "Wolf", "kind": "enemy", "hp": 3, "maxhp": 3},
        {"x": 9, "y": 10, "name": "Villager", "kind": "peaceful", "att": "friendly", "hp": 5, "maxhp": 5},
    ]
    metrics.observe_state(moved)
    metrics.observe_dialogue({"kind": "npc"})

    summary = metrics.summary()
    assert summary["unique_positions"] == 2
    assert summary["move_attempts"] == 1
    assert summary["attacks_attempted"] == 1
    assert summary["hostile_entities_seen"] == 1
    assert summary["npc_entities_seen"] == 1
    assert summary["npc_dialogue_packets"] == 1
    assert summary["kills_gained"] == 1
    assert summary["avg_ack_ms"] == 12.5


def test_agent_metrics_flag_only_obvious_no_progress_case():
    metrics = AgentMetrics()
    metrics.observe_state(make_state())
    for _ in range(5):
        metrics.observe_action({"t": "move"})

    assert metrics.summary()["movement_stalled"] is True


def test_human_report_labels_attempts_and_shows_agent_metrics():
    metrics = AgentMetrics()
    metrics.observe_state(make_state())
    metrics.observe_action({"t": "interact"})
    result = {
        "name": "Lab001",
        "connected": True,
        "actions": 1,
        "states": 1,
        "errors": 0,
        "violations": 0,
        "metrics": metrics.summary(),
    }

    report = format_report([result], 60.0)

    assert "ACTIVITY (attempted actions)" in report
    assert "Interact:" in report
    assert "Lab001" in report
    assert "not proof of success" in report


def test_jsonl_recorder_creates_parent_directory_and_writes_events(tmp_path):
    import asyncio

    async def scenario():
        path = tmp_path / "testlab-results" / "sample.jsonl"
        recorder = JsonlRecorder(path)
        try:
            await recorder.write("test_event", agent="Lab001", value=3)
        finally:
            recorder.close()

        records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        assert len(records) == 1
        assert records[0]["event"] == "test_event"
        assert records[0]["agent"] == "Lab001"
        assert records[0]["value"] == 3
        assert records[0]["time"]

    asyncio.run(scenario())


def test_testlab_does_not_expose_manual_record_path_option():
    args = build_parser().parse_args([])

    assert not hasattr(args, "record")



def test_state_summary_records_compact_visible_entity_details():
    state = make_state()
    state["entities"] = [
        {
            "name": "Wolf",
            "kind": "enemy",
            "x": 12,
            "y": 9,
            "hp": 3,
            "maxhp": 5,
            "att": "hostile",
            "angry": False,
        }
    ]

    summary = _state_summary(state)

    assert summary["entities"] == 1
    assert summary["visible_entities"] == [
        {
            "name": "Wolf",
            "kind": "enemy",
            "x": 12,
            "y": 9,
            "hp": 3,
            "maxhp": 5,
            "attitude": "hostile",
            "angry": False,
        }
    ]
    assert summary["visible_entities_truncated"] == 0


def test_state_summary_caps_large_visible_entity_lists():
    state = make_state()
    state["entities"] = [
        {"name": f"Entity{i}", "kind": "enemy", "x": i, "y": 1, "hp": 1, "maxhp": 1}
        for i in range(105)
    ]

    summary = _state_summary(state)

    assert summary["entities"] == 105
    assert len(summary["visible_entities"]) == 100
    assert summary["visible_entities_truncated"] == 5



def test_combat_agent_attacks_a_visible_adjacent_hostile():
    agent = CombatAgent(seed=1)
    state = make_state()
    state["entities"] = [
        {"name": "Wolf", "kind": "enemy", "x": 11, "y": 10, "hp": 5, "maxhp": 5}
    ]

    action = agent.choose_action(state, make_welcome())

    assert action["t"] == "attack"
    assert action["angle"] == 0.0


def test_combat_agent_moves_toward_a_visible_hostile_out_of_reach():
    agent = CombatAgent(seed=1)
    state = make_state()
    state["entities"] = [
        {"name": "Wolf", "kind": "enemy", "x": 14, "y": 10, "hp": 5, "maxhp": 5}
    ]

    action = agent.choose_action(state, make_welcome())

    assert action["t"] == "move"
    assert max(
        abs(14 - (state["me"]["x"] + action["dx"])),
        abs(10 - (state["me"]["y"] + action["dy"])),
    ) < 4


def test_combat_agent_uses_a_potion_when_health_is_low():
    agent = CombatAgent(seed=1)
    state = make_state()
    state["me"]["hp"] = 5

    assert agent.choose_action(state, make_welcome()) == {
        "t": "use",
        "item": "potion",
    }


def test_combat_metrics_measure_visible_damage_and_first_contact():
    metrics = AgentMetrics()
    before = make_state()
    before["entities"] = [
        {"name": "Wolf", "kind": "enemy", "x": 11, "y": 10, "hp": 5, "maxhp": 5}
    ]
    metrics.observe_state(before, elapsed_seconds=0.5)
    metrics.observe_action({"t": "attack"})

    after = make_state()
    after["entities"] = [
        {"name": "Wolf", "kind": "enemy", "x": 11, "y": 10, "hp": 2, "maxhp": 5}
    ]
    metrics.observe_state(after, elapsed_seconds=1.5)

    summary = metrics.summary()
    assert summary["attacks_hit"] == 1
    assert summary["attacks_missed"] == 0
    assert summary["damage_dealt"] == 3
    assert summary["first_hostile_after_seconds"] == 0.5


def test_combat_metrics_count_an_attack_without_observed_damage_as_missed():
    metrics = AgentMetrics()
    before = make_state()
    before["entities"] = [
        {"name": "Wolf", "kind": "enemy", "x": 11, "y": 10, "hp": 5, "maxhp": 5}
    ]
    metrics.observe_state(before, elapsed_seconds=0.0)
    metrics.observe_action({"t": "attack"})
    metrics.observe_state(before, elapsed_seconds=0.5)

    summary = metrics.summary()
    assert summary["attacks_hit"] == 0
    assert summary["attacks_missed"] == 1
    assert summary["damage_dealt"] == 0


def test_combat_metrics_can_mark_server_rejected_attack():
    metrics = AgentMetrics()
    metrics.observe_state(make_state())
    metrics.observe_action({"t": "attack"})
    metrics.reject_pending_attack()

    summary = metrics.summary()
    assert summary["attacks_rejected"] == 1
    assert summary["attacks_missed"] == 0


def test_testlab_parser_keeps_random_scenario_as_default():
    assert build_parser().parse_args([]).scenario == "random"
    assert build_parser().parse_args(["--scenario", "combat"]).scenario == "combat"



def test_combat_metrics_count_kills_and_account_for_last_visible_hp():
    metrics = AgentMetrics()
    before = make_state()
    before["entities"] = [
        {"name": "Wolf", "kind": "enemy", "x": 11, "y": 10, "hp": 2, "maxhp": 5}
    ]
    metrics.observe_state(before, elapsed_seconds=0.0)
    metrics.observe_action({"t": "attack"})

    after = make_state()
    after["me"]["kills"] = 1
    after["entities"] = []
    metrics.observe_state(after, elapsed_seconds=0.5)

    summary = metrics.summary()
    assert summary["attacks_hit"] == 1
    assert summary["damage_dealt"] == 2


def test_combat_report_includes_separate_outcome_metrics():
    metrics = AgentMetrics()
    metrics.observe_state(make_state())
    result = {
        "name": "Lab001",
        "connected": True,
        "actions": 1,
        "states": 1,
        "errors": 0,
        "violations": 0,
        "metrics": metrics.summary(),
    }

    report = format_report([result], 60.0, scenario="combat")

    assert "COMBAT OBSERVATIONS" in report
    assert "Attacks hit:" in report
    assert "No HP loss seen:" in report
    assert "Damage observed:" in report



def test_random_report_does_not_show_combat_only_metrics():
    metrics = AgentMetrics()
    metrics.observe_state(make_state())
    result = {
        "name": "Lab001",
        "connected": True,
        "actions": 0,
        "states": 1,
        "errors": 0,
        "violations": 0,
        "metrics": metrics.summary(),
    }

    report = format_report([result], 60.0)

    assert "COMBAT OBSERVATIONS" not in report
    assert "No HP loss seen:" not in report
    assert "Combat hit/no-damage" not in report
