"""Shared scheduling and bounded pathfinding work for NPC simulation."""
from time import perf_counter

from .states import ATTACK, CHASE, FLEE, INVESTIGATE, RETURN


class VersionedSet(set):
    """A set whose generation changes whenever its contents may change."""

    def __init__(self, iterable=()):
        super().__init__(iterable)
        self.version = 0

    def add(self, value):
        if value not in self:
            super().add(value)
            self.version += 1

    def discard(self, value):
        if value in self:
            super().discard(value)
            self.version += 1

    def remove(self, value):
        super().remove(value)
        self.version += 1

    def pop(self):
        value = super().pop()
        self.version += 1
        return value

    def clear(self):
        if self:
            super().clear()
            self.version += 1

    def update(self, *others):
        for other in others:
            for value in other:
                self.add(value)

    def difference_update(self, *others):
        for other in others:
            for value in set(other):
                self.discard(value)

    def intersection_update(self, *others):
        keep = set(self)
        for other in others:
            keep.intersection_update(other)
        for value in tuple(self):
            if value not in keep:
                self.discard(value)

    def symmetric_difference_update(self, other):
        for value in set(other):
            if value in self:
                self.discard(value)
            else:
                self.add(value)

    def __ior__(self, other):
        self.update(other)
        return self

    def __iand__(self, other):
        self.intersection_update(other)
        return self

    def __isub__(self, other):
        self.difference_update(other)
        return self

    def __ixor__(self, other):
        self.symmetric_difference_update(other)
        return self


class OccupancyView:
    """Read-only occupancy with include/exclude overlays over a versioned set."""

    def __init__(self, base, *, excluded=(), included=()):
        if isinstance(base, OccupancyView):
            self.base = base.base
            excluded = (base.excluded | frozenset(excluded)) - frozenset(included)
            included = (base.included | frozenset(included)) - excluded
        else:
            self.base = base
            excluded = frozenset(excluded)
            included = frozenset(included) - excluded
        self.excluded = frozenset(excluded)
        self.included = frozenset(included)

    @property
    def version(self):
        return (
            id(self.base), getattr(self.base, "version", None),
            self.excluded, self.included,
        )

    def __contains__(self, cell):
        if cell in self.included:
            return True
        if cell in self.excluded:
            return False
        return cell in self.base

    def __iter__(self):
        for cell in self.base:
            if cell not in self.excluded and cell not in self.included:
                yield cell
        for cell in self.included:
            if cell not in self.base:
                yield cell

    def __len__(self):
        return len(self.base) - sum(cell in self.base for cell in self.excluded) + sum(
            cell not in self.base for cell in self.included
        )


def without_occupancy_cells(occupied, *cells):
    if isinstance(occupied, (VersionedSet, OccupancyView)):
        return OccupancyView(occupied, excluded=cells)
    blocked = set(occupied)
    blocked.difference_update(cells)
    return blocked


def with_occupancy_cells(occupied, *cells):
    if isinstance(occupied, (VersionedSet, OccupancyView)):
        return OccupancyView(occupied, included=cells)
    blocked = set(occupied)
    blocked.update(cells)
    return blocked


def _blocked_cache_token(blocked):
    if isinstance(blocked, OccupancyView):
        # Fresh views over the same base generation and overlays share a key.
        return ("view", blocked.version)
    version = getattr(blocked, "version", None)
    if version is not None:
        try:
            hash(version)
        except TypeError:
            pass
        else:
            return ("version", id(blocked), version)
    # Generic callers get exact deduplication. Production uses occupancy views,
    # so this O(N) fallback is off the hot path.
    return ("snapshot", frozenset(blocked))


