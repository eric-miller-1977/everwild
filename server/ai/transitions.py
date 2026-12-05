"""Validated and observable NPC finite-state transitions."""
from .states import (
    ATTACK, CHASE, FLEE, GRAZE, IDLE, INVESTIGATE, PATROL,
    RETURN, REST, SEEK_FOOD, WANDER, WORK,
)

# The shared graph permits urgent interrupts while each controller and profile
# limits which goals an NPC can actually select.
_ALLOWED = {
    IDLE: {IDLE, PATROL, CHASE, INVESTIGATE, ATTACK, FLEE, RETURN,
           GRAZE, SEEK_FOOD, WANDER, REST, WORK},
    PATROL: {PATROL, CHASE, INVESTIGATE, ATTACK, FLEE, RETURN, IDLE, REST, WORK},
    CHASE: {CHASE, ATTACK, INVESTIGATE, RETURN, FLEE, PATROL},
    INVESTIGATE: {INVESTIGATE, CHASE, ATTACK, RETURN, FLEE, PATROL},
    ATTACK: {ATTACK, CHASE, INVESTIGATE, RETURN, FLEE, PATROL},
    RETURN: {RETURN, PATROL, CHASE, INVESTIGATE, ATTACK, FLEE, IDLE, REST, WORK},
    FLEE: {FLEE, GRAZE, WANDER, SEEK_FOOD, IDLE, REST, RETURN, PATROL, WORK, CHASE, INVESTIGATE, ATTACK},
    GRAZE: {GRAZE, WANDER, SEEK_FOOD, FLEE, IDLE, REST},
    WANDER: {WANDER, GRAZE, SEEK_FOOD, FLEE, IDLE, REST},
    SEEK_FOOD: {SEEK_FOOD, GRAZE, WANDER, FLEE, IDLE, REST},
    # Rest is a schedule/needs state, not immunity to hostile events.
    REST: {REST, IDLE, PATROL, CHASE, INVESTIGATE, ATTACK, RETURN, FLEE, WORK},
    WORK: {WORK, IDLE, PATROL, RETURN, REST, FLEE, CHASE, INVESTIGATE, ATTACK},
}


def transition(npc, next_state, reason, tick=None):
    """Set state and retain compact transition diagnostics on the entity."""
    previous = getattr(npc, "ai_state", IDLE)
    if previous not in _ALLOWED or next_state not in _ALLOWED[previous]:
        raise ValueError(f"Invalid NPC state transition: {previous!r} -> {next_state!r}")
    if previous != next_state:
        npc.ai_transition_count = getattr(npc, "ai_transition_count", 0) + 1
        if tick is not None:
            npc.ai_state_since = tick
        npc.ai_last_transition = (previous, next_state)
    npc.ai_state = next_state
    npc.ai_state_reason = reason
    return next_state
