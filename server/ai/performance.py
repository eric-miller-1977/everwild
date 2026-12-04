"""Shared scheduling and bounded pathfinding work for NPC simulation."""
from time import perf_counter

from .states import ATTACK, CHASE, FLEE, INVESTIGATE, RETURN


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
        key = (
            id(grid), tuple(start), tuple(goal), frozenset(blocked), int(max_dist),
        )
        if key in self._cache:
            self.cache_hits += 1
            return self._cache[key]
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
        blocked_key = frozenset(blocked)
        key = (id(grid), start, goal, blocked_key, int(max_dist))
        if key in self._cache:
            self.cache_hits += 1
            path = list(self._cache[key] or ())
        else:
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
            profiler.observe("ai_pathfinding", self.elapsed_ms / 1000.0)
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
