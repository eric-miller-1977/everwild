"""Tactical aiming helpers matching the public server combat geometry."""
from __future__ import annotations

import math


# Stable protocol-v1 tile IDs: TREE, ROCK and HOUSE block line of sight.
OPAQUE_TILES = frozenset({1, 2, 5})


def _angle_of(dx: int, dy: int) -> float:
    return math.degrees(math.atan2(dy, dx)) % 360


def _angle_diff(first: float, second: float) -> float:
    difference = abs(first - second) % 360
    return min(difference, 360 - difference)


def _in_reach(dx: int, dy: int, reach: int) -> bool:
    return bool(dx or dy) and math.hypot(dx, dy) <= reach + 0.5


def _has_los(cells: dict, start: tuple[int, int], end: tuple[int, int]) -> bool:
    """Bresenham line-of-sight check matching server/game/mechanics.py."""
    x0, y0 = start
    x1, y1 = end
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    error = dx - dy
    x, y = x0, y0
    while True:
        if (x, y) == (x1, y1):
            return True
        if (x, y) != (x0, y0) and cells.get((x, y)) in OPAQUE_TILES:
            return False
        doubled = 2 * error
        if doubled > -dy:
            error -= dy
            x += sx
        if doubled < dx:
            error += dx
            y += sy


def _melee_target_at_angle(player, angle, reach, entities, cells):
    """Return the same entity that the server's directional melee sector selects."""
    px, py = player
    best, best_key = None, None
    for entity in entities:
        if entity.get("kind") == "chest" or int(entity.get("hp", 0)) <= 0:
            continue
        dx = int(entity.get("x", -999)) - px
        dy = int(entity.get("y", -999)) - py
        if not _in_reach(dx, dy, reach):
            continue
        difference = _angle_diff(_angle_of(dx, dy), angle)
        if difference > 45 or not _has_los(cells, player, (px + dx, py + dy)):
            continue
        key = (max(abs(dx), abs(dy)), difference)
        if best_key is None or key < best_key:
            best, best_key = entity, key
    return best


def _ray_target_at_angle(player, angle, reach, entities, cells):
    """Mirror the server's quarter-cell ray stepping and first-hit rule."""
    px, py = player
    radians = math.radians(angle)
    cosine, sine = math.cos(radians), math.sin(radians)
    max_t = (reach + 0.5) / math.hypot(cosine, sine)
    seen = {(px, py)}
    t = 0.25
    while t <= max_t + 1e-9:
        cell = (
            px + math.floor(cosine * t + 0.5),
            py + math.floor(sine * t + 0.5),
        )
        t += 0.25
        if cell in seen:
            continue
        seen.add(cell)
        dx, dy = cell[0] - px, cell[1] - py
        if not _in_reach(dx, dy, reach):
            break
        if cells.get(cell) in OPAQUE_TILES:
            break
        for entity in entities:
            if int(entity.get("hp", 0)) <= 0:
                continue
            if (int(entity.get("x", -999)), int(entity.get("y", -999))) == cell:
                if entity.get("kind") != "chest":
                    return entity
    return None


def best_attack_angle(player, target, entities, cells, reach, *, ranged):
    """Find an angle at which the server will actually select this target.

    Direct aim is preferred. For melee, nearby angles avoid bystanders in the
    90-degree sector; for ranged weapons, small offsets can route around an
    entity on the direct ray. Return None when repositioning is safer.
    """
    dx = int(target["x"]) - player[0]
    dy = int(target["y"]) - player[1]
    if not _in_reach(dx, dy, reach):
        return None
    direct = _angle_of(dx, dy)
    if ranged:
        offsets = [0.0]
        for step in range(1, 33):
            offset = step * 0.25
            offsets.extend((offset, -offset))
        selector = _ray_target_at_angle
    else:
        offsets = [0.0]
        for step in range(1, 46):
            offsets.extend((float(step), -float(step)))
        selector = _melee_target_at_angle

    target_position = (int(target["x"]), int(target["y"]))
    for offset in offsets:
        angle = (direct + offset) % 360
        selected = selector(player, angle, reach, entities, cells)
        if selected is not None and (
            int(selected.get("x", -999)), int(selected.get("y", -999))
        ) == target_position:
            return angle
    return None
