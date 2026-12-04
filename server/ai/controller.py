"""Small, grid-based finite-state controller for hostile NPCs."""
from dataclasses import dataclass

from .states import ATTACK, CHASE, FLEE, IDLE, INVESTIGATE, PATROL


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


def decide_wildlife_action(
    npc, visible_threat, grid, occupied, tick, *,
    flee_radius, flee_ticks, graze_ticks, forage_radius, forage_tiles,
    walkable, bfs_step,
):
    """Choose a grazing, foraging, wandering, or fleeing action for wildlife."""
    from .states import FLEE, GRAZE, SEEK_FOOD, WANDER
    position = (npc.x, npc.y)
    occupied = set(occupied)
    occupied.discard(position)

    if visible_threat is not None:
        threat_pos = (visible_threat.x, visible_threat.y)
        distance = max(abs(threat_pos[0] - npc.x), abs(threat_pos[1] - npc.y))
        if distance <= flee_radius:
            npc.ai_flee_from = threat_pos
            npc.ai_flee_until = tick + flee_ticks

    flee_from = getattr(npc, "ai_flee_from", None)
    if flee_from is not None and tick <= getattr(npc, "ai_flee_until", -1):
        npc.ai_state = FLEE
        current_distance = max(abs(npc.x - flee_from[0]), abs(npc.y - flee_from[1]))
        options = []
        for step in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = npc.x + step[0], npc.y + step[1]
            if not walkable(grid, nx, ny) or (nx, ny) in occupied:
                continue
            distance = max(abs(nx - flee_from[0]), abs(ny - flee_from[1]))
            if distance > current_distance:
                options.append((distance, step))
        if options:
            best_distance = max(distance for distance, _ in options)
            best_steps = sorted(step for distance, step in options if distance == best_distance)
            index = (tick + npc.x * 31 + npc.y * 17) % len(best_steps)
            return Decision(FLEE, step=best_steps[index])
        return Decision(FLEE)

    npc.ai_flee_from = None
    npc.ai_flee_until = -1
    if grid[npc.y][npc.x] in forage_tiles:
        if npc.ai_state != GRAZE:
            npc.ai_state = GRAZE
            npc.ai_graze_until = tick + graze_ticks
            return Decision(GRAZE)
        if tick < getattr(npc, "ai_graze_until", tick):
            return Decision(GRAZE)
        options = []
        for step in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = npc.x + step[0], npc.y + step[1]
            if walkable(grid, nx, ny) and (nx, ny) not in occupied:
                options.append(step)
        npc.ai_state = WANDER
        npc.ai_graze_until = tick + graze_ticks
        if not options:
            return Decision(WANDER)
        options.sort()
        index = (tick + npc.x * 31 + npc.y * 17) % len(options)
        return Decision(WANDER, step=options[index])

    npc.ai_state = SEEK_FOOD
    goals = []
    y0, y1 = max(0, npc.y - forage_radius), min(len(grid), npc.y + forage_radius + 1)
    x0, x1 = max(0, npc.x - forage_radius), min(len(grid[0]), npc.x + forage_radius + 1)
    for y in range(y0, y1):
        for x in range(x0, x1):
            if (x, y) != position and grid[y][x] in forage_tiles:
                goals.append((abs(x - npc.x) + abs(y - npc.y), y, x))
    for _, y, x in sorted(goals):
        step = bfs_step(grid, position, (x, y), occupied, max_dist=forage_radius)
        if step is not None:
            return Decision(SEEK_FOOD, step=step)
    return Decision(SEEK_FOOD)



def perceive_target(npc, candidates, grid, sight, has_los, *, actor=None):
    """Return the nearest living, line-of-sight target within sight range.

    actor adapts a candidate such as a multiplayer session to the entity
    whose position and hit points should be perceived. The candidate itself is
    returned so callers retain their session/ownership context.
    """
    best_candidate = None
    best_distance = None
    for candidate in candidates:
        target = actor(candidate) if actor is not None else candidate
        if target is None or getattr(target, "hp", 1) <= 0:
            continue
        distance = max(abs(target.x - npc.x), abs(target.y - npc.y))
        if distance > sight or (best_distance is not None and distance >= best_distance):
            continue
        if not has_los(grid, npc.x, npc.y, target.x, target.y):
            continue
        best_candidate = candidate
        best_distance = distance
    return best_candidate, best_distance


def decide_flee_action(npc, visible_threat, grid, occupied, *,
                       flee_radius, walkable):
    """Choose a safe cardinal step away from a nearby visible threat."""
    if visible_threat is None:
        npc.ai_state = IDLE
        return Decision(IDLE)

    threat_pos = (visible_threat.x, visible_threat.y)
    current_distance = max(abs(npc.x - threat_pos[0]),
                           abs(npc.y - threat_pos[1]))
    if current_distance > flee_radius:
        npc.ai_state = IDLE
        return Decision(IDLE)

    blocked = set(occupied)
    blocked.discard((npc.x, npc.y))
    options = []
    for step in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = npc.x + step[0], npc.y + step[1]
        if not walkable(grid, nx, ny) or (nx, ny) in blocked:
            continue
        distance = max(abs(nx - threat_pos[0]), abs(ny - threat_pos[1]))
        if distance > current_distance:
            options.append((distance, step))
    npc.ai_state = FLEE
    if not options:
        return Decision(FLEE)
    best_distance = max(distance for distance, _ in options)
    best_steps = sorted(step for distance, step in options
                        if distance == best_distance)
    # Stable tie-breaking avoids random-number coupling between simulation loops.
    index = (npc.x * 31 + npc.y * 17) % len(best_steps)
    return Decision(FLEE, step=best_steps[index])


def decide_npc_action(
    npc, visible_target, grid, occupied, tick, *,
    hostile=False, wildlife_profile=None, forage_tiles=(),
    walkable, bfs_step, has_los, in_reach, sight, memory_ticks=5,
    flee_radius=4,
):
    """Shared NPC decision entry point used by every game mode.

    Perception is supplied by the caller; this function only chooses an
    intention and a single movement/combat action. Profession schedules and
    player-owned livestock remain in their dedicated simulation systems.
    """
    if hostile:
        return decide_hostile_action(
            npc, visible_target, grid, occupied, tick,
            sight=sight, memory_ticks=memory_ticks,
            has_los=has_los, bfs_step=bfs_step, in_reach=in_reach,
        )
    if wildlife_profile is not None:
        return decide_wildlife_action(
            npc, visible_target, grid, occupied, tick,
            **wildlife_profile, forage_tiles=forage_tiles,
            walkable=walkable, bfs_step=bfs_step,
        )
    if getattr(npc, "skittish", False) or (
        getattr(npc, "kind", None) == "animal" and getattr(npc, "angry", False)
    ):
        return decide_flee_action(
            npc, visible_target, grid, occupied,
            flee_radius=flee_radius, walkable=walkable,
        )
    return Decision(IDLE)