class PathfindingBudget:
    """Per-level path query budget with exact-input, per-tick deduplication.

    Exact query deduplication is scoped to one tick. Per-entity route tails may
    survive across ticks, but their next cell is revalidated against current
    occupancy and terrain before reuse.
    """

    def __init__(self, bfs_step, max_requests=32, bfs_path=None):
        self._bfs_step = bfs_step
        self._bfs_path = bfs_path
        self.max_requests = max(0, int(max_requests))
        self.requests = 0
        self.cache_hits = 0
        self.route_reuses = 0
        self.budget_skips = 0
        self.elapsed_ms = 0.0
        self.decisions = 0
        self.decision_skips = 0
        self._cache = {}

    def step(self, grid, start, goal, blocked, max_dist=12):
        start, goal = tuple(start), tuple(goal)
        # Occupancy changes as NPCs move during a tick. Keep the cache key
        # independent of the potentially-large blocked set, then validate the
        # cached first step against current occupancy before reusing it.
        key = (
            "step", id(grid), start, goal, _blocked_cache_token(blocked),
            int(max_dist),
        )
        cached = self._cache.get(key)
        if cached is not None:
            dx, dy = cached
            next_cell = (start[0] + dx, start[1] + dy)
            adjacent = abs(dx) + abs(dy) == 1
            if adjacent and (next_cell == goal or next_cell not in blocked):
                self.cache_hits += 1
                return cached
            self._cache.pop(key, None)

        if self.requests >= self.max_requests:
            self.budget_skips += 1
            return None
        started = perf_counter()
        try:
            result = self._bfs_step(
                grid, start, goal, blocked, max_dist=max_dist,
            )
        finally:
            self.elapsed_ms += (perf_counter() - started) * 1000.0
        self.requests += 1
        if result is not None:
            self._cache[key] = result
        return result

    def step_for_npc(
        self, npc, grid, start, goal, blocked, max_dist=12, walkable=None,
    ):
        """Reuse an NPC's remaining route while its next cell stays valid."""
        start, goal = tuple(start), tuple(goal)
        blocked_now = blocked
        cached_goal = getattr(npc, "ai_cached_path_goal", None)
        cached_from = getattr(npc, "ai_cached_path_from", None)
        cached_limit = getattr(npc, "ai_cached_path_max_dist", None)
        cached_grid = getattr(npc, "ai_cached_path_grid", None)
        cached_path = getattr(npc, "ai_cached_path", None)

        if (
            cached_goal == goal and cached_from == start
            and cached_limit == max_dist and cached_grid == id(grid)
        ):
            if cached_path:
                next_cell = cached_path[0]
                adjacent = (
                    abs(next_cell[0] - start[0]) + abs(next_cell[1] - start[1]) == 1
                )
                valid = (
                    adjacent and (
                        next_cell == goal
                        or (
                            next_cell not in blocked_now
                            and (walkable is None or walkable(grid, *next_cell))
                        )
                    )
                )
                if valid:
                    self.route_reuses += 1
                    npc.ai_cached_path = cached_path[1:]
                    npc.ai_cached_path_from = next_cell
                    return (next_cell[0] - start[0], next_cell[1] - start[1])
        npc.ai_cached_path = None
        npc.ai_cached_path_goal = None
        npc.ai_cached_path_from = None
        npc.ai_cached_path_grid = id(grid)
        if start == goal:
            npc.ai_cached_path = []
            npc.ai_cached_path_goal = goal
            npc.ai_cached_path_from = start
            npc.ai_cached_path_max_dist = max_dist
            return None
        if self._bfs_path is None:
            return self.step(grid, start, goal, blocked_now, max_dist=max_dist)
        # Do not hash the complete occupancy set for every path request.
        # A cached route is reusable if every remaining cell is still legal;
        # newly opened shortcuts need not invalidate a still-valid route.
        key = (
            "path", id(grid), start, goal, _blocked_cache_token(blocked),
            int(max_dist),
        )
        cached_path = self._cache.get(key)
        path = list(cached_path) if cached_path else None
        if path is not None:
            previous = start
            valid = True
            for cell in path:
                adjacent = (
                    abs(cell[0] - previous[0]) + abs(cell[1] - previous[1]) == 1
                )
                if (not adjacent
                        or (cell != goal and cell in blocked_now)
                        or (walkable is not None and not walkable(grid, *cell))):
                    valid = False
                    break
                previous = cell
            valid = valid and previous == goal
            if valid:
                self.cache_hits += 1
            else:
                self._cache.pop(key, None)
                path = None

        if path is None:
            if self.requests >= self.max_requests:
                self.budget_skips += 1
                return None
            started = perf_counter()
            try:
                path = list(self._bfs_path(
                    grid, start, goal, blocked, max_dist=max_dist,
                ) or ())
            finally:
                self.elapsed_ms += (perf_counter() - started) * 1000.0
            self.requests += 1
            if path:
                self._cache[key] = tuple(path)
        npc.ai_cached_path_goal = goal
        npc.ai_cached_path_from = start
        npc.ai_cached_path_max_dist = max_dist
        npc.ai_cached_path_grid = id(grid)
        if not path:
            npc.ai_cached_path = []
            return None
        next_cell = path[0]
        npc.ai_cached_path = path[1:]
        npc.ai_cached_path_from = next_cell
        if next_cell != goal and (
            next_cell in blocked_now
            or (walkable is not None and not walkable(grid, *next_cell))
        ):
            npc.ai_cached_path = None
            npc.ai_cached_path_goal = None
            npc.ai_cached_path_from = None
            return None
        return (next_cell[0] - start[0], next_cell[1] - start[1])

    def cached_step(self, npc, grid, start, blocked, walkable=None):
        """Advance along a previously chosen route without rerunning Utility AI."""
        start = tuple(start)
        path = getattr(npc, "ai_cached_path", None)
        next_cell = path[0] if path else None
        if (
            getattr(npc, "ai_cached_path_grid", None) != id(grid)
            or getattr(npc, "ai_cached_path_from", None) != start
            or next_cell is None
        ):
            return None
        adjacent = (
            abs(next_cell[0] - start[0]) + abs(next_cell[1] - start[1]) == 1
        )
        goal = getattr(npc, "ai_cached_path_goal", None)
        valid = adjacent and (
            next_cell == goal
            or (
                next_cell not in blocked
                and (walkable is None or walkable(grid, *next_cell))
            )
        )
        if not valid:
            npc.ai_cached_path = None
            npc.ai_cached_path_goal = None
            npc.ai_cached_path_from = None
            return None
        self.route_reuses += 1
        npc.ai_cached_path = path[1:]
        npc.ai_cached_path_from = next_cell
        return (next_cell[0] - start[0], next_cell[1] - start[1])

    def for_npc(self, npc, walkable=None):
        return lambda grid, start, goal, blocked, max_dist=12: self.step_for_npc(
            npc, grid, start, goal, blocked, max_dist=max_dist, walkable=walkable,
        )

    def record(self, profiler=None, metrics=None):
        values = {
            "ai_path_requests": self.requests,
            "ai_path_cache_hits": self.cache_hits,
            "ai_path_route_reuses": self.route_reuses,
            "ai_path_budget_skips": self.budget_skips,
            "ai_path_time_ms": self.elapsed_ms,
            "ai_decisions": self.decisions,
            "ai_decision_skips": self.decision_skips,
        }
        if profiler is not None:
            for name, value in values.items():
                profiler.increment(name, value)
            observe = getattr(profiler, "observe", None)
            if callable(observe):
                observe("ai_pathfinding", self.elapsed_ms / 1000.0)
        if metrics is not None:
            for name, value in values.items():
                metrics[name] = metrics.get(name, 0) + value
        return values


