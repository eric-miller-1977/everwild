"""Map-aware navigation and small route memory for the standalone bot."""
from collections import deque


CARDINAL_DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))
DIRECTIONS = CARDINAL_DIRECTIONS + (
    (1, 1), (-1, 1), (-1, -1), (1, -1),
)

# Stable tile IDs from the public protocol's v1 tile table.
HOUSE_TILE = 5
DOOR_TILE = 6
FLOOR_TILE = 8


def _open(cell, cells, walkable, blocked):
    tile = cells.get(cell)
    return tile is not None and walkable.get(tile, False) and cell not in blocked


def can_step(start, destination, cells, walkable, blocked=()):
    """Check a one-cell move, disallowing diagonal corner cutting."""
    dx = destination[0] - start[0]
    dy = destination[1] - start[1]
    if max(abs(dx), abs(dy)) != 1:
        return False
    blocked = set(blocked)
    if not _open(destination, cells, walkable, blocked):
        return False
    if dx and dy:
        side_x = (start[0] + dx, start[1])
        side_y = (start[0], start[1] + dy)
        return (_open(side_x, cells, walkable, blocked)
                and _open(side_y, cells, walkable, blocked))
    return True


def find_path(start, goals, cells, walkable, blocked=()):
    """Return coordinates from the first step through a reachable goal.

    Only known walkable cells are traversed. Diagonal movement is allowed only
    when both adjacent cardinal cells are also open.
    """
    goals = set(goals)
    if start in goals:
        return []
    blocked = set(blocked)
    blocked.discard(start)

    todo = deque([start])
    parent = {start: None}
    found = None
    while todo:
        current = todo.popleft()
        if current in goals:
            found = current
            break
        for dx, dy in DIRECTIONS:
            nxt = (current[0] + dx, current[1] + dy)
            if nxt in parent or not can_step(current, nxt, cells, walkable, blocked):
                continue
            parent[nxt] = current
            todo.append(nxt)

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
    """Keep a route between decisions and re-plan when it becomes invalid."""

    def __init__(self):
        self.path = []
        self.goal_key = None
        self.last_position = None

    def clear(self):
        self.path = []
        self.goal_key = None
        self.last_position = None

    def next_step(self, start, goals, cells, walkable, blocked=(), goal_key=None):
        goals = set(goals)
        if goal_key is None:
            goal_key = frozenset(goals)
        if goal_key != self.goal_key:
            self.clear()
            self.goal_key = goal_key

        if self.last_position is not None and start != self.last_position:
            if self.path and self.path[0] == start:
                self.path.pop(0)
            else:
                self.path = []
        self.last_position = start

        blocked = set(blocked)
        blocked.discard(start)
        if self.path and not can_step(start, self.path[0], cells, walkable, blocked):
            self.path = []
        if not self.path:
            planned = find_path(start, goals, cells, walkable, blocked)
            self.path = planned or []
        if not self.path:
            return None

        destination = self.path[0]
        return destination[0] - start[0], destination[1] - start[1]


def discover_room_exits(start, cells, walkable, width, height):
    """Find doors leading out of the FLOOR component containing start.

    A generated house has a connected FLOOR interior and a DOOR tile in one
    wall. The exterior cell is opposite the adjacent interior cell. Unknown
    exterior cells are allowed as a single deliberate exit probe.
    """
    if cells.get(start) != FLOOR_TILE:
        return None

    floors = {start}
    todo = deque([start])
    while todo:
        x, y = todo.popleft()
        for dx, dy in CARDINAL_DIRECTIONS:
            nxt = (x + dx, y + dy)
            if nxt not in floors and cells.get(nxt) == FLOOR_TILE:
                floors.add(nxt)
                todo.append(nxt)

    exits = {}
    for inside in floors:
        for dx, dy in CARDINAL_DIRECTIONS:
            door = (inside[0] + dx, inside[1] + dy)
            if cells.get(door) != DOOR_TILE:
                continue
            outside = (door[0] + dx, door[1] + dy)
            ox, oy = outside
            if not (0 <= ox < width and 0 <= oy < height):
                continue
            outside_tile = cells.get(outside)
            if outside_tile is not None:
                if outside_tile in (HOUSE_TILE, FLOOR_TILE):
                    continue
                if not walkable.get(outside_tile, False):
                    continue
            exits[door] = outside

    if not exits:
        return None
    return {"floors": frozenset(floors), "exits": exits}
