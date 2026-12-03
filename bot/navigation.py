"""Map-aware navigation and small route memory for the standalone bot."""
from collections import Counter, OrderedDict, deque


CARDINAL_DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))
DIRECTIONS = CARDINAL_DIRECTIONS + (
    (1, 1), (-1, 1), (-1, -1), (1, -1),
)

# Stable tile IDs from the public protocol's v1 tile table.
HOUSE_TILE = 5
DOOR_TILE = 6
FLOOR_TILE = 8


class ExplorationMap:
    """Accumulate terrain knowledge and physical visits for one level."""

    def __init__(self, width, height, visits=None):
        self.width = max(0, int(width))
        self.height = max(0, int(height))
        self.cells = {}
        self.visits = visits if visits is not None else Counter()
        self.complete = False

    def observe_view(self, x0, y0, rows):
        """Merge a server viewport into memory; blank cells stay unknown."""
        added = 0
        for row_index, row in enumerate(rows):
            for col_index, char in enumerate(row):
                if char == " ":
                    continue
                normalized = char.lower()
                if not ("a" <= normalized <= "z"):
                    continue
                x, y = int(x0) + col_index, int(y0) + row_index
                if not (0 <= x < self.width and 0 <= y < self.height):
                    continue
                tile = ord(normalized) - ord("a")
                cell = (x, y)
                if cell not in self.cells:
                    added += 1
                self.cells[cell] = tile
        return added

    def observe_full_map(self, x0, y0, rows):
        """Merge a server-provided complete terrain snapshot for this level."""
        self.observe_view(x0, y0, rows)
        self.complete = True

    def mark_visited(self, position):
        """Record a physical visit, independently from merely seeing a tile."""
        x, y = position
        if 0 <= x < self.width and 0 <= y < self.height:
            self.visits[(int(x), int(y))] += 1

    def frontier_cells(self, walkable, blocked=()):
        """Known walkable cells that border at least one in-bounds unknown tile."""
        blocked = set(blocked)
        frontiers = set()
        for (x, y), tile in self.cells.items():
            if (x, y) in blocked or not walkable.get(tile, False):
                continue
            if any(
                0 <= x + dx < self.width
                and 0 <= y + dy < self.height
                and (x + dx, y + dy) not in self.cells
                for dx, dy in CARDINAL_DIRECTIONS
            ):
                frontiers.add((x, y))
        return frontiers

    @property
    def total_cells(self):
        return self.width * self.height


def _open(cell, cells, walkable, blocked):
    tile = cells.get(cell)
    return tile is not None and walkable.get(tile, False) and cell not in blocked


def can_step(start, destination, cells, walkable, blocked=()):
    """Match the server: a move is legal when its adjacent destination is open."""
    dx = destination[0] - start[0]
    dy = destination[1] - start[1]
    if max(abs(dx), abs(dy)) != 1:
        return False
    return _open(destination, cells, walkable, set(blocked))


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


def farthest_reachable(start, cells, walkable, blocked=(), min_distance=12,
                       visits=None, avoid=(), avoid_radius=12):
    """Choose a distant reachable destination using the server's movement rules.

    A breadth-first search measures actual route length, not straight-line
    distance. Previously completed destinations can be avoided so later trips
    explore a different region instead of oscillating between two endpoints.
    """
    blocked = set(blocked)
    blocked.discard(start)
    distances = {start: 0}
    todo = deque([start])
    while todo:
        current = todo.popleft()
        for dx, dy in DIRECTIONS:
            nxt = (current[0] + dx, current[1] + dy)
            if nxt in distances or not can_step(
                    current, nxt, cells, walkable, blocked):
                continue
            distances[nxt] = distances[current] + 1
            todo.append(nxt)

    candidates = {
        cell for cell, distance in distances.items()
        if cell != start and distance >= max(1, int(min_distance))
    }
    if not candidates:
        candidates = set(distances) - {start}
    if not candidates:
        return None

    avoided = tuple(avoid)
    if avoided:
        fresh = {
            cell for cell in candidates
            if all(max(abs(cell[0] - old[0]), abs(cell[1] - old[1]))
                   > avoid_radius for old in avoided)
        }
        if fresh:
            candidates = fresh

    farthest_distance = max(distances[cell] for cell in candidates)
    farthest = [
        cell for cell in candidates
        if distances[cell] == farthest_distance
    ]
    visits = visits or {}
    return min(
        farthest,
        key=lambda cell: (int(visits.get(cell, 0)), cell[1], cell[0]),
    )


