"""Integration tests for server-authoritative NPC dialogue sessions."""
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


def make_mobile_guard(game, sessions):
    level = sessions[0].level
    occupied = game.occupied(level)
    directions = ((1, 0), (-1, 0), (0, 1), (0, -1))

    for y in range(1, level.h - 1):
        for x in range(1, level.w - 1):
            position = (x, y)
            if position in occupied or not server_module.walkable(level.grid, x, y):
                continue
            for dx, dy in directions:
                target = (x + dx, y + dy)
                if target in occupied or not server_module.walkable(
                    level.grid, *target,
                ):
                    continue
                guard = server_module.entities.Entity(
                    x, y, "G", "Стражник", 10, (0, 0), "", "peaceful",
                )
                guard.profession = "guard"
                guard.patrol_route = [target]
                guard.home_pos = target
                guard.work_pos = target
                level.entities.append(guard)
                return guard, target, (dx, dy)

    raise AssertionError("Could not find two adjacent free walkable cells")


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


def test_server_dialogue_survives_npc_displacement_after_conversation_starts():
    game, session, guard = make_dialogue_session()
    guard.profession = "guard"
    game.start_npc_dialogue(session, guard, "guard")

    # A separate world event may still displace an NPC; it must not discard
    # a response in a conversation that has already started.
    guard.x += 3
    game.act_dialogue(session, {"choice": "duty"})

    packet = session.writer.messages[-1]
    assert packet["t"] == "dialog"
    assert packet["dialogue_id"] == "guard"
    assert packet["node"] == "duty"
    assert session.dialogue_npc is guard
    assert session.dialogue_node == "duty"


def test_villager_stays_paused_until_all_players_finish_dialogue(monkeypatch):
    game, session, elder = make_dialogue_session()
    session.level.entities.remove(elder)
    second_session = game.join("DialogueGuest", FakeWriter(), 10, 8)
    guard, target, step = make_mobile_guard(game, [session, second_session])
    start = (guard.x, guard.y)

    village_globals = server_module.update_villagers.__globals__

    def deterministic_decision(entity, *args, **kwargs):
        if entity is guard:
            return SimpleNamespace(
                state=village_globals["PATROL"],
                target=target,
                step=step,
            )
        return SimpleNamespace(
            state=village_globals["IDLE"],
            target=(entity.x, entity.y),
            step=None,
        )

    class AlwaysMove:
        @staticmethod
        def random():
            return 0.0

    monkeypatch.setitem(
        village_globals, "decide_npc_action", deterministic_decision,
    )
    monkeypatch.setitem(village_globals, "RNG", AlwaysMove())

    game.start_npc_dialogue(session, guard, "guard")
    game.start_npc_dialogue(second_session, guard, "guard")

    # The villager keeps evaluating their AI, but dialogue blocks movement.
    game.tick()
    assert (guard.x, guard.y) == start
    assert guard.current_task == "разговаривает с игроком"

    # Ending one conversation must not release an NPC still talking to
    # another player.
    game.act_dialogue(session, {"choice": "__close__"})
    game.tick()
    assert (guard.x, guard.y) == start
    assert guard.current_task == "разговаривает с игроком"

    # Once the final conversation ends, the normal schedule resumes.
    game.act_dialogue(second_session, {"choice": "__close__"})
    game.tick()
    assert (guard.x, guard.y) == target
    assert guard.current_task == "дежурит и патрулирует"


@pytest.mark.parametrize("failure", ["dead", "removed"])
def test_server_ends_dialogue_if_npc_dies_or_leaves_level(failure):
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")

    if failure == "dead":
        elder.hp = 0
    else:
        session.level.entities.remove(elder)

    game.act_dialogue(session, {"choice": "village"})

    assert session.writer.messages[-1] == {
        "t": "dialog_end", "reason": "conversation_unavailable",
    }
    assert session.dialogue_npc is None
    assert session.dialogue_id is None
    assert session.dialogue_node is None

def test_elder_offers_and_accepts_caravan_story_quest():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "accept_caravan"})

    assert session.player.story_quest == {
        "id": "lost_caravan", "stage": "find_trader"
    }
    assert session.writer.messages[-1]["node"] == "caravan_accepted"


