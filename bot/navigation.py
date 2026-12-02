"""Grid navigation and local movement state for the standalone bot."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass


GRASS_TILE = 0
HOUSE_TILE = 5
DOOR_TILE = 6
FLOOR_TILE = 8

CARDINAL_DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))
DIAGONAL_DIRECTIONS = ((1, 1), (-1, 1), (-1, -1), (1, -1))
ALL_DIRECTIONS = CARDINAL_DIRECTIONS + DIAGONAL_DIRECTIONS


@dataclass(frozen=True)
class EscapeDecision:
    """Result of the small interior-escape state machine."""

    active: bool
    step: tuple[int, int] | None = None
    reason: str = ""


def _valid_cell(position, cells, walkable, blocked, allowed_tiles=None):
    if position not in cells or position in blocked:
        return False
    tile = cells[position]
    if not walkable.get(tile, False):
        return False
    return allowed_tiles is None or tile in allowed_tiles


def can_step(start, destination, cells, walkable, blocked,
             allowed_tiles=None):
    """Check a single grid step and reject diagonal corner cutting.

    A diagonal is legal only when both orthogonal side cells are known,
    walkable, and unoccupied. This is deliberately more conservative than
    the server's single-destination movement validation.
    """
    dx = destination[0] - start[0]
    dy = destination[1] - start[1]
    if max(abs(dx), abs(dy)) != 1:
        return False
    if not _valid_cell(destination, cells, walkable, blocked, allowed_tiles):
        return False
    if dx and dy:
        side_a = (start[0] + dx, start[1])
        side_b = (start[0], start[1] + dy)
        if not _valid_cell(side_a, cells, walkable, blocked, allowed_tiles):
            return False
        if not _valid_cell(side_b, cells, walkable, blocked, allowed_tiles):
            return False
    return True


def find_path(start, goals, cells, walkable, blocked,
              allow_diagonal=True, allowed_tiles=None):
    """Return an absolute-cell shortest path, excluding start; None if absent."""
    goals = set(goals)
    if start in goals:
        return []
    directions = ALL_DIRECTIONS if allow_diagonal else CARDINAL_DIRECTIONS
    blocked = set(blocked)
    blocked.discard(start)

    queue = deque([start])
    parent = {start: None}
    found = None
    while queue:
        current = queue.popleft()
        for dx, dy in directions:
            nxt = (current[0] + dx, current[1] + dy)
            if nxt in parent or not can_step(
                current, nxt, cells, walkable, blocked, allowed_tiles
            ):
                continue
            parent[nxt] = current
            if nxt in goals:
                found = nxt
                queue.clear()
                break
            queue.append(nxt)

    if found is None:
        return None
    path = []
    current = found
    while current != start:
        path.append(current)
        current = parent[current]
    path.reverse()
    return path


class Navigator:
    """Route cache plus a small state machine for escaping overworld houses."""

    IDLE = "idle"
    ESCAPE_INTERIOR = "escape_interior"

    def __init__(self):
        self.routes = {}
        self.mode = self.IDLE

    def clear_routes(self):
        self.routes.clear()

    def forget_route(self, route_key):
        self.routes.pop(route_key, None)

    @staticmethod
    def _path_is_valid(start, path, cells, walkable, blocked,
                       allow_diagonal, allowed_tiles):
        previous = start
        for current in path:
            dx = current[0] - previous[0]
            dy = current[1] - previous[1]
            if max(abs(dx), abs(dy)) != 1:
                return False
            if not can_step(previous, current, cells, walkable, blocked,
                            allowed_tiles):
                return False
            if not allow_diagonal and dx and dy:
                return False
            previous = current
        return True

    def step_to(self, start, goals, cells, walkable, blocked, *,
                route_key=None, allow_diagonal=True, allowed_tiles=None):
        """Get the next step, reusing a still-valid route between actions."""
        goals = set(goals)
        if start in goals:
            if route_key is not None:
                self.forget_route(route_key)
            return None
        if not goals:
            if route_key is not None:
                self.forget_route(route_key)
            return None

        key = route_key if route_key is not None else (
            "goals", tuple(sorted(goals)), allow_diagonal,
            tuple(sorted(allowed_tiles)) if allowed_tiles is not None else None,
        )
        blocked = set(blocked)
        blocked.discard(start)
        route = self.routes.get(key)

        if route is not None:
            remaining = route["remaining"]
            if remaining and start == remaining[0]:
                remaining.pop(0)
                route["origin"] = start
            elif start != route["origin"]:
                route = None
                self.forget_route(key)

            if route is not None:
                if not route["remaining"] and start in goals:
                    self.forget_route(key)
                    return None
                valid_endpoint = bool(route["remaining"]) and route["remaining"][-1] in goals
                valid_path = valid_endpoint and self._path_is_valid(
                    start, route["remaining"], cells, walkable, blocked,
                    allow_diagonal, allowed_tiles,
                )
                if valid_path:
                    destination = route["remaining"][0]
                    return (destination[0] - start[0],
                            destination[1] - start[1])
                self.forget_route(key)

        path = find_path(
            start, goals, cells, walkable, blocked,
            allow_diagonal=allow_diagonal, allowed_tiles=allowed_tiles,
        )
        if not path:
            return None
        self.routes[key] = {"origin": start, "remaining": path}
        # Keep the cache bounded during long-running roaming sessions.
        while len(self.routes) > 24:
            self.routes.pop(next(iter(self.routes)))
        destination = path[0]
        return (destination[0] - start[0], destination[1] - start[1])

    @staticmethod
    def _floor_component(seeds, cells):
        component = set(seeds)
        queue = deque(seeds)
        while queue:
            x, y = queue.popleft()
            for dx, dy in CARDINAL_DIRECTIONS:
                nxt = (x + dx, y + dy)
                if nxt not in component and cells.get(nxt) == FLOOR_TILE:
                    component.add(nxt)
                    queue.append(nxt)
        return component

    def escape_step(self, start, cells, walkable, blocked, *, is_dungeon):
        """Find and follow a house door; never probe blindly through its walls."""
        if is_dungeon:
            self.mode = self.IDLE
            self.forget_route("escape:door")
            return EscapeDecision(False)

        current_tile = cells.get(start)
        if current_tile == FLOOR_TILE:
            seeds = [start]
        elif current_tile == DOOR_TILE:
            seeds = [
                (start[0] + dx, start[1] + dy)
                for dx, dy in CARDINAL_DIRECTIONS
                if cells.get((start[0] + dx, start[1] + dy)) == FLOOR_TILE
            ]
            if not seeds:
                self.mode = self.IDLE
                self.forget_route("escape:door")
                return EscapeDecision(False)
        else:
            self.mode = self.IDLE
            self.forget_route("escape:door")
            return EscapeDecision(False)

        self.mode = self.ESCAPE_INTERIOR
        interior = self._floor_component(seeds, cells)
        doors = set()
        for x, y in interior:
            for dx, dy in CARDINAL_DIRECTIONS:
                neighbor = (x + dx, y + dy)
                if cells.get(neighbor) == DOOR_TILE:
                    doors.add(neighbor)
        if current_tile == DOOR_TILE:
            doors.add(start)

        if not doors:
            return EscapeDecision(True, reason="door_not_known")

        blocked = set(blocked)
        blocked.discard(start)

        if current_tile == DOOR_TILE:
            outside = []
            for dx, dy in CARDINAL_DIRECTIONS:
                neighbor = (start[0] + dx, start[1] + dy)
                tile = cells.get(neighbor)
                if tile is None or tile in (FLOOR_TILE, DOOR_TILE, HOUSE_TILE):
                    continue
                if _valid_cell(neighbor, cells, walkable, blocked):
                    outside.append((dx, dy))
            if outside:
                self.forget_route("escape:door")
                return EscapeDecision(True, outside[0], reason="leave_door")

            # If an occupant blocks this exit, look for another door in the
            # same connected room instead of repeatedly pushing into them.
            other_doors = doors - {start}
            step = self.step_to(
                start, other_doors, cells, walkable, blocked,
                route_key="escape:door", allow_diagonal=False,
                allowed_tiles={FLOOR_TILE, DOOR_TILE},
            )
            return EscapeDecision(
                True, step, reason="alternate_door" if step else "exit_blocked"
            )

        step = self.step_to(
            start, doors, cells, walkable, blocked,
            route_key="escape:door", allow_diagonal=False,
            allowed_tiles={FLOOR_TILE, DOOR_TILE},
        )
        return EscapeDecision(
            True, step, reason="follow_door_route" if step else "no_reachable_door"
        )