class Navigator:
    """Keep independent, bounded routes for multiple candidate goals."""

    def __init__(self, max_routes=24):
        self.max_routes = max(1, int(max_routes))
        self.routes = OrderedDict()
        self.invalidated_routes = OrderedDict()
        self.stats = Counter()

    def clear(self, goal_key=None):
        """Clear every route, or only the route identified by goal_key."""
        if goal_key is None:
            self.routes.clear()
            self.invalidated_routes.clear()
        else:
            self.forget_route(goal_key)

    def forget_route(self, goal_key):
        self.invalidated_routes.pop(goal_key, None)
        return self.routes.pop(goal_key, None) is not None

    def clear_prefix(self, prefix):
        """Clear tuple-keyed routes whose first element matches prefix."""
        keys = [
            key for key in self.routes
            if isinstance(key, tuple) and key and key[0] == prefix
        ]
        for key in keys:
            self.routes.pop(key, None)
        pending = [
            key for key in self.invalidated_routes
            if isinstance(key, tuple) and key and key[0] == prefix
        ]
        for key in pending:
            self.invalidated_routes.pop(key, None)
        if keys:
            self.stats["route_invalidations"] += len(keys)
        return len(keys) + len(pending)

    def invalidate_cell(self, cell):
        """Forget only routes that still pass through a rejected cell."""
        keys = [
            key for key, route in self.routes.items()
            if cell in route["path"]
        ]
        for key in keys:
            self.routes.pop(key, None)
            self.invalidated_routes[key] = True
            self.invalidated_routes.move_to_end(key)
        if keys:
            self.stats["route_invalidations"] += len(keys)
        while len(self.invalidated_routes) > self.max_routes:
            self.invalidated_routes.popitem(last=False)
        return len(keys)

    @staticmethod
    def _path_is_valid(start, path, cells, walkable, blocked):
        previous = start
        for current in path:
            if not can_step(previous, current, cells, walkable, blocked):
                return False
            previous = current
        return True

    def next_step(self, start, goals, cells, walkable, blocked=(), goal_key=None):
        """Return the next step, reusing a valid route for this specific goal.

        Routes are independent: evaluating another candidate goal does not
        overwrite this goal's cached path. Every remaining cell is validated
        against the latest known map and occupancy before a route is reused.
        """
        goals = set(goals)
        key = goal_key if goal_key is not None else frozenset(goals)
        if start in goals or not goals:
            self.forget_route(key)
            return None

        blocked = set(blocked)
        blocked.discard(start)
        route = self.routes.get(key)
        was_invalidated = self.invalidated_routes.pop(key, None) is not None
        had_cached_route = route is not None or was_invalidated

        if route is not None:
            path = route["path"]
            if start == route["position"]:
                pass
            elif path and start == path[0]:
                path.pop(0)
                route["position"] = start
                self.stats["route_progress"] += 1
            else:
                self.routes.pop(key, None)
                self.stats["route_invalidations"] += 1
                route = None

            if route is not None:
                goals_are_current = route["goals"] == frozenset(goals)
                endpoint_is_current = bool(path) and path[-1] in goals
                path_is_open = (
                    goals_are_current and endpoint_is_current
                    and self._path_is_valid(start, path, cells, walkable, blocked)
                )
                if path_is_open:
                    self.routes.move_to_end(key)
                    self.stats["cache_hits"] += 1
                    destination = path[0]
                    return destination[0] - start[0], destination[1] - start[1]

                self.routes.pop(key, None)
                self.stats["route_invalidations"] += 1
                route = None

        self.stats["path_searches"] += 1
        if had_cached_route:
            self.stats["replans"] += 1
        path = find_path(start, goals, cells, walkable, blocked)
        if not path:
            return None

        self.routes[key] = {
            "position": start, "path": path, "goals": frozenset(goals),
        }
        self.stats["routes_planned"] += 1
        while len(self.routes) > self.max_routes:
            self.routes.popitem(last=False)
            self.stats["cache_evictions"] += 1

        destination = path[0]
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
