"""Regression tests for villager pathfinding diagnostics."""

from collections import Counter
from pathlib import Path
import sys
from types import SimpleNamespace

GAME_DIR = Path(__file__).resolve().parents[1] / "server" / "game"
sys.path.insert(0, str(GAME_DIR))

import village_sim  # noqa: E402
from config import GRASS, ROCK  # noqa: E402


class Profiler:
    def __init__(self):
        self.counters = Counter()

    def increment(self, name, amount=1):
        self.counters[name] += amount


def test_path_failure_reports_distance_limit():
    profiler = Profiler()
    grid = [[GRASS] * 5]

    step = village_sim._find_step(
        grid, (0, 0), (4, 0), set(), max_dist=2, profiler=profiler,
    )

    assert step is None
    assert profiler.counters["villager_path_limit_truncated"] == 1
    assert profiler.counters["villager_path_exhausted_failures"] == 0


def test_path_failure_reports_exhausted_search():
    profiler = Profiler()
    grid = [[GRASS, ROCK, ROCK],
            [ROCK, ROCK, ROCK],
            [ROCK, ROCK, GRASS]]

    step = village_sim._find_step(
        grid, (0, 0), (2, 2), set(), profiler=profiler,
    )

    assert step is None
    assert profiler.counters["villager_path_exhausted_failures"] == 1
    assert profiler.counters["villager_path_limit_truncated"] == 0


def test_path_failure_reports_same_position_without_searching():
    profiler = Profiler()
    grid = [[GRASS] * 3 for _ in range(3)]

    step = village_sim._find_step(
        grid, (1, 1), (1, 1), set(), profiler=profiler,
    )

    assert step is None
    assert profiler.counters["villager_path_same_position"] == 1
    assert profiler.counters["villager_path_nodes"] == 0


def test_villager_can_select_its_current_cell_as_fallback_destination(monkeypatch):
    # The scheduled target and its adjacent cells are occupied. The only
    # nearest free fallback within radius two is the villager's own cell.
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 2.0)
    profiler = Profiler()
    villager = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", home=(2, 2),
        home_pos=(2, 2), work_pos=(3, 2),
    )
    blockers = [
        SimpleNamespace(x=x, y=y, hp=10, profession=None)
        for x, y in ((3, 2), (4, 2), (3, 1), (3, 3))
    ]
    world = SimpleNamespace(
        grid=[[GRASS] * 6 for _ in range(5)],
        w=6, h=5, entities=[villager, *blockers],
    )
    player = SimpleNamespace(x=0, y=0)

    village_sim.update_villagers(
        {
            "world": world,
            "current": world,
            "player": player,
            "day_phase": "day",
            "day_tick": 60,
        },
        profiler=profiler,
    )

    assert profiler.counters["villager_path_searches"] == 0
    assert profiler.counters["villager_path_same_position"] == 0
    assert profiler.counters["villager_path_failures"] == 0
    assert (villager.x, villager.y) == (2, 2)



def test_angry_villager_is_not_also_moved_by_schedule(monkeypatch):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 2.0)
    profiler = Profiler()
    villager = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", angry=True,
        home=(2, 2), home_pos=(2, 2), work_pos=(3, 2),
    )
    world = SimpleNamespace(
        grid=[[GRASS] * 6 for _ in range(5)],
        w=6, h=5, entities=[villager],
    )

    village_sim.update_villagers(
        {
            "world": world,
            "current": world,
            "player": SimpleNamespace(x=0, y=0),
            "day_phase": "day",
            "day_tick": 60,
        },
        profiler=profiler,
    )

    assert (villager.x, villager.y) == (2, 2)
    assert profiler.counters["villager_population_sum"] == 0
    assert profiler.counters["villager_path_searches"] == 0



