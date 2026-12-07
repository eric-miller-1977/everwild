"""Regression tests for Esterholm's daily routines and street chatter."""
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
import sys

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
GAME_DIR = SERVER_DIR / "game"
sys.path.insert(0, str(GAME_DIR))
sys.path.insert(0, str(SERVER_DIR))

import city_life  # noqa: E402
from config import DIRT, GRASS, RNG, ROAD  # noqa: E402
from mechanics import reachable_from  # noqa: E402
from regions import generate_region  # noqa: E402
from village_sim import phase_for_tick  # noqa: E402

OUTDOOR = {ROAD, DIRT, GRASS}


@lru_cache(maxsize=1)
def _city():
    previous = RNG.getstate()
    try:
        RNG.seed(20261227)
        return generate_region("capital")
    finally:
        RNG.setstate(previous)


def _citizens():
    return [e for e in _city().entities if getattr(e, "city_round", None)]


def test_every_citizen_gets_a_daily_round():
    city = _city()
    citizens = [
        e for e in city.entities
        if e.hp > 0 and getattr(e, "village", -1) == 2
        and getattr(e, "profession", None) not in city_life.SEDENTARY_PROFESSIONS
    ]
    planned = [e for e in citizens if getattr(e, "city_round", None)]
    assert planned, "the capital never planned a citizen round"
    assert len(planned) / len(citizens) > 0.95

    with_a_walk = [e for e in planned if len(e.city_round) > 1]
    # The old city pinned nearly everyone to a single post all day.
    assert len(with_a_walk) / len(planned) > 0.9


def test_round_targets_are_outdoor_and_reachable():
    city = _city()
    reachable = reachable_from(city.grid, city.player_start)
    for entity in _citizens()[:80]:
        for _kind, target in entity.city_round:
            x, y = target
            assert city.grid[y][x] in OUTDOOR
            assert target in reachable


def test_citizen_posts_differ_across_the_day():
    city = _city()
    sampled = _citizens()[:40]
    targets = {
        "morning": set(),
        "meal": set(),
        "afternoon": set(),
        "evening": set(),
    }
    for entity in sampled:
        for label, tick in (
            ("morning", 45), ("meal", 95), ("afternoon", 150), ("evening", 200),
        ):
            task, target = city_life.city_schedule(
                entity, phase_for_tick(tick), tick,
            )
            assert task, f"no task for {entity.name} at {label}"
            targets[label].add(target)

    # A schedule that never changes posts would collapse to one set per label.
    assert len(targets["morning"] | targets["afternoon"]) > len(targets["morning"])
    assert targets["evening"] != targets["morning"]
    assert targets["meal"] != targets["afternoon"]


def test_vendors_keep_their_stall_then_close_in_the_evening():
    city = _city()
    vendors = [
        e for e in city.entities
        if getattr(e, "profession", None) in city_life.VENDOR_PROFESSIONS
    ]
    assert len(vendors) >= 6
    for vendor in vendors:
        morning = city_life.city_schedule(vendor, "day", 40)
        assert morning[0] == "торгует на рынке"
        assert morning[1] == tuple(vendor.work_pos)
        evening = city_life.city_schedule(vendor, "evening", 220)
        assert evening[0] == "считает выручку"
        assert evening[1] == tuple(vendor.home_pos)


def test_guards_keep_patrolling_and_hold_the_gate_at_night():
    city = _city()
    guards = [
        e for e in city.entities
        if getattr(e, "profession", None) in city_life.GUARD_PROFESSIONS
        and getattr(e, "city_round", None)
    ]
    assert guards
    for guard in guards:
        for tick in (20, 120, 200, 260):
            task, target = city_life.city_schedule(
                guard, phase_for_tick(tick), tick,
            )
            assert task == "дежурит и патрулирует"
            assert city.grid[target[1]][target[0]] == ROAD


def test_citizens_walk_through_the_day():
    """The city must actually move: most citizens visit several cells."""
    city = _city()
    residents = [e for e in city.entities if getattr(e, "city_round", None)][:120]
    positions = {id(e): (e.x, e.y) for e in residents}
    visited = {id(e): {(e.x, e.y)} for e in residents}

    player = SimpleNamespace(x=city.player_start[0], y=city.player_start[1])
    state = {
        "world": city,
        "current": city,
        "player": player,
        "player_cells": {(player.x, player.y)},
        "dialogue_npc_ids": (),
    }
    import village_sim
    for tick in range(0, 120, 2):
        state.update(
            day_tick=tick, clock=tick, day_phase=phase_for_tick(tick),
        )
        village_sim.update_villagers(state)
        for entity in residents:
            visited[id(entity)].add((entity.x, entity.y))

    moved = sum(1 for cells in visited.values() if len(cells) > 1)
    assert moved / len(residents) > 0.5
    assert positions  # sanity: the baseline was captured


def test_plan_is_deterministic_for_a_seed():
    def plan(seed):
        previous = RNG.getstate()
        try:
            RNG.seed(seed)
            city = generate_region("capital")
        finally:
            RNG.setstate(previous)
        return {
            e.name: e.city_round for e in city.entities
            if getattr(e, "city_round", None)
        }

    assert plan(4242) == plan(4242)


def test_chatter_lines_are_short_and_role_aware():
    citizen = SimpleNamespace(
        name="Тестовый горожанин",
        profession="resident",
        current_task="сидит в таверне",
    )
    lines = {
        city_life.chatter_for(citizen, clock)
        for clock in range(0, 400, 18)
    } - {None}
    assert lines
    assert all(len(line) <= city_life.CHATTER_MAX_CHARS for line in lines)
    assert lines <= set(city_life.CHATTER["tavern"])

    for pool in city_life.CHATTER.values():
        assert all(len(line) <= city_life.CHATTER_MAX_CHARS for line in pool)

    guard = SimpleNamespace(
        name="Арно", profession="city_guard", current_task="дежурит и патрулирует",
    )
    guard_lines = {
        city_life.chatter_for(guard, clock) for clock in range(0, 400, 18)
    } - {None}
    assert guard_lines <= set(city_life.CHATTER["guard"])

    sleeper = SimpleNamespace(
        name="Спящий горожанин", profession="resident", current_task="спит дома",
    )
    assert all(
        city_life.chatter_for(sleeper, clock) is None
        for clock in range(0, 400, 18)
    )

    cat = SimpleNamespace(name="Кот", profession="city_pet", current_task="спит")
    assert city_life.chatter_for(cat, 0) is None


def test_chatter_refreshes_once_per_slot():
    citizen = SimpleNamespace(name="Марта", profession="resident", current_task="работает")
    first = city_life.update_city_chatter(citizen, 20)
    assert citizen.chatter_slot == 20 // city_life.CHATTER_TICKS
    assert city_life.update_city_chatter(citizen, 21) == first
    city_life.update_city_chatter(citizen, 20 + city_life.CHATTER_TICKS)
    assert citizen.chatter_slot == (20 + city_life.CHATTER_TICKS) // city_life.CHATTER_TICKS
