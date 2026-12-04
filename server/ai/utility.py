"""Small deterministic Utility AI scorer for high-level hostile NPC goals."""
from dataclasses import dataclass

from .states import ATTACK, CHASE, INVESTIGATE, PATROL, RETURN


@dataclass(frozen=True)
class Goal:
    state: str
    score: float
    reason: str


def choose_goal(candidates):
    """Choose the highest-scoring goal; stable ordering resolves score ties."""
    candidates = tuple(candidates)
    if not candidates:
        raise ValueError("Utility AI requires at least one candidate goal")
    return max(enumerate(candidates), key=lambda pair: (pair[1].score, -pair[0]))[1]


def choose_hostile_goal(*, visible_target, can_attack, memory_valid,
                        returning_home, outside_leash):
    """Score mutually exclusive hostile goals using explicit priorities.

    Scores intentionally encode safety/urgency first: immediate combat, pursuit,
    fresh investigation, recovery to home, then routine patrol.
    """
    if visible_target and can_attack:
        return choose_goal((Goal(ATTACK, 100.0, "target is within attack reach"),))
    if visible_target:
        return choose_goal((Goal(CHASE, 90.0, "visible target outside attack reach"),))
    if memory_valid:
        return choose_goal((Goal(INVESTIGATE, 70.0, "investigating last known target position"),))
    if returning_home or outside_leash:
        return choose_goal((Goal(RETURN, 60.0, "returning to home after pursuit or leash break"),))
    return choose_goal((Goal(PATROL, 30.0, "patrolling assigned territory"),))
