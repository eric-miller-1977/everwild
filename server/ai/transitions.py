"""Validated and observable NPC finite-state transitions."""
from .states import (
    ATTACK, CHASE, FLEE, GRAZE, IDLE, INVESTIGATE, PATROL,
    RETURN, SEEK_FOOD, WANDER,
)

_ALL = {IDLE, PATROL, CHASE, INVESTIGATE, ATTACK, FLEE, RETURN,
        GRAZE, SEEK_FOOD, WANDER}
_ALLOWED = {
    IDLE: _ALL,
    PATROL: _ALL,
    CHASE: _ALL,
    INVESTIGATE: _ALL,
    ATTACK: _ALL,
    FLEE: _ALL,
    RETURN: _ALL,
    GRAZE: _ALL,
    SEEK_FOOD: _ALL,
    WANDER: _ALL,
}


def transition(npc, next_state, reason, tick=None):
    """Set state and retain compact transition diagnostics on the entity."""
    if next_state not in _ALL:
        raise ValueError(f"Unknown NPC state: {next_state!r}")
    previous = getattr(npc, "ai_state", IDLE)
    if next_state not in _ALLOWED.get(previous, _ALL):
        raise ValueError(f"Invalid NPC state transition: {previous!r} -> {next_state!r}")
    if previous != next_state:
        npc.ai_transition_count = getattr(npc, "ai_transition_count", 0) + 1
        npc.ai_state_since = tick if tick is not None else getattr(npc, "ai_state_since", 0)
        npc.ai_last_transition = (previous, next_state)
    npc.ai_state = next_state
    npc.ai_state_reason = reason
    return next_state
