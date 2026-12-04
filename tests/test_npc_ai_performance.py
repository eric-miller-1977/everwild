"""Tests for bounded NPC pathfinding and deterministic decision staggering."""
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

from ai.performance import (  # noqa: E402
    PathfindingBudget, decision_interval, rotated_entities, should_update_npc,
)


class Actor:
    def __init__(self, x=4, y=4, state="idle"):
        self.x, self.y = x, y
        self.home = (x, y)
        self.home_pos = (x, y)
        self.kind = "enemy"
        self.char = "s"
        self.ai_state = state


def test_path_budget_deduplicates_only_identical_path_queries():
    calls = []

    def bfs(grid, start, goal, blocked, max_dist=12):
        calls.append((start, goal, frozenset(blocked), max_dist))
        return (1, 0)

    budget = PathfindingBudget(bfs, max_requests=2)
    grid = [[0] * 4 for _ in range(4)]
    blocked = {(2, 2)}

    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert budget.step(grid, (0, 0), (3, 0), blocked) == (1, 0)
    assert len(calls) == 1
    assert budget.requests == 1
    assert budget.cache_hits == 1

    budget.step(grid, (0, 1), (3, 1), blocked)
    assert budget.requests == 2
    assert len(calls) == 2


def test_path_budget_stops_expensive_searches_after_limit():
    calls = []
    budget = PathfindingBudget(
        lambda *args, **kwargs: calls.append(args) or (1, 0), max_requests=1,
    )
    grid = [[0] * 4 for _ in range(4)]

    assert budget.step(grid, (0, 0), (3, 0), set()) == (1, 0)
    assert budget.step(grid, (0, 1), (3, 1), set()) is None
    assert len(calls) == 1
    assert budget.budget_skips == 1


def test_nearby_npcs_are_updated_every_tick():
    npc = Actor()
    assert decision_interval(npc, distance=8, sight=8) == 1
    assert all(should_update_npc(npc, tick, 8, 8) for tick in range(8))


def test_far_patrol_decisions_are_staggered_without_randomness():
    npc = Actor()
    assert decision_interval(npc, distance=40, sight=8) == 4
    scheduled = [tick for tick in range(8)
                 if should_update_npc(npc, tick, 40, 8)]
    assert len(scheduled) == 2
    assert scheduled[1] - scheduled[0] == 4


def test_pursuit_states_keep_a_faster_update_interval():
    npc = Actor(state="chase")
    assert decision_interval(npc, distance=40, sight=8) == 2
    npc.ai_state = "return"
    assert decision_interval(npc, distance=40, sight=8) == 2
    npc.ai_state = "flee"
    assert decision_interval(npc, distance=40, sight=8) == 1


def test_rotated_processing_order_visits_every_entity_without_starvation():
    entities = [object() for _ in range(5)]
    seen = [rotated_entities(entities, tick)[0] for tick in range(5)]
    assert len({id(entity) for entity in seen}) == 5
    assert rotated_entities(entities, 0) == entities
