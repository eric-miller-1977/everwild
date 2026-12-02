"""Unit tests for the network-only autonomous client agent."""
import sys
from pathlib import Path

CLIENT_DIR = Path(__file__).resolve().parents[1] / "client"
sys.path.insert(0, str(CLIENT_DIR))

from autoplay import AutoPlayer, DIRECTIONS  # noqa: E402


class DummyNet:
    def __init__(self):
        self.sent = []

    def send(self, **message):
        self.sent.append(message)


def make_agent(me, entities=None, rows=None):
    net = DummyNet()
    agent = AutoPlayer(net, "Bot", action_delay=0)
    agent.welcome = {
        "tiles": [
            {"id": 0, "walkable": True},
            {"id": 1, "walkable": False},
            {"id": 2, "walkable": False},
        ]
    }
    agent.state = {
        "dead": False,
        "level": {"w": 5, "h": 4},
        "me": {"x": 2, "y": 2, "hp": 20, "maxhp": 20,
               "weapon": "sword", "tool": None, **me},
        "entities": entities or [],
        "view": {"x0": 0, "y0": 0,
                 "rows": rows or ["     ", "     ", "aaaaa", "     "]},
    }
    return agent


def test_agent_attacks_visible_hostile_in_weapon_reach():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        entities=[{"x": 3, "y": 3, "hp": 5, "att": "hostile", "kind": "enemy"}],
    )

    assert agent.decide() == {"t": "attack", "angle": 45.0}


def test_agent_uses_healing_item_when_health_is_low():
    agent = make_agent({
        "hp": 5,
        "inventory": [["sword", 1], ["bread", 1], ["potion", 1]],
    })

    assert agent.decide() == {"t": "use", "item": "bread"}


def test_agent_equips_best_available_weapon():
    agent = make_agent({
        "inventory": [["sword", 1], ["king_blade", 1]],
    })

    assert agent.decide() == {"t": "equip", "item": "king_blade"}


def test_agent_equips_tool_before_gathering_adjacent_tree():
    # Tile id 1 is TREE; lowercase 'b' is a currently visible tile.
    agent = make_agent(
        {"inventory": [["sword", 1], ["hatchet", 1]]},
        rows=["     ", "     ", "aaab ", "     "],
    )

    assert agent.decide() == {"t": "equip", "item": "hatchet"}


def test_agent_uses_equipped_tool_on_adjacent_tree():
    agent = make_agent(
        {"tool": "hatchet", "inventory": [["sword", 1], ["hatchet", 1]]},
        rows=["     ", "     ", "aaab ", "     "],
    )

    assert agent.decide() == {"t": "tool", "dx": 1, "dy": 0}


def test_agent_respawns_when_dead():
    agent = make_agent({"hp": 0, "inventory": [["sword", 1]]})
    agent.state["dead"] = True

    assert agent.decide() == {"t": "respawn"}


def test_agent_probes_unknown_cell_when_it_reaches_exploration_frontier():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["     ", "     ", "  a  ", "     "],
    )

    step = agent._frontier_step()

    assert step in DIRECTIONS
