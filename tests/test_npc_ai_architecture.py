"""Tests for the NPC utility selector, blackboard and transition graph."""
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
GAME_DIR = SERVER_DIR / "game"
sys.path.insert(0, str(SERVER_DIR))
sys.path.insert(0, str(GAME_DIR))

from ai.blackboard import build_blackboard  # noqa: E402
from config import GRASS  # noqa: E402
from entities import Level, Player, spawn  # noqa: E402
from logic import world_tick  # noqa: E402
from ai.states import ATTACK, CHASE, INVESTIGATE, PATROL, REST, RETURN  # noqa: E402
from ai.transitions import transition  # noqa: E402
from ai.utility import Goal, choose_goal, choose_hostile_goal  # noqa: E402


class Actor:
    def __init__(self, x=2, y=3):
        self.x, self.y = x, y
        self.home_pos = (x, y)
        self.ai_state = "idle"
        self.ai_last_seen_position = None
        self.ai_last_seen_tick = None
        self.ai_memory_confidence = 0.0


def test_utility_selector_prefers_immediate_attack_over_all_lower_goals():
    goal = choose_hostile_goal(
        visible_target=True, can_attack=True, memory_valid=True, memory_confidence=1.0,
        returning_home=True, outside_leash=True,
    )
    assert goal.state == ATTACK
    assert goal.score == 100.0


def test_utility_selector_orders_chase_investigate_return_and_patrol():
    assert choose_hostile_goal(
        visible_target=True, can_attack=False, memory_valid=True, memory_confidence=1.0,
        returning_home=True, outside_leash=True,
    ).state == CHASE
    assert choose_hostile_goal(
        visible_target=False, can_attack=False, memory_valid=True, memory_confidence=1.0,
        returning_home=True, outside_leash=True,
    ).state == INVESTIGATE
    assert choose_hostile_goal(
        visible_target=False, can_attack=False, memory_valid=False, memory_confidence=0.0,
        returning_home=True, outside_leash=False,
    ).state == RETURN
    assert choose_hostile_goal(
        visible_target=False, can_attack=False, memory_valid=False, memory_confidence=0.0,
        returning_home=False, outside_leash=False,
    ).state == PATROL


def test_investigate_score_scales_with_memory_confidence():
    recent = choose_hostile_goal(
        visible_target=False, can_attack=False,
        memory_valid=True, memory_confidence=1.0,
        returning_home=False, outside_leash=False,
    )
    assert recent.state == INVESTIGATE
    assert recent.score == 70.0

    stale = choose_hostile_goal(
        visible_target=False, can_attack=False,
        memory_valid=True, memory_confidence=0.3,
        returning_home=False, outside_leash=False,
    )
    assert stale.state == PATROL
    assert stale.score == 30.0

    expired = choose_hostile_goal(
        visible_target=False, can_attack=False,
        memory_valid=False, memory_confidence=0.0,
        returning_home=False, outside_leash=False,
    )
    assert expired.state == PATROL


def test_exponential_memory_can_fall_below_patrol_priority_before_expiration():
    npc = Actor()
    target = Actor(8, 3)
    build_blackboard(npc, target, 10, 6)
    stale_memory = build_blackboard(npc, None, 14, 6)

    assert stale_memory.memory_valid
    assert stale_memory.memory_confidence < 30.0 / 70.0

    goal = choose_hostile_goal(
        visible_target=False, can_attack=False,
        memory_valid=stale_memory.memory_valid,
        memory_confidence=stale_memory.memory_confidence,
        returning_home=False, outside_leash=False,
    )
    assert goal.state == PATROL


def test_attack_and_chase_ignore_memory_confidence():
    attack = choose_hostile_goal(
        visible_target=True, can_attack=True,
        memory_valid=True, memory_confidence=0.1,
        returning_home=False, outside_leash=False,
    )
    assert attack.state == ATTACK
    assert attack.score == 100.0

    chase = choose_hostile_goal(
        visible_target=True, can_attack=False,
        memory_valid=True, memory_confidence=0.1,
        returning_home=False, outside_leash=False,
    )
    assert chase.state == CHASE
    assert chase.score == 90.0