def _stable_phase(npc, interval):
    seed = getattr(npc, "ai_schedule_seed", None)
    if seed is None:
        home = getattr(npc, "home_pos", None)
        if home is None:
            home = getattr(npc, "home", None)
        if home is None:
            home = (npc.x, npc.y)
        x, y = home
        identity = str(getattr(npc, "char", "")) + str(getattr(npc, "kind", ""))
        identity_score = sum(
            (index + 1) * ord(char) for index, char in enumerate(identity)
        )
        seed = int(x) * 31 + int(y) * 17 + identity_score
    return int(seed) % interval


def decision_interval(npc, distance, sight):
    """Return a deterministic AI update interval based on urgency and distance."""
    state = getattr(npc, "ai_state", "idle")
    if distance <= sight or state in (ATTACK, FLEE):
        return 1
    if state in (CHASE, INVESTIGATE, RETURN):
        return 2
    if distance <= sight * 2:
        return 2
    return 4


def should_update_npc(npc, tick, distance, sight, *, urgent=False):
    """Stagger low-priority decisions; nearby threats remain responsive every tick."""
    if urgent or distance <= sight:
        return True
    interval = decision_interval(npc, distance, sight)
    if interval <= 1:
        return True
    return int(tick) % interval == _stable_phase(npc, interval)


def rotated_entities(entities, tick):
    """Rotate deterministic processing order to prevent budget starvation."""
    items = list(entities)
    if len(items) < 2:
        return items
    offset = int(tick) % len(items)
    return items[offset:] + items[:offset]
