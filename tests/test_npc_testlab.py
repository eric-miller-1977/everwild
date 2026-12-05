from pathlib import Path
import random
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from npc_testlab import (  # noqa: E402
    ObservationMetrics,
    _engage_action,
    _flee_action,
    choose_agent_action,
    visible_walkable_cells,
)


def state_with_map(rows, *, x=1, y=1, hp=20, maxhp=20, entities=()):
    return {
        "tick": 1,
        "me": {"x": x, "y": y, "hp": hp, "maxhp": maxhp},
        "view": {"x0": 0, "y0": 0, "rows": rows},
        "entities": list(entities),
        "players": [],
    }


def hostile(x, y, hp=8):
    return {
        "x": x, "y": y, "hp": hp, "maxhp": 8,
        "name": "Goblin", "kind": "enemy", "ch": "g", "att": "hostile",
    }


def test_visible_map_decodes_only_currently_visible_walkable_tiles():
    state = state_with_map(["abcdo"], x=0, y=0)

    assert visible_walkable_cells(state) == {(0, 0), (3, 0), (4, 0)}


def test_engage_policy_attacks_an_adjacent_hostile():
    state = state_with_map(
        ["aaaa", "aaaa", "aaaa"], x=1, y=1, entities=[hostile(2, 1)],
    )

    action = _engage_action(state, visible_walkable_cells(state), {(2, 1)})

    assert action == {"t": "attack", "dx": 1, "dy": 0}


def test_engage_policy_moves_toward_the_nearest_hostile():
    state = state_with_map(
        ["aaaaa", "aaaaa", "aaaaa"], x=0, y=1, entities=[hostile(3, 1)],
    )

    action = choose_agent_action(state, "engage", random.Random(1))

    assert action == {"t": "move", "dx": 1, "dy": 0}


def test_survive_policy_increases_distance_from_a_hostile_when_low_on_health():
    state = state_with_map(
        ["aaaaa", "aaaaa", "aaaaa", "aaaaa", "aaaaa"],
        x=2, y=2, hp=2, maxhp=20, entities=[hostile(3, 2)],
    )

    action = choose_agent_action(state, "survive", random.Random(1))

    assert action == {"t": "move", "dx": -1, "dy": 0}


def test_wander_policy_is_reproducible_for_the_same_seed():
    state = state_with_map(["aaaa", "aaaa", "aaaa"], x=1, y=1)

    first = choose_agent_action(state, "wander", random.Random(42))
    second = choose_agent_action(state, "wander", random.Random(42))

    assert first == second


def test_observation_metrics_track_visible_moves_and_hp_losses():
    metrics = ObservationMetrics()
    first = state_with_map(["aaaa", "aaaa", "aaaa"], x=0, y=0,
                           entities=[hostile(1, 1, hp=8)])
    second = state_with_map(["aaaa", "aaaa", "aaaa"], x=0, y=0,
                            entities=[hostile(2, 1, hp=5)])
    first["tick"] = 10
    second["tick"] = 11

    metrics.observe(first, 1.0)
    metrics.observe(second, 1.6)
    summary = metrics.summary(0.6, "observe", 0, 0)

    assert summary["snapshots"] == 2
    assert summary["observed_entity_moves"] == 1
    assert summary["observed_entity_hp_loss_events"] == 1
    assert summary["observed_entity_hp_lost"] == 3


def test_observation_metrics_ignore_duplicate_snapshots_for_the_same_tick():
    metrics = ObservationMetrics()
    state = state_with_map(["aaa", "aaa"], entities=[hostile(2, 1)])
    metrics.observe(state, 1.0)
    metrics.observe(state, 1.2)

    assert metrics.snapshot_count == 1


def test_observation_metrics_keep_changed_snapshots_within_the_same_tick():
    metrics = ObservationMetrics()
    before = state_with_map(["aaa", "aaa"], entities=[hostile(2, 1, hp=8)])
    after = state_with_map(["aaa", "aaa"], entities=[hostile(2, 1, hp=3)])

    metrics.observe(before, 1.0)
    metrics.observe(after, 1.1)
    summary = metrics.summary(0.1, "engage", 1, 0)

    assert summary["snapshots"] == 2
    assert summary["observed_entity_hp_loss_events"] == 1
    assert summary["observed_entity_hp_lost"] == 5
