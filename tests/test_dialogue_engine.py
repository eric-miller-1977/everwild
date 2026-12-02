"""Tests for the data-driven NPC dialogue engine."""
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

from dialogue_engine import choose, get_node, start  # noqa: E402


def test_elder_dialogue_starts_with_expected_choices():
    node = start("elder")
    assert node["node"] == "greeting"
    assert node["text"]
    assert [choice["id"] for choice in node["choices"]] == [
        "village", "trouble", "road", "goodbye"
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