def test_update_villagers_continues_after_one_resident_fails(monkeypatch, caplog):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 2.0)
    bad = SimpleNamespace(
        name="Broken resident", x=1, y=1, hp=10, profession="resident",
        home=(1, 1), home_pos=(1, 1), work_pos=(2, 1), ai_state="idle",
    )
    healthy = SimpleNamespace(
        name="Healthy resident", x=2, y=2, hp=10, profession="resident",
        home=(2, 2), home_pos=(2, 2), work_pos=(4, 2), ai_state="idle",
    )
    world = SimpleNamespace(
        grid=[[GRASS] * 6 for _ in range(5)],
        w=6, h=5, entities=[bad, healthy],
    )
    profiler = Profiler()

    def schedule(entity, _phase, _day_tick):
        if entity is bad:
            raise RuntimeError("broken schedule data")
        return "работает", (4, 2)

    monkeypatch.setattr(village_sim, "_schedule_for", schedule)

    village_sim.update_villagers(
        {
            "world": world,
            "current": world,
            "player": SimpleNamespace(x=0, y=0),
            "day_phase": "day",
            "day_tick": 60,
            "clock": 60,
        },
        profiler=profiler,
    )

    assert (bad.x, bad.y) == (1, 1)
    assert (healthy.x, healthy.y) != (2, 2)
    assert profiler.counters["villager_population_sum"] == 2
    assert "ошибка обновления жителя Broken resident" in caplog.text



def test_village_sim_facade_reexports_extracted_subsystems():
    assert village_sim.initialize_villages.__module__ == "village_layout"
    assert village_sim.advance_village_production.__module__ == "village_production"
    assert village_sim._prepare_local_herd.__module__ == "village_layout"
    assert village_sim._advance_village_herd.__module__ == "village_production"



def test_resident_uses_shared_work_state_and_blackboard(monkeypatch):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 0.0)
    resident = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", name="Работник",
        home=(2, 2), home_pos=(2, 2), work_pos=(5, 2), ai_state="idle",
    )
    world = SimpleNamespace(
        grid=[[GRASS] * 8 for _ in range(5)],
        w=8, h=5, entities=[resident],
    )

    profiler = Profiler()
    village_sim.update_villagers(
        {
            "world": world, "current": world,
            "player": SimpleNamespace(x=0, y=0),
            "day_phase": "day", "day_tick": 60, "clock": 10,
        },
        profiler=profiler,
    )

    assert profiler.counters["villager_path_searches"] == 0
    assert resident.ai_state == "work"
    assert resident.ai_last_seen_position is None
    assert resident.ai_memory_confidence == 0.0
    assert resident.schedule_target == (5, 2)
    assert resident.current_task == "идёт: занимается делами деревни"


def test_resident_flees_visible_and_remembered_hostile_threats(monkeypatch):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 0.0)
    resident = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", name="Житель",
        home=(2, 2), home_pos=(2, 2), work_pos=(7, 2), ai_state="work",
        ai_last_seen_position=None, ai_last_seen_tick=None,
    )
    hostile = SimpleNamespace(
        x=3, y=2, hp=10, kind="enemy", angry=False,
    )
    world = SimpleNamespace(
        grid=[[GRASS] * 10 for _ in range(6)],
        w=10, h=6, entities=[resident, hostile],
    )
    state = {
        "world": world, "current": world,
        "player": SimpleNamespace(x=0, y=0),
        "day_phase": "day", "day_tick": 60, "clock": 10,
    }

    village_sim.update_villagers(state)

    assert resident.ai_state == "flee"
    assert resident.ai_last_seen_position == (3, 2)
    assert max(abs(resident.x - 3), abs(resident.y - 2)) > 1
    assert resident.current_task == "убегает от угрозы"

    world.entities.remove(hostile)
    state["clock"] = 11
    state["day_tick"] = 61
    village_sim.update_villagers(state)

    assert resident.ai_state == "flee"
    assert resident.ai_last_seen_position == (3, 2)
    assert 0.0 < resident.ai_memory_confidence < 1.0

    state["clock"] = 16
    state["day_tick"] = 66
    village_sim.update_villagers(state)

    assert resident.ai_state == "work"
    assert resident.ai_last_seen_position is None
    assert resident.ai_memory_confidence == 0.0


