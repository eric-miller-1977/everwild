"""Small, grid-based finite-state controller for hostile NPCs."""
from dataclasses import dataclass

from .states import ATTACK, CHASE, INVESTIGATE, PATROL


@dataclass(frozen=True)
class Decision:
    """One NPC decision for the current world tick."""

    state: str
    step: tuple[int, int] | None = None
    target: object | None = None
    should_attack: bool = False


def decide_hostile_action(
    npc,
    visible_target,
    grid,
    occupied,
    tick,
    *,
    sight,
    memory_ticks,
    has_los,
    bfs_step,
    in_reach,
):
    """Choose a state and at most one cardinal grid step for a hostile NPC.

    ``visible_target`` must already have passed the caller's perception rules.
    The controller stores only the last known player position and the tick when
    it was observed; it never stores or receives private client state.
    """
    position = (npc.x, npc.y)
    occupied = set(occupied)
    occupied.discard(position)

    if visible_target is not None:
        target_pos = (visible_target.x, visible_target.y)
        dx = visible_target.x - npc.x
        dy = visible_target.y - npc.y
        npc.ai_last_seen_position = target_pos
        npc.ai_last_seen_tick = tick

        if in_reach(dx, dy, getattr(npc, "reach", 1)):
            npc.ai_state = ATTACK
            return Decision(ATTACK, target=visible_target, should_attack=True)

        npc.ai_state = CHASE
        blocked = occupied | {target_pos}
        step = bfs_step(grid, position, target_pos, blocked, max_dist=12)
        return Decision(CHASE, step=step, target=visible_target)

    last_position = getattr(npc, "ai_last_seen_position", None)
    last_tick = getattr(npc, "ai_last_seen_tick", None)
    if (last_position is not None and last_tick is not None
            and 0 <= tick - last_tick <= memory_ticks):
        npc.ai_state = INVESTIGATE
        # Do not try to occupy a cell that another entity has since taken.
        if last_position == position or last_position in occupied:
            return Decision(INVESTIGATE)
        step = bfs_step(grid, position, last_position, occupied, max_dist=12)
        return Decision(INVESTIGATE, step=step)

    npc.ai_last_seen_position = None
    npc.ai_last_seen_tick = None
    npc.ai_state = PATROL
    return Decision(PATROL)
