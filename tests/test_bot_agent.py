"""Unit tests for the standalone network-only bot agent."""
import queue
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from bot.agent import (AutoPlayer, BOT_NAMES, DIRECTIONS, action_delay_for,
                       parse_debug_categories, random_bot_name)  # noqa: E402


class DummyNet:
    def __init__(self):
        self.sent = []
        self.inbox = queue.Queue()
        self.closed = False

    def send(self, **message):
        self.sent.append(message)

    def close(self):
        self.closed = True


def make_agent(me, entities=None, rows=None, role='explorer'):
    net = DummyNet()
    agent = AutoPlayer(net, "Bot", action_delay=0, role=role)
    agent.welcome = {
        "tiles": [
            {"id": 0, "walkable": True},
            {"id": 1, "walkable": False},
            {"id": 2, "walkable": False},
            {"id": 5, "walkable": False},  # HOUSE
            {"id": 6, "walkable": True},   # DOOR
            {"id": 8, "walkable": True},   # FLOOR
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


def test_explorer_does_not_interrupt_travel_to_gather_resources():
    # The explorer starts with a complete debug inventory. Trees and rocks
    # are terrain to navigate around, not resource-gathering objectives.
    agent = make_agent(
        {"inventory": [["sword", 1], ["hatchet", 1], ["pickaxe", 1]]},
        rows=["     ", "     ", "aaab ", "     "],
    )

    action = agent.decide()

    assert action["t"] == "move"
    assert agent.current_goal.startswith("explore:")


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


def test_known_map_accumulates_cells_from_successive_viewports():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa"] * 4,
    )
    agent.state["level"] = {"name": "world", "w": 10, "h": 8}
    agent.state["view"] = {"x0": 0, "y0": 0, "rows": ["aaaaa"] * 4}

    first_cells, _ = agent._known_map()
    assert (0, 0) in first_cells
    assert (4, 3) in first_cells
    assert (9, 7) not in first_cells

    # The next server packet contains only the new viewport. Uppercase rows
    # represent terrain seen earlier but outside current visibility.
    agent.state["view"] = {"x0": 5, "y0": 4, "rows": ["AAAAA"] * 4}
    merged_cells, _ = agent._known_map()

    assert (0, 0) in merged_cells
    assert (4, 3) in merged_cells
    assert (9, 7) in merged_cells
    assert merged_cells[(9, 7)] == 0
    assert (5, 3) not in merged_cells


def test_known_maps_are_kept_separately_for_different_levels():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa"] * 4,
    )
    agent.state["level"] = {
        "name": "world", "depth": 0, "dungeon": False, "w": 5, "h": 4,
    }
    agent.state["view"] = {"x0": 0, "y0": 0, "rows": ["aaaaa"] * 4}
    world_cells, _ = agent._known_map()
    assert (0, 0) in world_cells
    world_key = agent.map_key

    agent.state["level"] = {
        "name": "dungeon", "depth": 1, "dungeon": True, "w": 5, "h": 4,
    }
    agent.state["view"] = {"x0": 2, "y0": 2, "rows": ["f"]}
    dungeon_cells, _ = agent._known_map()
    assert (0, 0) not in dungeon_cells
    assert dungeon_cells[(2, 2)] == 5

    agent.state["level"] = {
        "name": "world", "depth": 0, "dungeon": False, "w": 5, "h": 4,
    }
    agent.state["view"] = {"x0": 0, "y0": 0, "rows": ["aaaaa"] * 4}
    restored_cells, _ = agent._known_map()
    assert agent.map_key == world_key
    assert (0, 0) in restored_cells
    assert restored_cells[(2, 2)] == 0


def test_visible_tiles_are_not_counted_as_visited_until_entered():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa"] * 4,
    )
    agent._known_map()

    assert (0, 0) in agent.exploration_map.cells
    assert not agent.position_visits

    before = agent.state
    after = {
        **before,
        "me": {**before["me"], "x": 3, "y": 2},
    }
    agent._record_action_result(
        {"t": "move", "dx": 1, "dy": 0}, before, after,
    )

    assert agent.position_visits[(3, 2)] == 1
    assert agent.position_visits[(0, 0)] == 0


def test_fully_mapped_level_does_not_fall_back_to_wandering():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa"] * 4,
    )
    action = agent.decide()

    assert action == {"t": "wait"}
    assert agent.current_goal is None



