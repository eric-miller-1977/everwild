"""Shared scheduling and bounded pathfinding work for NPC simulation."""
from time import perf_counter

from .states import ATTACK, CHASE, FLEE, INVESTIGATE, RETURN


class PathfindingBudget:
    """Per-level path query budget with exact-input, per-tick deduplication.

    Cache keys include the complete dynamic obstacle set, so a cached answer is
    reused only when the pathfinding problem is identical. The cache is scoped
    to one simulation tick and cannot return stale routes after movement.
    """

    def __init__(self, bfs_step, max_requests=32):
        self._bfs_step = bfs_step
        self.max_requests = max(0, int(max_requests))
        self.requests = 0
        self.cache_hits = 0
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

    def record(self, profiler=None, metrics=None):
        values = {
            "ai_path_requests": self.requests,
            "ai_path_cache_hits": self.cache_hits,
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
    home = getattr(npc, "home_pos", None)
    if home is None:
        home = getattr(npc, "home", (npc.x, npc.y))
    x, y = home
    identity = str(getattr(npc, "char", "")) + str(getattr(npc, "kind", ""))
    identity_score = sum((index + 1) * ord(char) for index, char in enumerate(identity))
    return (int(x) * 31 + int(y) * 17 + identity_score) % interval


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