def test_trader_interaction_advances_caravan_quest():
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "accept_caravan"})

    # Procedural world generation may place other NPCs next to the player.
    # Keep this interaction test deterministic: the trader must be the only
    # selectable nearby entity.
    session.level.entities[:] = [
        entity for entity in session.level.entities
        if max(
            abs(entity.x - session.player.x),
            abs(entity.y - session.player.y),
        ) > 1
    ]
    trader = server_module.entities.Entity(
        session.player.x + 1, session.player.y, "T", "Торговец",
        10, (0, 0), "", "peaceful",
    )
    trader.profession = "trader"
    trader.current_task = "торгует на рынке"
    trader.schedule_target = (trader.x, trader.y)
    session.level.entities.append(trader)
    game.shared["day_phase"] = "day"

    game.act_interact(session, {})
    assert session.player.story_quest["stage"] == "report"


def test_reporting_caravan_completes_quest_and_rewards_player():
    game, session, elder = make_dialogue_session()
    session.player.story_quest = {"id": "lost_caravan", "stage": "report"}
    before_gold = session.player.gold
    before_level = session.player.level
    before_xp = session.player.xp

    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "trouble"})
    game.act_dialogue(session, {"choice": "report_caravan"})
    game.act_dialogue(session, {"choice": "complete_caravan"})

    assert session.player.story_quest is None
    assert "lost_caravan" in session.player.story_quests_done
    assert session.player.gold == before_gold + 50
    assert (session.player.level, session.player.xp) != (before_level, before_xp)

def test_story_quest_uses_separate_protocol_field():
    game, session, elder = make_dialogue_session()
    session.player.story_quest = {"id": "lost_caravan", "stage": "find_trader"}

    state = game.build_state(session)

    assert state["me"]["story_quest"]["id"] == "lost_caravan"
    assert state["me"]["story_quest"]["stage"] == "find_trader"
    assert state["me"]["story_quest"]["text"] == "Поговорить с торговцем"
    assert state["me"]["quest"] is None


@pytest.mark.parametrize("profession", ["guard", "crop_farmer", "herder", "resident"])
def test_interacting_with_villager_opens_profession_dialogue(profession):
    game, session, elder = make_dialogue_session()
    # Remove every nearby entity so procedural world generation cannot
    # change which target act_interact() selects.
    session.level.entities[:] = [
        entity for entity in session.level.entities
        if max(
            abs(entity.x - session.player.x),
            abs(entity.y - session.player.y),
        ) > 1
    ]
    villager = server_module.entities.Entity(
        session.player.x + 1, session.player.y, "V", "Житель",
        10, (0, 0), "", "peaceful",
    )
    villager.profession = profession
    session.level.entities.append(villager)

    game.act_interact(session, {})

    packet = session.writer.messages[-1]
    assert packet["t"] == "dialog"
    assert packet["kind"] == "npc"
    assert packet["dialogue_id"] == profession
    assert packet["node"] == "greeting"


