"""Typed, per-decision working memory shared by all NPC simulation modes."""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Blackboard:
    position: tuple[int, int]
    home: tuple[int, int]
    visible_target_position: tuple[int, int] | None
    last_known_position: tuple[int, int] | None
    last_seen_tick: int | None
    memory_age: int | None
    memory_confidence: float
    memory_valid: bool
    home_distance: int


def _memory_confidence(age, memory_ticks):
    """Return exponentially decayed confidence within the configured memory window.

    The confidence half-life is half of the allowed memory window. This keeps
    memory useful shortly after sight is lost while reducing stale evidence
    smoothly instead of linearly.
    """
    if age is None or age < 0 or age > memory_ticks:
        return 0.0
    half_life = max(1.0, float(memory_ticks) / 2.0)
    return math.exp(-math.log(2.0) * age / half_life)


def build_blackboard(npc, visible_target, tick, memory_ticks):
    """Update target memory and return an immutable snapshot for this decision."""
    position = (npc.x, npc.y)
    home_value = getattr(npc, "home_pos", None)
    if home_value is None:
        home_value = getattr(npc, "home", position)
    home = tuple(home_value)

    # Give every NPC a consistent memory schema, including entities that have
    # never observed a target. Callers can safely inspect these fields.
    if not hasattr(npc, "ai_last_seen_position"):
        npc.ai_last_seen_position = None
    if not hasattr(npc, "ai_last_seen_tick"):
        npc.ai_last_seen_tick = None

    visible_position = None
    if visible_target is not None:
        visible_position = (visible_target.x, visible_target.y)
        npc.ai_last_seen_position = visible_position
        npc.ai_last_seen_tick = tick

    last_position = npc.ai_last_seen_position
    last_tick = npc.ai_last_seen_tick
    age = None if last_tick is None else tick - last_tick
    valid = (
        last_position is not None and age is not None
        and 0 <= age <= memory_ticks
    )
    confidence = _memory_confidence(age, memory_ticks) if valid else 0.0
    npc.ai_memory_confidence = confidence

    return Blackboard(
        position=position,
        home=home,
        visible_target_position=visible_position,
        last_known_position=(tuple(last_position) if last_position is not None else None),
        last_seen_tick=last_tick,
        memory_age=age,
        memory_confidence=confidence,
        memory_valid=valid,
        home_distance=max(abs(position[0] - home[0]), abs(position[1] - home[1])),
    )
