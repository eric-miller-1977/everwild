"""Integration tests for server-authoritative NPC dialogue sessions."""
import json
import sys
from pathlib import Path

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

    def write(self, data):
        self.messages.extend(json.loads(line) for line in data.decode().splitlines() if line)

    def close(self):
        pass


def make_dialogue_session():
    game = server_module.GameServer(tick=0.01)
    session = game.join("DialogueTester", FakeWriter(), 10, 8)
    elder = server_module.entities.Entity(
        session.player.x, session.player.y, "E", "Старейшина",
        10, (0, 0), "", "peaceful",
    )
    elder.profession = "elder"
    session.level.entities.append(elder)
    return game, session, elder


def test_server_starts_elder_dialogue_and_tracks_current_node():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    packet = session.writer.messages[-1]
    assert packet["t"] == "dialog"
    assert packet["dialogue_id"] == "elder"
    assert packet["node"] == "greeting"
    assert session.dialogue_npc is elder
    assert session.dialogue_node == "greeting"


def test_server_advances_only_after_valid_choice():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "village"})
    packet = session.writer.messages[-1]
    assert packet["t"] == "dialog"
    assert packet["node"] == "village"
    assert session.dialogue_node == "village"


def test_server_rejects_unknown_choice_without_advancing():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "give_me_gold"})
    packet = session.writer.messages[-1]
    assert packet["t"] == "error"
    assert packet["code"] == "invalid_dialogue_choice"
    assert session.dialogue_node == "greeting"

def test_server_can_continue_after_rejecting_unknown_choice():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "give_me_gold"})
    game.act_dialogue(session, {"choice": "village"})
    packet = session.writer.messages[-1]
    assert packet["t"] == "dialog"
    assert packet["node"] == "village"
    assert session.dialogue_node == "village"



def test_server_ends_dialogue_and_clears_session_state():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "goodbye"})
    assert session.writer.messages[-1] == {"t": "dialog_end", "reason": "finished"}
    assert session.dialogue_npc is None
    assert session.dialogue_id is None
    assert session.dialogue_node is None


def test_server_closes_dialogue_if_npc_is_no_longer_nearby():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    elder.x += 3
    game.act_dialogue(session, {"choice": "village"})
    assert session.writer.messages[-1]["t"] == "dialog_end"
    assert session.dialogue_npc is None



def test_elder_dialogue_accepts_first_quest():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "accept_rats"})

    assert session.player.quest == "rats"
    assert session.player.quest_progress == 0
    assert session.dialogue_node == "quest_accepted"
    assert any("Новое задание" in line for line in session.view["log"])


def test_elder_dialogue_does_not_replace_another_active_quest():
    game, session, elder = make_dialogue_session()
    session.player.quest = "wheat"
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "accept_rats"})

    assert session.writer.messages[-1]["t"] == "error"
    assert session.writer.messages[-1]["code"] == "quest_already_active"
    assert session.player.quest == "wheat"
    assert session.dialogue_node == "trouble"


def test_elder_dialogue_refuses_turn_in_before_objective_is_complete():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "accept_rats"})
    game.act_dialogue(session, {"choice": "complete_rats"})

    assert session.writer.messages[-1]["t"] == "error"
    assert session.writer.messages[-1]["code"] == "quest_not_complete"
    assert session.player.quest == "rats"
    assert session.dialogue_node == "quest_accepted"


def test_elder_dialogue_turns_in_completed_quest_and_grants_reward():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "accept_rats"})
    session.player.quest_progress = 5
    gold_before = session.player.gold
    potions_before = session.player.inventory.count("potion")
    game.act_dialogue(session, {"choice": "complete_rats"})

    assert session.player.quest is None
    assert "rats" in session.player.quests_done
    assert session.player.gold == gold_before + 20
    assert session.player.inventory.count("potion") == potions_before + 2
    assert session.dialogue_node == "quest_complete"
    assert any("Задание выполнено" in line for line in session.view["log"])


def test_elder_dialogue_does_not_offer_completed_quest_again():
    game, session, elder = make_dialogue_session()
    session.player.quests_done.add("rats")
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "accept_rats"})

    assert session.dialogue_node == "quest_complete"
    assert session.player.quest is None