@pytest.mark.parametrize("dialogue_id", ["guard", "crop_farmer", "herder", "resident"])
def test_every_villager_choice_completes_server_dialogue_flow(dialogue_id):
    """Exercise every reachable NPC choice through the server's dialogue protocol."""
    game, session, elder = make_dialogue_session()
    session.level.entities.remove(elder)

    npc = server_module.entities.Entity(
        session.player.x + 1, session.player.y, "V", "Житель",
        10, (0, 0), "", "peaceful",
    )
    npc.profession = dialogue_id
    session.level.entities.append(npc)

    dialogue = server_module.dialogue_engine.load_dialogue(dialogue_id)
    pending = [("greeting", [])]
    visited = set()

    while pending:
        node_id, path = pending.pop(0)
        if node_id in visited:
            continue
        visited.add(node_id)

        # Recreate the route from the greeting so each choice is tested from
        # the correct server-side node, not by calling the dialogue engine alone.
        game.start_npc_dialogue(session, npc, dialogue_id)
        for path_choice, expected_node in path:
            game.act_dialogue(session, {"choice": path_choice})
            packet = session.writer.messages[-1]
            assert packet["t"] == "dialog"
            assert packet["node"] == expected_node

        current_packet = session.writer.messages[-1]
        assert current_packet["node"] == node_id

        for choice in current_packet["choices"]:
            definitions = dialogue["nodes"][node_id]["choices"]
            definition = next(
                item for item in definitions if item["id"] == choice["id"]
            )

            # Each choice starts from the same node; the previous choice has
            # already advanced or ended that dialogue session.
            game.start_npc_dialogue(session, npc, dialogue_id)
            for path_choice, expected_node in path:
                game.act_dialogue(session, {"choice": path_choice})
                replayed = session.writer.messages[-1]
                assert replayed["t"] == "dialog"
                assert replayed["node"] == expected_node

            game.act_dialogue(session, {"choice": choice["id"]})
            packet = session.writer.messages[-1]

            if definition.get("next") is None:
                assert packet == {"t": "dialog_end", "reason": "finished"}
                assert session.dialogue_id is None
                assert session.dialogue_node is None
                assert session.dialogue_npc is None
            else:
                expected_node = definition["next"]
                assert packet["t"] == "dialog"
                assert packet["dialogue_id"] == dialogue_id
                assert packet["node"] == expected_node
                assert session.dialogue_node == expected_node
                pending.append((
                    expected_node,
                    path + [(choice["id"], expected_node)],
                ))

    assert visited == set(dialogue["nodes"])


@pytest.mark.parametrize("failure_point", ["choice", "node"])
def test_dialogue_load_oserror_is_logged_and_session_is_cleared(
    caplog, monkeypatch, failure_point,
):
    game, session, elder = make_dialogue_session()
    game.start_npc_dialogue(session, elder, "elder")

    def fail_load(*_args, **_kwargs):
        raise OSError("simulated dialogue file failure")

    if failure_point == "choice":
        monkeypatch.setattr(server_module.dialogue_engine, "get_choice", fail_load)
    else:
        monkeypatch.setattr(server_module.dialogue_engine, "get_node", fail_load)

    with caplog.at_level("ERROR", logger="server"):
        game.act_dialogue(session, {"choice": "village"})

    assert session.dialogue_id is None
    assert session.dialogue_node is None
    assert session.dialogue_npc is None
    assert any(
        "failed to load dialogue elder" in record.getMessage()
        and record.exc_info is not None
        for record in caplog.records
    )



def _open_elder_work_menu(game, session, elder):
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "work"})


def test_elder_offers_and_accepts_an_ordinary_quest():
    game, session, elder = make_dialogue_session()
    _open_elder_work_menu(game, session, elder)
    assert session.writer.messages[-1]["node"] == "work"

    game.act_dialogue(session, {"choice": "choose_quest"})
    assert session.writer.messages[-1]["node"] == "quest_board"
    game.act_dialogue(session, {"choice": "take_rats"})

    assert session.player.quest == "rats"
    assert session.player.quest_progress == 0
    assert session.writer.messages[-1]["node"] == "work_accepted"


def test_elder_can_check_ordinary_quest_without_cancelling_it():
    game, session, elder = make_dialogue_session()
    session.player.quest = "rats"
    session.player.quest_progress = 2
    _open_elder_work_menu(game, session, elder)

    game.act_dialogue(session, {"choice": "quest_status"})

    assert session.player.quest == "rats"
    assert session.player.quest_progress == 2
    assert session.writer.messages[-1]["node"] == "work"


def test_elder_can_turn_in_a_completed_ordinary_quest():
    game, session, elder = make_dialogue_session()
    session.player.quest = "rats"
    session.player.quest_progress = 5
    before_gold = session.player.gold
    _open_elder_work_menu(game, session, elder)

    game.act_dialogue(session, {"choice": "complete_quest"})

    assert session.player.quest is None
    assert "rats" in session.player.quests_done
    assert session.player.gold == before_gold + 20
    assert session.writer.messages[-1]["node"] == "work_completed"


def test_elder_can_cancel_an_incomplete_ordinary_quest():
    game, session, elder = make_dialogue_session()
    session.player.quest = "rats"
    session.player.quest_progress = 2
    _open_elder_work_menu(game, session, elder)

    game.act_dialogue(session, {"choice": "cancel_quest"})

    assert session.player.quest is None
    assert session.player.quest_progress == 0
    assert session.writer.messages[-1]["node"] == "work_cancelled"



