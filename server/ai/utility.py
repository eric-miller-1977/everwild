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
                        memory_confidence, returning_home, outside_leash):
    """Score available hostile goals by urgency, not by a fixed branch chain."""
    candidates = [Goal(PATROL, 30.0, "patrolling assigned territory")]
    if visible_target:
        candidates.append(Goal(
            ATTACK if can_attack else CHASE,
            100.0 if can_attack else 90.0,
            "target is within attack reach" if can_attack
            else "visible target outside attack reach",
        ))
    if memory_valid:
        investigate_score = 70.0 * memory_confidence
        candidates.append(Goal(
            INVESTIGATE, investigate_score,
            "investigating last known target position",
        ))
    if returning_home or outside_leash:
        candidates.append(Goal(
            RETURN, 60.0 if returning_home else 65.0,
            "returning to home after pursuit or leash break",
        ))
    return choose_goal(candidates)