def test_exhausted_resident_prioritizes_returning_home_over_work(monkeypatch):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 2.0)
    resident = SimpleNamespace(
        x=4, y=2, hp=10, profession="resident", name="Уставший житель",
        home=(1, 2), home_pos=(1, 2), work_pos=(7, 2),
        ai_state="work", ai_energy=0.1, ai_energy_tick=10,
    )
    world = SimpleNamespace(
        grid=[[GRASS] * 9 for _ in range(5)],
        w=9, h=5, entities=[resident],
    )

    village_sim.update_villagers(
        {
            "world": world, "current": world,
            "player": SimpleNamespace(x=0, y=0),
            "day_phase": "day", "day_tick": 60, "clock": 10,
        },
    )

    assert resident.ai_state == "rest"
    assert resident.current_task == "возвращается отдыхать"
    assert resident.x < 4 or resident.y != 2



def test_resident_does_not_perceive_hostile_through_a_wall(monkeypatch):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 0.0)
    resident = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", name="Житель",
        home=(2, 2), home_pos=(2, 2), work_pos=(7, 2), ai_state="work",
        ai_last_seen_position=None, ai_last_seen_tick=None,
    )
    hostile = SimpleNamespace(x=4, y=2, hp=10, kind="enemy", angry=False)
    grid = [[GRASS] * 10 for _ in range(6)]
    grid[2][3] = ROCK
    world = SimpleNamespace(grid=grid, w=10, h=6, entities=[resident, hostile])

    village_sim.update_villagers(
        {
            "world": world, "current": world,
            "player": SimpleNamespace(x=0, y=0),
            "day_phase": "day", "day_tick": 60, "clock": 10,
        },
    )

    assert resident.ai_state == "work"
    assert resident.ai_last_seen_position is None


def test_resting_resident_is_interrupted_by_a_visible_threat(monkeypatch):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 0.0)
    resident = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", name="Отдыхающий житель",
        home=(2, 2), home_pos=(2, 2), work_pos=(7, 2), ai_state="rest",
        ai_last_seen_position=None, ai_last_seen_tick=None,
    )
    hostile = SimpleNamespace(x=3, y=2, hp=10, kind="enemy", angry=False)
    world = SimpleNamespace(
        grid=[[GRASS] * 10 for _ in range(6)],
        w=10, h=6, entities=[resident, hostile],
    )

    village_sim.update_villagers(
        {
            "world": world, "current": world,
            "player": SimpleNamespace(x=0, y=0),
            "day_phase": "night", "day_tick": 500, "clock": 20,
        },
    )

    assert resident.ai_state == "flee"
    assert resident.ai_last_seen_position == (3, 2)



def test_player_presence_alone_is_not_a_villager_threat(monkeypatch):
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 0.0)
    resident = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", name="Житель",
        home=(2, 2), home_pos=(2, 2), work_pos=(7, 2), ai_state="work",
        ai_last_seen_position=None, ai_last_seen_tick=None,
    )
    world = SimpleNamespace(
        grid=[[GRASS] * 10 for _ in range(6)],
        w=10, h=6, entities=[resident],
    )

    village_sim.update_villagers(
        {
            "world": world, "current": world,
            "player": SimpleNamespace(x=3, y=2),
            "day_phase": "day", "day_tick": 60, "clock": 10,
        },
    )

    assert resident.ai_state == "work"
    assert resident.ai_last_seen_position is None


def test_villager_path_queries_use_the_per_tick_budget(monkeypatch):
    original_budget = village_sim.PathfindingBudget
    created = []

    class TrackingBudget(original_budget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(village_sim, "PathfindingBudget", TrackingBudget)
    monkeypatch.setattr(village_sim, "MOVE_CHANCE", 2.0)
    resident = SimpleNamespace(
        x=2, y=2, hp=10, profession="resident", name="Житель",
        home=(1, 2), home_pos=(1, 2), work_pos=(7, 2), ai_state="work",
    )
    world = SimpleNamespace(
        grid=[[GRASS] * 10 for _ in range(6)],
        w=10, h=6, entities=[resident],
    )

    village_sim.update_villagers(
        {
            "world": world, "current": world,
            "player": SimpleNamespace(x=0, y=0),
            "day_phase": "day", "day_tick": 60, "clock": 10,
        },
    )

    assert len(created) == 1
    assert created[0].requests <= created[0].max_requests
    assert created[0].requests > 0