def test_frontier_does_not_probe_diagonally_behind_house_wall():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=[
            "     ",
            " fff ",
            " fif ",
            " fg  ",
            "     ",
        ],
    )
    agent.state["level"]["h"] = 5
    agent.welcome["tiles"].extend([
        {"id": 5, "walkable": False},  # HOUSE
        {"id": 6, "walkable": True},   # DOOR
        {"id": 8, "walkable": True},   # FLOOR
    ])

    # The unknown cell at (3, 3) is diagonal and hidden behind the house wall.
    # The door at (2, 3) is the valid cardinal exit frontier.
    assert agent._frontier_step() == (0, 1)



def test_exploration_keeps_the_same_frontier_target_between_decisions():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )
    agent.state["level"] = {"w": 8, "h": 8}
    agent.state["view"]["rows"] = [
        "aaaaa", "aaaaa", "aaaaa", "aaaaa",
    ]

    first_step = agent._frontier_step()
    first_target = agent.exploration_target
    second_step = agent._frontier_step()

    assert first_target is not None
    assert agent.exploration_target == first_target
    assert second_step == first_step


def test_fallback_does_not_choose_occupied_neighbor():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        entities=[
            {"x": 3, "y": 2, "hp": 5},
            {"x": 2, "y": 3, "hp": 5},
            {"x": 1, "y": 2, "hp": 5},
            {"x": 2, "y": 1, "hp": 5},
        ],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    step = agent._fallback_step()

    assert step is not None
    assert (2 + step[0], 2 + step[1]) not in {
        (3, 2), (2, 3), (1, 2), (2, 1)
    }


def test_failed_move_is_temporarily_blocked_from_future_plans():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )
    before = agent.state
    after = {
        **before,
        "me": {**before["me"], "x": 2, "y": 2},
    }
    agent.navigator.routes["cached-route"] = {
        "position": (2, 2), "path": [(3, 2), (4, 2)],
    }
    agent.navigator.routes["unrelated-route"] = {
        "position": (2, 2), "path": [(2, 3), (2, 4)],
    }

    agent._record_action_result({"t": "move", "dx": 1, "dy": 0}, before, after)

    assert "cached-route" not in agent.navigator.routes
    assert "unrelated-route" in agent.navigator.routes
    assert (3, 2) in agent._blocked_cells()
    assert agent.stats["move_blocked"] == 1
    assert agent._fallback_step() != (1, 0)


def test_failed_move_reports_destination_category():
    def record_failure(agent):
        before = agent.state
        after = {
            **before,
            "me": {**before["me"], "x": 2, "y": 2},
        }
        agent._record_action_result(
            {"t": "move", "dx": 1, "dy": 0}, before, after
        )

    # The destination is outside the currently known map.
    unknown = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["     ", "     ", "  a  ", "     "],
    )
    record_failure(unknown)
    assert unknown.stats["move_blocked_unknown"] == 1

    # The destination is known, but its tile is not walkable.
    terrain = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa", "aaaaa", "aaaba", "aaaaa"],
    )
    record_failure(terrain)
    assert terrain.stats["move_blocked_terrain"] == 1

    # A living entity occupies an otherwise walkable destination.
    occupied = make_agent(
        {"inventory": [["sword", 1]]},
        entities=[{"x": 3, "y": 2, "hp": 5}],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )
    record_failure(occupied)
    assert occupied.stats["move_blocked_occupied"] == 1

    # Known walkable, unoccupied cells rejected by the server are unexpected.
    other = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )
    record_failure(other)
    assert other.stats["move_blocked_other"] == 1


def test_successful_move_is_counted_from_authoritative_position():
    agent = make_agent({"inventory": [["sword", 1]]})
    before = agent.state
    after = {
        **before,
        "me": {**before["me"], "x": 3, "y": 2},
    }

    agent._record_action_result({"t": "move", "dx": 1, "dy": 0}, before, after)

    assert agent.stats["move_succeeded"] == 1
    assert agent.position_visits[(3, 2)] == 1
    assert (3, 2) not in agent._blocked_cells()


def test_ranged_weapon_reach_matches_game_data():
    from bot.agent import RANGED_REACH

    assert RANGED_REACH == {"bow": 5, "crossbow": 6, "stone_weapon": 4}


