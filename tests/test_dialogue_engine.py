"""Tests for the data-driven NPC dialogue engine."""
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

from dialogue_engine import choose, get_node, load_dialogue, start  # noqa: E402


def test_elder_dialogue_starts_with_expected_choices():
    node = start("elder")
    assert node["node"] == "greeting"
    assert node["text"]
    assert [choice["id"] for choice in node["choices"]] == [
        "village", "work", "trouble", "road", "goodbye"
    ]


def test_choice_moves_to_requested_node():
    assert choose("elder", "greeting", "village") == "village"
    node = get_node("elder", "village")
    assert "поколений" in node["text"]


def test_dialogue_can_return_to_greeting():
    assert choose("elder", "trouble", "back") == "greeting"


def test_goodbye_ends_dialogue():
    assert choose("elder", "greeting", "goodbye") is None


def test_unknown_choice_is_rejected():
    import pytest
    with pytest.raises(ValueError, match="unknown dialogue choice"):
        choose("elder", "greeting", "grant_gold")


def test_unknown_node_is_not_returned():
    assert get_node("elder", "missing") is None

def test_context_hides_unavailable_quest_choices():
    node = get_node("elder", "trouble", {"caravan_available": True})
    ids = [choice["id"] for choice in node["choices"]]
    assert "accept_caravan" in ids
    assert "report_caravan" not in ids


def test_context_rejects_hidden_choice():
    import pytest
    with pytest.raises(ValueError, match="unknown dialogue choice"):
        choose("elder", "trouble", "report_caravan", {"caravan_available": True})


def test_context_shows_report_choice_after_trader_clue():
    node = get_node("elder", "trouble", {"caravan_ready": True})
    ids = [choice["id"] for choice in node["choices"]]
    assert "report_caravan" in ids
    assert "accept_caravan" not in ids


import pytest


@pytest.mark.parametrize("dialogue_id", ["guard", "crop_farmer", "herder", "resident"])
def test_villager_dialogues_have_valid_start_and_choices(dialogue_id):
    node = start(dialogue_id)
    assert node["node"] == "greeting"
    assert node["text"]
    assert len(node["choices"]) >= 3
    for choice in node["choices"]:
        next_node = choose(dialogue_id, "greeting", choice["id"])
        if next_node is not None:
            assert get_node(dialogue_id, next_node) is not None
        else:
            assert choice["id"] == "goodbye"


@pytest.mark.parametrize(
    "dialogue_id",
    [
        "elder", "guard", "crop_farmer", "herder", "resident",
        "quarry_guide", "city_guard", "city_official", "city_craftsman",
    ],
)
def test_every_dialogue_node_has_valid_choices_and_transitions(dialogue_id):
    dialogue = load_dialogue(dialogue_id)
    nodes = dialogue["nodes"]

    assert dialogue["start"] in nodes

    for node_id, definition in nodes.items():
        public_node = get_node(dialogue_id, node_id)
        assert public_node is not None
        assert public_node["text"]
        assert all(set(choice) == {"id", "text"} for choice in public_node["choices"])

        choice_ids = [choice["id"] for choice in definition["choices"]]
        assert len(choice_ids) == len(set(choice_ids))

        for choice in definition["choices"]:
            context = {choice["when"]: True} if choice.get("when") else None
            next_node = choose(dialogue_id, node_id, choice["id"], context)
            assert next_node is None or next_node in nodes


def test_invalid_dialogue_id_is_rejected():
    with pytest.raises(ValueError, match="invalid dialogue id"):
        load_dialogue("../elder")


def test_choice_from_unknown_node_is_rejected():
    with pytest.raises(ValueError, match="unknown dialogue node"):
        choose("elder", "missing", "goodbye")



