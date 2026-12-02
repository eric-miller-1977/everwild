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



def test_choice_exposes_server_side_effect_metadata():
    from dialogue_engine import get_choice

    choice = get_choice("elder", "trouble", "accept_rats")
    assert choice["next"] == "quest_accepted"
    assert choice["effect"] == {"type": "accept_quest", "quest_id": "rats"}