def test_attack_miss_does_not_abandon_the_locked_target():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        entities=[{"name": "Goblin", "x": 4, "y": 2, "hp": 5,
                   "att": "hostile", "kind": "enemy"}],
    )
    target = agent.state["entities"][0]
    agent.pending_attack = {
        "target_name": "Goblin", "target_kind": "enemy",
        "target_x": 4, "target_y": 2, "target_hp": 5,
        "distance": 2.0, "weapon": "sword", "angle": 0.0,
        "player_hp": 20,
    }
    agent.packet_logs = ["В той стороне никого."]

    assert agent._nearest_hostile(agent.state["me"], [target]) is target
    agent._finish_combat_journal(agent.state)

    assert agent._nearest_hostile(agent.state["me"], [target]) is target
    assert agent.stats["attack_miss"] == 1


def test_first_discovered_hostile_is_selected_instead_of_nearest():
    agent = make_agent({"inventory": [["sword", 1]]})
    first = {
        "name": "Змея", "ch": "s", "x": 8, "y": 2, "hp": 3,
        "att": "hostile", "kind": "enemy",
    }
    nearer = {
        "name": "Волк", "ch": "w", "x": 3, "y": 2, "hp": 6,
        "att": "hostile", "kind": "enemy",
    }

    assert agent._nearest_hostile(agent.state["me"], [first, nearer]) is first


def test_locked_hostile_is_followed_when_another_enemy_moves_closer():
    agent = make_agent({"inventory": [["sword", 1]]})
    locked = {
        "name": "Змея", "ch": "s", "x": 5, "y": 2, "hp": 3,
        "att": "hostile", "kind": "enemy",
    }
    other = {
        "name": "Волк", "ch": "w", "x": 3, "y": 2, "hp": 6,
        "att": "hostile", "kind": "enemy",
    }
    assert agent._nearest_hostile(agent.state["me"], [locked, other]) is locked

    moved_locked = {**locked, "x": 6, "y": 2}
    selected = agent._nearest_hostile(
        agent.state["me"], [other, moved_locked]
    )

    assert selected is moved_locked


def test_locked_hostile_is_remembered_briefly_when_out_of_view():
    agent = make_agent({"inventory": [["sword", 1]]})
    first = {
        "name": "Змея", "ch": "s", "x": 8, "y": 2, "hp": 3,
        "att": "hostile", "kind": "enemy",
    }
    agent._nearest_hostile(agent.state["me"], [first])

    remembered = agent._nearest_hostile(agent.state["me"], [])

    assert remembered["_remembered"] is True
    assert (remembered["x"], remembered["y"]) == (8, 2)


def test_decide_attacks_the_first_discovered_target_when_it_is_in_reach():
    agent = make_agent(
        {"weapon": "sword", "inventory": [["sword", 1]]},
        entities=[
            {"name": "Змея", "ch": "s", "x": 3, "y": 2, "hp": 3,
             "att": "hostile", "kind": "enemy"},
            {"name": "Волк", "ch": "w", "x": 2, "y": 3, "hp": 6,
             "att": "hostile", "kind": "enemy"},
        ],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    action = agent.decide()

    assert action == {"t": "attack", "angle": 0.0}
    assert agent.combat_target_signature == ("Змея", "enemy", "s")


def test_confirmed_kill_releases_the_locked_hostile():
    agent = make_agent({"inventory": [["sword", 1]]})
    target = {
        "name": "Змея", "ch": "s", "x": 3, "y": 2, "hp": 3,
        "att": "hostile", "kind": "enemy",
    }
    agent._nearest_hostile(agent.state["me"], [target])
    agent.pending_attack = {
        "target_name": "Змея", "target_x": 3, "target_y": 2,
        "target_hp": 3, "player_kills": 0,
    }

    after = {**agent.state, "me": {**agent.state["me"], "kills": 1},
             "entities": []}
    agent._finish_combat_journal(after)

    assert agent.combat_target_signature is None


def test_combat_action_pacing_uses_server_cooldowns_for_visible_hostiles():
    assert action_delay_for("move", 0.5, hostile_visible=True) == 0.12
    assert action_delay_for("attack", 0.5, hostile_visible=True) == 0.45
    assert action_delay_for("move", 0.5, hostile_visible=False) == 0.5
    assert action_delay_for("attack", 0.1, hostile_visible=False) == 0.45


def test_fallback_keeps_a_waypoint_instead_of_randomizing_each_step():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        rows=["aaaaaaa"] * 7,
    )
    agent.state["level"] = {"w": 7, "h": 7}
    agent.state["me"].update({"x": 3, "y": 3})
    agent.position_visits[(3, 3)] = 3
    for dx, dy in DIRECTIONS:
        agent.position_visits[(3 + dx, 3 + dy)] = 2

    first_step = agent._fallback_step()
    waypoint = agent.roam_target

    assert first_step is not None
    assert waypoint is not None
    assert waypoint != (3, 3)

    agent.state["me"]["x"] += first_step[0]
    agent.state["me"]["y"] += first_step[1]
    agent._fallback_step()

    assert agent.roam_target == waypoint
    assert ("roam", waypoint) in agent.navigator.routes