def test_dialogue_cache_reloads_after_file_mtime_changes(tmp_path, monkeypatch):
    import json
    import os
    import dialogue_engine

    path = tmp_path / "editable.json"
    payload = {
        "id": "editable", "start": "greeting",
        "nodes": {"greeting": {"text": "old text", "choices": []}},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(dialogue_engine, "_DIALOGUE_DIR", tmp_path)
    monkeypatch.delenv("EVERWILD_RELOAD_DIALOGUES", raising=False)
    dialogue_engine.load_dialogue.cache_clear()

    assert dialogue_engine.load_dialogue("editable")["nodes"]["greeting"]["text"] == "old text"

    payload["nodes"]["greeting"]["text"] = "new text"
    path.write_text(json.dumps(payload), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    assert dialogue_engine.load_dialogue("editable")["nodes"]["greeting"]["text"] == "new text"
    dialogue_engine.load_dialogue.cache_clear()


def test_dialogue_reload_environment_flag_bypasses_cache(tmp_path, monkeypatch):
    import json
    import dialogue_engine

    path = tmp_path / "live.json"
    payload = {
        "id": "live", "start": "greeting",
        "nodes": {"greeting": {"text": "first", "choices": []}},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(dialogue_engine, "_DIALOGUE_DIR", tmp_path)
    monkeypatch.setenv("EVERWILD_RELOAD_DIALOGUES", "1")

    assert dialogue_engine.load_dialogue("live")["nodes"]["greeting"]["text"] == "first"
    payload["nodes"]["greeting"]["text"] = "second"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert dialogue_engine.load_dialogue("live")["nodes"]["greeting"]["text"] == "second"
    dialogue_engine.load_dialogue.cache_clear()



def test_city_dialogues_are_available_for_guards_officials_and_craftsmen():
    for dialogue_id in ("city_guard", "city_official", "city_craftsman"):
        node = start(dialogue_id)
        assert node["node"] == "greeting"
        assert node["text"]
        assert node["choices"]



def test_elder_work_choices_follow_ordinary_quest_state():
    available = get_node(
        "elder", "work", {"ordinary_quest_available": True},
    )
    assert "choose_quest" in [c["id"] for c in available["choices"]]
    board = get_node(
        "elder", "quest_board",
        {"ordinary_quest_available_rats": True},
    )
    assert "take_rats" in [c["id"] for c in board["choices"]]

    active = get_node(
        "elder", "work", {"ordinary_quest_active": True,
                          "ordinary_quest_incomplete": True},
    )
    active_ids = [c["id"] for c in active["choices"]]
    assert "quest_status" in active_ids
    assert "cancel_quest" in active_ids
    assert "complete_quest" not in active_ids

    ready = get_node(
        "elder", "work", {"ordinary_quest_active": True,
                          "ordinary_quest_ready": True},
    )
    ready_ids = [c["id"] for c in ready["choices"]]
    assert "quest_status" in ready_ids
    assert "complete_quest" in ready_ids
    assert "cancel_quest" not in ready_ids



@pytest.mark.parametrize(
    "dialogue_id",
    [
        "elder", "guard", "crop_farmer", "herder", "resident",
        "quarry_guide", "city_guard", "city_official", "city_craftsman",
    ],
)
def test_every_dialogue_node_is_reachable_with_all_declared_conditions(dialogue_id):
    dialogue = load_dialogue(dialogue_id)
    context = {
        choice["when"]: True
        for node in dialogue["nodes"].values()
        for choice in node.get("choices", [])
        if choice.get("when")
    }
    pending = [dialogue["start"]]
    visited = set()

    while pending:
        node_id = pending.pop()
        if node_id in visited:
            continue
        visited.add(node_id)
        node = get_node(dialogue_id, node_id, context)
        assert node is not None
        for choice in node["choices"]:
            next_node = choose(
                dialogue_id, node_id, choice["id"], context,
            )
            if next_node is not None:
                pending.append(next_node)

    assert visited == set(dialogue["nodes"])


def test_elder_work_menu_reports_when_all_ordinary_quests_are_done():
    node = get_node("elder", "work", {"ordinary_quests_finished": True})
    ids = [choice["id"] for choice in node["choices"]]
    assert "all_quests_done" in ids
    assert "choose_quest" not in ids
