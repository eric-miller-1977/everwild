from testlab.agent import RandomAgent
from testlab.checks import check_state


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