@pytest.mark.parametrize(
    ("profession", "dialogue_id"),
    [
        ("quarry_guide", "quarry_guide"),
        ("city_guard", "city_guard"),
        ("city_captain", "city_guard"),
        ("city_gate_guard", "city_guard"),
        ("city_clerk", "city_official"),
        ("city_magistrate", "city_official"),
        ("city_scribe", "city_official"),
        ("city_blacksmith", "city_craftsman"),
        ("city_carpenter", "city_craftsman"),
        ("city_leatherworker", "city_craftsman"),
        ("city_alchemist", "city_craftsman"),
    ],
)
def test_interacting_with_city_and_quarry_professions_opens_their_dialogue(
    profession, dialogue_id,
):
    game, session, elder = make_dialogue_session()
    session.level.entities.clear()
    npc = server_module.entities.Entity(
        session.player.x + 1, session.player.y, "N", profession,
        10, (0, 0), "", "peaceful",
    )
    npc.profession = profession
    session.level.entities.append(npc)

    game.act_interact(session, {})

    packet = session.writer.messages[-1]
    assert packet["t"] == "dialog"
    assert packet["kind"] == "npc"
    assert packet["dialogue_id"] == dialogue_id
    assert packet["node"] == "greeting"


def test_elder_reports_when_all_ordinary_quests_are_finished():
    game, session, elder = make_dialogue_session()
    session.player.quests_done.update(server_module.QUESTS)
    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "work"})

    assert session.writer.messages[-1]["node"] == "work"
    choices = [c["id"] for c in session.writer.messages[-1]["choices"]]
    assert "all_quests_done" in choices
    assert "choose_quest" not in choices

    game.act_dialogue(session, {"choice": "all_quests_done"})
    assert session.writer.messages[-1]["node"] == "work_finished"


def test_elder_revalidates_quest_choices_against_current_player_state():
    game, session, elder = make_dialogue_session()
    _open_elder_work_menu(game, session, elder)
    game.act_dialogue(session, {"choice": "choose_quest"})
    assert "take_wheat" in [
        c["id"] for c in session.writer.messages[-1]["choices"]
    ]

    # Another event may change quest state after the client received the menu.
    session.player.quest = "rats"
    session.player.quest_progress = 0
    game.act_dialogue(session, {"choice": "take_wheat"})

    assert session.player.quest == "rats"
    assert session.writer.messages[-1]["t"] == "error"
    assert session.writer.messages[-1]["code"] == "invalid_dialogue_choice"


def test_ordinary_and_story_quests_can_progress_at_the_same_time():
    game, session, elder = make_dialogue_session()
    session.player.quest = "rats"
    session.player.story_quest = {
        "id": "lost_caravan", "stage": "find_trader",
    }

    context = game.dialogue_context(session)
    assert context["ordinary_quest_active"] is True
    assert context["caravan_active"] is True

    game.start_npc_dialogue(session, elder, "elder")
    game.act_dialogue(session, {"choice": "work"})
    assert "quest_status" in [
        c["id"] for c in session.writer.messages[-1]["choices"]
    ]
    game.act_dialogue(session, {"choice": "back"})
    game.act_dialogue(session, {"choice": "trouble"})
    assert "caravan_status" in [
        c["id"] for c in session.writer.messages[-1]["choices"]
    ]


ORDINARY_QUEST_IDS = tuple(server_module.QUEST_ORDER)


@pytest.mark.parametrize("expected_quest", ORDINARY_QUEST_IDS)
def test_elder_offers_every_uncompleted_ordinary_quest_for_selection(expected_quest):
    game, session, elder = make_dialogue_session()
    _open_elder_work_menu(game, session, elder)
    game.act_dialogue(session, {"choice": "choose_quest"})
    choices = [choice["id"] for choice in session.writer.messages[-1]["choices"]]
    assert f"take_{expected_quest}" in choices
    game.act_dialogue(session, {"choice": f"take_{expected_quest}"})
    assert session.player.quest == expected_quest