def test_bot_keeps_fighting_at_quarter_health_when_a_hostile_is_adjacent():
    agent = make_agent(
        {"hp": 5, "maxhp": 20,
         "inventory": [["sword", 1], ["bread", 1], ["potion", 1]]},
        entities=[{"name": "Goblin", "x": 3, "y": 2, "hp": 8,
                   "att": "hostile", "kind": "enemy"}],
    )

    assert agent.decide() == {"t": "attack", "angle": 0.0}
    assert agent.current_goal.startswith("combat:")


def test_utility_ai_keeps_current_goal_when_scores_are_close():
    agent = make_agent({"inventory": [["sword", 1]]})
    first = [
        {"key": "combat:goblin", "name": "combat", "score": 70,
         "action": {"t": "attack", "angle": 0}},
        {"key": "explore:frontier", "name": "explore", "score": 31,
         "action": {"t": "move", "dx": 1, "dy": 0}},
    ]
    agent._choose_goal(first)

    close_scores = [
        {"key": "combat:goblin", "name": "combat", "score": 65,
         "action": {"t": "attack", "angle": 0}},
        {"key": "explore:frontier", "name": "explore", "score": 70,
         "action": {"t": "move", "dx": 1, "dy": 0}},
    ]

    chosen = agent._choose_goal(close_scores)

    assert chosen["key"] == "combat:goblin"


def test_visible_hostile_preempts_a_close_hunting_goal():
    agent = make_agent({"inventory": [["sword", 1]]})
    agent.current_goal = "hunt:Deer:4:2"
    candidates = [
        {"key": "combat:snake", "name": "combat", "score": 66,
         "action": {"t": "move", "dx": 1, "dy": 0}},
        {"key": "hunt:Deer:4:2", "name": "hunt", "score": 62,
         "action": {"t": "move", "dx": 0, "dy": 1}},
    ]

    chosen = agent._choose_goal(candidates)

    assert chosen["name"] == "combat"
    assert agent.current_goal == "combat:snake"


