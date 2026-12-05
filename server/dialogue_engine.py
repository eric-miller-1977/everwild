"""Small data-driven dialogue engine shared by server-side NPC conversations."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_DIALOGUE_DIR = Path(__file__).resolve().parent / "dialogues"


@lru_cache(maxsize=32)
def load_dialogue(dialogue_id: str) -> dict:
    """Load one dialogue definition from the server/dialogues directory."""
    if not isinstance(dialogue_id, str) or not dialogue_id.isidentifier():
        raise ValueError("invalid dialogue id")
    path = _DIALOGUE_DIR / f"{dialogue_id}.json"
    with path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    if data.get("id") != dialogue_id:
        raise ValueError("dialogue id does not match its file")
    return data


def _choice_visible(choice: dict, context: dict | None) -> bool:
    condition = choice.get("when")
    return condition is None or bool((context or {}).get(condition, False))


def get_node(dialogue_id: str, node_id: str, context: dict | None = None) -> dict | None:
    """Return a node, filtering choices by optional server-provided context."""
    dialogue = load_dialogue(dialogue_id)
    nodes = dialogue.get("nodes", {})
    node = nodes.get(node_id) if isinstance(node_id, str) else None
    if not isinstance(node, dict):
        return None
    choices = node.get("choices", [])
    if not isinstance(node.get("text"), str) or not isinstance(choices, list):
        raise ValueError(f"malformed dialogue node: {node_id}")
    return {
        "dialogue_id": dialogue_id,
        "node": node_id,
        "text": node["text"],
        "choices": [
            {"id": choice["id"], "text": choice["text"]}
            for choice in choices
            if isinstance(choice, dict)
            and isinstance(choice.get("id"), str)
            and isinstance(choice.get("text"), str)
            and _choice_visible(choice, context)
        ],
    }


def get_choice(dialogue_id: str, node_id: str, choice_id: str,
               context: dict | None = None) -> dict:
    """Return a visible choice including its server-side effect metadata."""
    dialogue = load_dialogue(dialogue_id)
    node = dialogue.get("nodes", {}).get(node_id)
    if not isinstance(node, dict):
        raise ValueError("unknown dialogue node")
    for choice in node.get("choices", []):
        if (isinstance(choice, dict) and choice.get("id") == choice_id
                and _choice_visible(choice, context)):
            return choice
    raise ValueError("unknown dialogue choice")


def choose(dialogue_id: str, node_id: str, choice_id: str,
           context: dict | None = None) -> str | None:
    """Validate a visible choice and return its next node; None ends the dialogue."""
    dialogue = load_dialogue(dialogue_id)
    choice = get_choice(dialogue_id, node_id, choice_id, context)
    next_node = choice.get("next")
    if next_node is not None and next_node not in dialogue.get("nodes", {}):
        raise ValueError("dialogue points to an unknown node")
    return next_node


def start(dialogue_id: str, context: dict | None = None) -> dict:
    """Return the first node of a dialogue."""
    dialogue = load_dialogue(dialogue_id)
    return get_node(dialogue_id, dialogue.get("start"), context)