@pytest.mark.parametrize(
    "quest_id",
    [
        "rats", "wheat", "wood", "wolves", "goblins", "eggs",
        "bread", "ore", "chests", "bandits", "goblin_horde",
    ],
)
def test_elder_turns_in_every_completed_non_boss_quest(quest_id):
    game, session, elder = make_dialogue_session()
    quest = server_module.QUESTS[quest_id]
    session.player.quest = quest_id
    session.player.quest_progress = quest["target"]
    if quest.get("kind") == "deliver":
        session.player.inventory.add(quest["item"], quest["target"])
    before_gold = session.player.gold
    before_items = {
        item_id: session.player.inventory.count(item_id)
        for item_id in quest.get("reward_items", {})
    }
    _open_elder_work_menu(game, session, elder)

    game.act_dialogue(session, {"choice": "complete_quest"})

    assert session.player.quest is None
    assert quest_id in session.player.quests_done
    assert session.player.gold == before_gold + quest["reward"]
    for item_id, amount in quest.get("reward_items", {}).items():
        assert session.player.inventory.count(item_id) == before_items[item_id] + amount
    if quest.get("kind") == "deliver":
        assert session.player.inventory.count(quest["item"]) == 0
    assert session.writer.messages[-1]["node"] == "work_completed"


def test_boss_quest_completes_through_the_world_event_without_a_turn_in(
    monkeypatch,
):
    game, session, _elder = make_dialogue_session()
    boss = server_module.entities.Entity(
        session.player.x + 1, session.player.y, "G", "Король гоблинов",
        1, (0, 0), "поражает", "enemy",
    )
    session.level.entities.append(boss)
    session.player.quest = "boss"
    before_gold = session.player.gold
    boss_info = server_module.handle_kill.__globals__["TYPES"]["G"]
    ordinary_gold_drop = boss_info.get("gold", (0, 0))[0]

    class DeterministicLoot:
        @staticmethod
        def randint(low, _high):
            return low

        @staticmethod
        def random():
            return 1.0

    monkeypatch.setitem(
        server_module.handle_kill.__globals__, "RNG", DeterministicLoot,
    )
    server_module.handle_kill(session.view, boss)

    assert boss not in session.level.entities
    assert session.player.quest is None
    assert "boss" in session.player.quests_done
    assert session.player.gold == (
        before_gold + server_module.QUESTS["boss"]["reward"]
        + ordinary_gold_drop
    )


def test_kill_progress_unlocks_the_elder_turn_in_choice():
    game, session, elder = make_dialogue_session()
    session.player.quest = "rats"
    for index in range(server_module.QUESTS["rats"]["target"]):
        rat = server_module.entities.Entity(
            session.player.x + 1, session.player.y, "r", f"Крыса {index}",
            1, (0, 0), "бьёт", "enemy",
        )
        session.level.entities.append(rat)
        server_module.handle_kill(session.view, rat)

    _open_elder_work_menu(game, session, elder)
    choices = [c["id"] for c in session.writer.messages[-1]["choices"]]
    assert "complete_quest" in choices
    assert "cancel_quest" not in choices


def test_chest_progress_unlocks_the_elder_turn_in_choice():
    game, session, elder = make_dialogue_session()
    session.player.quest = "chests"
    for index in range(server_module.QUESTS["chests"]["target"]):
        chest = server_module.entities.Entity(
            session.player.x + index + 1, session.player.y,
            "C", f"Сундук {index}", 1, (0, 0), "", "chest",
        )
        chest.tier = 1
        session.level.entities.append(chest)
        server_module.open_chest(session.view, chest)

    _open_elder_work_menu(game, session, elder)
    choices = [c["id"] for c in session.writer.messages[-1]["choices"]]
    assert "complete_quest" in choices
    assert "cancel_quest" not in choices



def test_elder_quest_board_hides_completed_quests_but_keeps_other_choices():
    game, session, elder = make_dialogue_session()
    session.player.quests_done.update({"rats", "wheat"})
    _open_elder_work_menu(game, session, elder)
    game.act_dialogue(session, {"choice": "choose_quest"})
    choices = [choice["id"] for choice in session.writer.messages[-1]["choices"]]
    assert "take_rats" not in choices
    assert "take_wheat" not in choices
    assert "take_wood" in choices
    assert "take_wolves" in choices