def test_bot_does_not_pause_to_heal_minor_damage_during_a_fight():
    agent = make_agent(
        {"hp": 10, "maxhp": 20, "weapon": "sword",
         "inventory": [["sword", 1], ["bread", 1], ["potion", 1]]},
        entities=[{
            "name": "Змея", "x": 4, "y": 2, "hp": 3,
            "att": "hostile", "kind": "enemy",
        }],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    action = agent.decide()

    assert action == {"t": "move", "dx": 1, "dy": 0}
    assert agent.current_goal.startswith("combat:")


def test_bot_attacks_instead_of_healing_when_a_hostile_is_in_reach():
    agent = make_agent(
        {"hp": 5, "maxhp": 20, "weapon": "sword",
         "inventory": [["sword", 1], ["potion", 1]]},
        entities=[{
            "name": "Змея", "x": 3, "y": 2, "hp": 3,
            "att": "hostile", "kind": "enemy",
        }],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    assert agent.decide() == {"t": "attack", "angle": 0.0}
    assert agent.current_goal.startswith("combat:")


def test_bot_uses_healing_only_at_critical_health_when_hostile_is_visible():
    agent = make_agent(
        {"hp": 2, "maxhp": 20, "weapon": "sword",
         "inventory": [["sword", 1], ["potion", 1]]},
        entities=[{
            "name": "Змея", "x": 4, "y": 2, "hp": 3,
            "att": "hostile", "kind": "enemy",
        }],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    assert agent.decide() == {"t": "use", "item": "potion"}
    assert agent.current_goal == "survival"


def test_escape_from_house_is_not_replaced_by_distant_combat_chase():
    agent = make_house_agent(entities=[{
        "name": "Змея", "x": 6, "y": 2, "hp": 3,
        "att": "hostile", "kind": "enemy",
    }])

    agent.decide()

    assert agent.current_goal == "escape:interior"


def test_low_health_bot_still_approaches_a_hostile_snake_without_healing():
    agent = make_agent(
        {"hp": 3, "maxhp": 20, "weapon": "sword",
         "inventory": [["sword", 1]]},
        entities=[{
            "name": "Змея", "x": 4, "y": 2, "hp": 3,
            "att": "hostile", "kind": "enemy",
        }],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )
    agent.current_goal = "explore:frontier"

    action = agent.decide()

    assert action == {"t": "move", "dx": 1, "dy": 0}
    assert agent.current_goal.startswith("combat:")


def test_utility_ai_exposes_goal_scores_for_diagnostics():
    agent = make_agent({"inventory": [["sword", 1]]})

    agent.decide()

    assert agent.current_goal is not None
    assert agent.goal_scores
    assert all(isinstance(score, float) for score in agent.goal_scores.values())


def test_stone_weapon_is_only_selected_when_ammunition_exists():
    agent = make_agent({"inventory": [["stone_weapon", 1]]})

    assert agent._best_weapon(agent._inventory(agent.state["me"])) is None

    agent.state["me"]["inventory"].append(["stone", 3])

    assert agent._best_weapon(agent._inventory(agent.state["me"])) == "stone_weapon"


def test_utility_ai_does_not_prioritize_gathering_when_resource_stack_is_full():
    agent = make_agent(
        {"tool": "hatchet", "inventory": [["sword", 1], ["hatchet", 1],
                                           ["wood", 30]]},
        rows=["     ", "     ", "aaab ", "     "],
    )

    agent.decide()

    assert agent.current_goal != "resource:3:2"



def test_combat_goal_equips_best_weapon_before_engaging():
    agent = make_agent(
        {"weapon": "sword",
         "inventory": [["sword", 1], ["bow", 1], ["arrow", 5]]},
        entities=[{"name": "Goblin", "x": 4, "y": 2, "hp": 8,
                   "att": "hostile", "kind": "enemy"}],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    assert agent.decide() == {"t": "equip", "item": "bow"}
    assert agent.current_goal.startswith("combat:")



def test_agent_moves_toward_hostile_outside_melee_reach():
    agent = make_agent(
        {"weapon": "sword", "inventory": [["sword", 1]]},
        entities=[{"name": "Goblin", "x": 4, "y": 2, "hp": 8,
                   "att": "hostile", "kind": "enemy"}],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    action = agent.decide()

    assert action["t"] == "move"
    assert (action["dx"], action["dy"]) == (1, 0)
    assert agent.current_goal.startswith("combat:")


def test_agent_attacks_with_ranged_weapon_inside_its_reach():
    agent = make_agent(
        {"weapon": "bow", "inventory": [["bow", 1], ["arrow", 3]]},
        entities=[{"name": "Goblin", "x": 6, "y": 2, "hp": 8,
                   "att": "hostile", "kind": "enemy"}],
    )

    assert agent.decide() == {"t": "attack", "angle": 0.0}


def test_agent_moves_toward_target_beyond_ranged_weapon_reach():
    agent = make_agent(
        {"weapon": "bow", "inventory": [["bow", 1], ["arrow", 3]]},
        entities=[{"name": "Goblin", "x": 8, "y": 2, "hp": 8,
                   "att": "hostile", "kind": "enemy"}],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    agent.state["level"]["w"] = 10
    agent.state["view"]["rows"] = ["a" * 10 for _ in range(4)]

    action = agent.decide()

    assert action["t"] == "move"
    assert agent.current_goal.startswith("combat:")


def test_agent_does_not_choose_ranged_weapon_without_ammunition():
    agent = make_agent({
        "inventory": [["bow", 1], ["sword", 1]],
    })

    assert agent._best_weapon(agent._inventory(agent.state["me"])) == "sword"


def test_agent_equips_usable_fallback_weapon_when_equipped_bow_has_no_arrows():
    agent = make_agent(
        {"weapon": "bow", "inventory": [["bow", 1], ["sword", 1]]},
        entities=[{"name": "Goblin", "x": 6, "y": 2, "hp": 8,
                   "att": "hostile", "kind": "enemy"}],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    assert agent.decide() == {"t": "equip", "item": "sword"}


def test_agent_ignores_non_hostile_entities_when_selecting_combat_target():
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        entities=[
            {"name": "Chest", "x": 3, "y": 2, "hp": 10,
             "att": "hostile", "kind": "chest"},
            {"name": "Cow", "x": 3, "y": 3, "hp": 10,
             "att": "hostile", "kind": "livestock"},
            {"name": "Goblin", "x": 4, "y": 2, "hp": 8,
             "att": "hostile", "kind": "enemy"},
        ],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    target = agent._nearest_hostile(
        agent.state["me"], agent.state["entities"]
    )

    assert target["name"] == "Goblin"


def test_agent_does_not_consume_healing_item_when_health_is_high():
    agent = make_agent({
        "hp": 19,
        "maxhp": 20,
        "inventory": [["sword", 1], ["bread", 1]],
    })

    action = agent.decide()

    assert action["t"] != "use"
    assert agent.current_goal != "survival"


def test_agent_prefers_combat_over_exploration_when_hostile_is_visible():
    agent = make_agent(
        {"weapon": "sword", "inventory": [["sword", 1]]},
        entities=[{"name": "Goblin", "x": 3, "y": 2, "hp": 8,
                   "att": "hostile", "kind": "enemy"}],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
    )

    action = agent.decide()

    assert action == {"t": "attack", "angle": 0.0}
    assert agent.current_goal.startswith("combat:")


def test_debug_categories_parse_comma_separated_values():
    assert parse_debug_categories("combat, movement") == frozenset({"combat", "movement"})


def test_debug_categories_all_expands_every_category():
    assert parse_debug_categories("all") == frozenset({
        "goal", "movement", "combat", "survival", "exploration", "inventory",
    })


def test_debug_categories_reject_unknown_values():
    import pytest

    with pytest.raises(ValueError, match="unknown debug categories"):
        parse_debug_categories("combat,typo")



def test_random_bot_name_is_one_of_the_available_single_word_names():
    name = random_bot_name()

    assert name in BOT_NAMES
    assert " " not in name


def test_agent_rejects_incompatible_protocol_version():
    net = DummyNet()
    net.inbox.put({"t": "welcome", "version": 999})
    net.inbox.put({"t": "state", "me": {"x": 1, "y": 1}})
    agent = AutoPlayer(net, "Bot", action_delay=0)

    assert agent.run() == 2
    assert net.closed



def make_house_agent(entities=None):
    agent = make_agent(
        {"inventory": [["sword", 1]]},
        entities=entities,
        rows=[
            "aaaaaaa",
            "affffaa",
            "afiigaa",
            "affffaa",
            "aaaaaaa",
        ],
    )
    agent.state["level"] = {"w": 7, "h": 5, "dungeon": False}
    agent.state["me"].update({"x": 2, "y": 2})
    return agent


def test_bot_routes_from_house_interior_to_the_door_then_outside():
    agent = make_house_agent()

    first_action = agent.decide()

    assert first_action == {"t": "move", "dx": 1, "dy": 0}
    assert agent.current_goal == "escape:interior"
    assert agent.behavior_state == "escape_interior"

    # The authoritative state moves one tile farther through the room.
    agent.state["me"]["x"] = 3
    second_action = agent.decide()
    assert second_action == {"t": "move", "dx": 1, "dy": 0}

    # From the door tile, the bot takes the cell immediately outside.
    agent.state["me"]["x"] = 4
    third_action = agent.decide()
    assert third_action == {"t": "move", "dx": 1, "dy": 0}

    # Once outside, the escape behavior is cleared.
    agent.state["me"]["x"] = 5
    assert agent._interior_escape_step() is None
    assert agent.escape_room is None
    assert agent.behavior_state == "normal"


def test_bot_waits_instead_of_walking_through_an_entity_blocking_the_exit():
    agent = make_house_agent(entities=[{"x": 5, "y": 2, "hp": 5}])

    action = agent.decide()

    assert action == {"t": "wait"}
    assert agent.current_goal == "escape:interior"


def test_bot_does_not_treat_dungeon_floor_as_a_house_interior():
    agent = make_house_agent()
    agent.state["level"]["dungeon"] = True

    assert agent._interior_escape_step() is None
    assert agent.escape_room is None
    assert agent.behavior_state == "normal"


def test_agent_sends_state_and_server_logs_to_optional_viewer():
    class RecordingViewer:
        def __init__(self):
            self.frames = 0
            self.last_state = None

        def draw(self, current_agent):
            self.frames += 1
            self.last_state = current_agent.state

    net = DummyNet()
    viewer = RecordingViewer()
    agent = AutoPlayer(net, "Bot", action_delay=0, viewer=viewer)
    net.inbox.put({"t": "welcome", "version": 1})
    net.inbox.put({"t": "log", "lines": ["Ты бьёшь: волк -3", "Получено: мясо"]})
    state = {"t": "state", "me": {"x": 4, "y": 5, "hp": 12, "maxhp": 20}}
    net.inbox.put(state)

    assert agent._wait_for_state(timeout=0.2) is True
    assert agent.state is state
    assert viewer.last_state is state
    assert viewer.frames >= 1
    assert list(agent.recent_logs) == ["Ты бьёшь: волк -3", "Получено: мясо"]


def test_agent_viewer_stop_request_is_checked_while_waiting():
    class StopViewer:
        def draw(self, current_agent):
            current_agent.stop_requested = True

    agent = AutoPlayer(DummyNet(), "Bot", action_delay=0, viewer=StopViewer())

    assert agent._wait_for_state(timeout=0.5) is False
    assert agent.stop_requested is True


def test_agent_routes_diagnostic_output_to_viewer_instead_of_stdout(capsys):
    class RecordingViewer:
        def __init__(self):
            self.frames = 0

        def draw(self, current_agent):
            self.frames += 1

    viewer = RecordingViewer()
    agent = AutoPlayer(
        DummyNet(), "Bot", action_delay=0,
        debug_categories={"movement"}, viewer=viewer,
    )

    agent._debug("movement", "blocked tile")
    agent._emit("server event")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert list(agent.recent_logs) == [
        "[debug:movement] blocked tile", "server event",
    ]
    assert viewer.frames >= 2



def test_lumberjack_selects_tree_work_instead_of_roaming():
    agent = make_agent(
        {"inventory": [["sword", 1], ["hatchet", 1]]},
        rows=["     ", "     ", "aaab ", "     "],
        role="lumberjack",
    )
    assert agent.decide() == {"t": "equip", "item": "hatchet"}
    assert agent.current_goal.startswith("profession:lumberjack:")


def test_miner_selects_rock_work_instead_of_roaming():
    agent = make_agent(
        {"inventory": [["sword", 1], ["pickaxe", 1]]},
        rows=["     ", "     ", "aaac ", "     "],
        role="miner",
    )
    assert agent.decide() == {"t": "equip", "item": "pickaxe"}
    assert agent.current_goal.startswith("profession:miner:")


def test_hunter_selects_wild_prey_and_equips_bow():
    agent = make_agent(
        {"inventory": [["sword", 1], ["bow", 1], ["arrow", 20]]},
        entities=[{
            "name": "Deer", "x": 4, "y": 2, "hp": 7,
            "kind": "animal", "ch": "d", "owner": None, "village": -1,
        }],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
        role="hunter",
    )
    assert agent.decide() == {"t": "equip", "item": "bow"}
    assert agent.current_goal.startswith("hunt:")


def test_hunter_ignores_village_livestock():
    agent = make_agent(
        {"inventory": [["sword", 1], ["bow", 1], ["arrow", 20]]},
        entities=[{
            "name": "Cow", "x": 3, "y": 2, "hp": 6,
            "kind": "animal", "ch": "c", "owner": None, "village": 2,
        }],
        rows=["aaaaa", "aaaaa", "aaaaa", "aaaaa"],
        role="hunter",
    )
    agent.decide()
    assert not agent.current_goal.startswith("hunt:")



def test_agent_uses_server_role_when_restoring_existing_character():
    agent = make_agent({"inventory": [["sword", 1]]}, role="explorer")
    agent.net.inbox.put({"t": "state", "me": {"role": "miner"}})

    assert agent._wait_for_state(timeout=0.2) is True
    assert agent.role == "miner"


def test_agent_falls_back_to_explorer_for_unprofiled_character():
    agent = make_agent({"inventory": [["sword", 1]]}, role="miner")
    agent.net.inbox.put({"t": "state", "me": {"role": None}})

    assert agent._wait_for_state(timeout=0.2) is True
    assert agent.role == "explorer"



def test_full_map_packet_completes_the_bot_terrain_map():
    agent = make_agent({"inventory": [["sword", 1]]})
    agent.state["level"] = {
        "name": "World", "depth": 0, "dungeon": False, "w": 15, "h": 12,
    }
    agent.pending_full_map = {
        "t": "map",
        "level": {
            "name": "World", "depth": 0, "dungeon": False, "w": 15, "h": 12,
        },
        "x0": 0, "y0": 0, "rows": ["a" * 15 for _ in range(12)],
    }

    cells, walkable = agent._known_map()

    assert len(cells) == 15 * 12
    assert agent.exploration_map.complete is True
    assert walkable[0] is True
    assert agent.pending_full_map is None


def test_bot_travels_toward_a_distant_target_using_the_full_map():
    agent = make_agent({"inventory": [["sword", 1]]})
    agent.state["level"] = {
        "name": "World", "depth": 0, "dungeon": False, "w": 30, "h": 20,
    }
    agent.pending_full_map = {
        "t": "map",
        "level": {
            "name": "World", "depth": 0, "dungeon": False, "w": 30, "h": 20,
        },
        "x0": 0, "y0": 0, "rows": ["a" * 30 for _ in range(20)],
    }

    first_step = agent._frontier_step()
    target = agent.long_trip_target

    assert agent.exploration_map.complete is True
    assert first_step in DIRECTIONS
    assert target is not None
    assert agent._distance((2, 2), target) >= 12

    agent.state["me"]["x"] += first_step[0]
    agent.state["me"]["y"] += first_step[1]
    second_step = agent._frontier_step()

    assert second_step in DIRECTIONS
    assert agent.long_trip_target == target
    assert ("long_trip", target) in agent.navigator.routes


def test_bot_selects_a_new_distant_region_after_reaching_a_waypoint():
    agent = make_agent({"inventory": [["sword", 1]]})
    agent.state["level"] = {
        "name": "World", "depth": 0, "dungeon": False, "w": 40, "h": 24,
    }
    agent.pending_full_map = {
        "t": "map",
        "level": {
            "name": "World", "depth": 0, "dungeon": False, "w": 40, "h": 24,
        },
        "x0": 0, "y0": 0, "rows": ["a" * 40 for _ in range(24)],
    }

    agent._frontier_step()
    first_target = agent.long_trip_target
    agent.state["me"]["x"], agent.state["me"]["y"] = first_target

    next_step = agent._frontier_step()
    second_target = agent.long_trip_target

    assert next_step in DIRECTIONS
    assert second_target != first_target
    assert agent._distance(first_target, second_target) > 12


def test_agent_receives_full_map_event_before_initial_state():
    agent = AutoPlayer(DummyNet(), "Bot", action_delay=0)
    agent.welcome = {
        "tiles": [{"id": 0, "walkable": True}],
    }
    map_event = {
        "t": "map",
        "level": {
            "name": "World", "depth": 0, "dungeon": False, "w": 5, "h": 4,
        },
        "x0": 0, "y0": 0, "rows": ["aaaaa"] * 4,
    }
    state = {
        "t": "state",
        "level": {
            "name": "World", "depth": 0, "dungeon": False, "w": 5, "h": 4,
        },
        "me": {"x": 2, "y": 2, "hp": 20, "maxhp": 20},
        "view": {"x0": 0, "y0": 0, "rows": ["aaaaa"] * 4},
        "entities": [],
    }
    agent.net.inbox.put(map_event)
    agent.net.inbox.put(state)

    assert agent._wait_for_state(timeout=0.2) is True
    assert agent.exploration_map.complete is True
    assert len(agent.exploration_map.cells) == 20



def test_long_range_exploration_preempts_low_priority_profession_work():
    rows = ["a" * 30 for _ in range(20)]
    rows[2] = "aaa" + "c" + "a" * 26
    agent = make_agent(
        {"inventory": [["sword", 1], ["pickaxe", 1]]},
        rows=rows,
        role="miner",
    )
    agent.state["level"] = {
        "name": "World", "depth": 0, "dungeon": False, "w": 30, "h": 20,
    }
    agent.pending_full_map = {
        "t": "map",
        "level": {
            "name": "World", "depth": 0, "dungeon": False, "w": 30, "h": 20,
        },
        "x0": 0, "y0": 0, "rows": rows,
    }
    agent.current_goal = "profession:miner:3:2"

    action = agent.decide()

    assert action["t"] == "move"
    assert agent.current_goal == "explore:long_trip"
    assert agent.long_trip_target is not None