def test_utility_selector_uses_score_then_stable_order_for_ties():
    first = Goal(PATROL, 10, "first")
    second = Goal(RETURN, 10, "second")
    assert choose_goal((first, second)) is first


def test_blackboard_updates_and_decays_last_known_target_memory():
    npc = Actor()
    target = Actor(8, 3)
    visible = build_blackboard(npc, target, 10, 5)
    assert visible.visible_target_position == (8, 3)
    assert visible.memory_valid
    assert visible.memory_confidence == 1.0

    remembered = build_blackboard(npc, None, 12, 5)
    assert remembered.last_known_position == (8, 3)
    assert remembered.memory_age == 2
    assert remembered.memory_valid
    assert 0 < remembered.memory_confidence < 1

    expired = build_blackboard(npc, None, 16, 5)
    assert not expired.memory_valid
    assert expired.memory_confidence == 0.0


def test_blackboard_handles_missing_home_position():
    npc = Actor()
    npc.home_pos = None
    npc.home = (1, 1)
    board = build_blackboard(npc, None, 0, 5)
    assert board.home == (1, 1)


def test_transition_records_state_reason_and_counter():
    npc = Actor()
    transition(npc, PATROL, "guard route", tick=4)
    assert npc.ai_state == PATROL
    assert npc.ai_state_reason == "guard route"
    assert npc.ai_state_since == 4
    assert npc.ai_transition_count == 1
    assert npc.ai_last_transition == ("idle", PATROL)


def test_rest_state_allows_hostile_interrupts():
    for next_state in (CHASE, INVESTIGATE, ATTACK):
        npc = Actor()
        transition(npc, REST, "recovering energy", tick=3)
        transition(npc, next_state, "hostile event", tick=4)
        assert npc.ai_state == next_state
        assert npc.ai_last_transition == (REST, next_state)


def test_transition_rejects_unknown_or_impossible_transition():
    npc = Actor()
    try:
        transition(npc, "teleport", "invalid")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown state should be rejected")
    transition(npc, PATROL, "start patrol")
    try:
        transition(npc, "graze", "hostile NPC cannot graze")
    except ValueError:
        pass
    else:
        raise AssertionError("invalid transition should be rejected")


def test_single_player_world_tick_uses_shared_hostile_decision_core():
    grid = [[GRASS for _ in range(16)] for _ in range(8)]
    level = Level("AI world tick", grid)
    player = Player(8, 1)
    wolf = spawn(1, 1, "s")
    level.entities.append(wolf)
    state = {
        "world": level, "dungeons": {}, "current": level,
        "player": player, "log": [], "clock": 0,
        "day_number": 1, "day_tick": 0, "day_phase": "dawn",
        "mode": "explore",
    }

    world_tick(state)

    assert wolf.ai_state == CHASE
    assert (wolf.x, wolf.y) == (2, 1)
    assert state["mode"] == "combat"



def test_memory_confidence_uses_exponential_half_life():
    npc = Actor()
    target = Actor(8, 3)
    build_blackboard(npc, target, 10, 6)

    half_life = build_blackboard(npc, None, 13, 6)
    full_window = build_blackboard(npc, None, 16, 6)

    assert abs(half_life.memory_confidence - 0.5) < 1e-12
    assert full_window.memory_valid
    assert abs(full_window.memory_confidence - 0.25) < 1e-12


def test_memory_confidence_is_monotonic_and_zero_after_expiration():
    npc = Actor()
    target = Actor(8, 3)
    build_blackboard(npc, target, 10, 6)

    boards = [
        build_blackboard(npc, None, tick, 6)
        for tick in range(10, 18)
    ]
    confidences = [board.memory_confidence for board in boards]

    assert confidences == sorted(confidences, reverse=True)
    assert confidences[-1] == 0.0
    assert not boards[-1].memory_valid


def test_visible_target_refreshes_exponential_memory_to_full_confidence():
    npc = Actor()
    old_target, new_target = Actor(8, 3), Actor(6, 4)
    build_blackboard(npc, old_target, 10, 6)
    build_blackboard(npc, None, 13, 6)

    refreshed = build_blackboard(npc, new_target, 14, 6)

    assert abs(refreshed.memory_confidence - 1.0) < 1e-12
    assert refreshed.last_known_position == (6, 4)
    assert refreshed.last_seen_tick == 14
