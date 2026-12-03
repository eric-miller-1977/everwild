"""Human-readable summaries for black-box Test Lab runs."""
from __future__ import annotations

from collections import Counter
from typing import Any


class AgentMetrics:
    """Collect only facts observable from actions and ordinary client state packets."""

    def __init__(self) -> None:
        self.action_counts: Counter[str] = Counter()
        self.positions: set[tuple[Any, Any, Any]] = set()
        self.depths: set[Any] = set()
        self.hostiles: set[tuple[Any, Any, Any, str]] = set()
        self.npcs: set[tuple[Any, Any, Any, str]] = set()
        self.move_attempts = 0
        self.min_hp: int | None = None
        self.initial_kills: int | None = None
        self.max_kills = 0
        self.response_total_ms = 0.0
        self.response_max_ms = 0.0
        self.response_count = 0
        self.npc_dialogue_packets = 0

    def observe_action(self, action: dict[str, Any]) -> None:
        kind = action.get("t", "unknown")
        self.action_counts[kind] += 1
        if kind == "move":
            self.move_attempts += 1

    def observe_response(self, elapsed_ms: float) -> None:
        self.response_total_ms += elapsed_ms
        self.response_max_ms = max(self.response_max_ms, elapsed_ms)
        self.response_count += 1

    def observe_dialogue(self, message: dict[str, Any]) -> None:
        if message.get("kind") == "npc":
            self.npc_dialogue_packets += 1

    def observe_state(self, state: dict[str, Any]) -> None:
        me = state.get("me") or {}
        level = state.get("level") or {}
        depth = level.get("depth")
        x, y = me.get("x"), me.get("y")
        if isinstance(x, int) and isinstance(y, int):
            self.positions.add((depth, x, y))
        if depth is not None:
            self.depths.add(depth)

        hp = me.get("hp")
        if isinstance(hp, int):
            self.min_hp = hp if self.min_hp is None else min(self.min_hp, hp)

        kills = me.get("kills")
        if isinstance(kills, int):
            if self.initial_kills is None:
                self.initial_kills = kills
            self.max_kills = max(self.max_kills, kills)

        for entity in state.get("entities") or []:
            if not isinstance(entity, dict):
                continue
            ex, ey = entity.get("x"), entity.get("y")
            if not isinstance(ex, int) or not isinstance(ey, int):
                continue
            name = str(entity.get("name") or entity.get("kind") or "entity")
            key = (depth, ex, ey, name)
            if (
                entity.get("kind") == "enemy"
                or entity.get("att") == "hostile"
                or entity.get("angry") is True
            ):
                self.hostiles.add(key)
            if entity.get("kind") == "peaceful":
                self.npcs.add(key)

    def summary(self) -> dict[str, Any]:
        response_avg = (
            self.response_total_ms / self.response_count
            if self.response_count else None
        )
        kills_delta = (
            max(0, self.max_kills - self.initial_kills)
            if self.initial_kills is not None else 0
        )
        return {
            "action_counts": dict(sorted(self.action_counts.items())),
            "move_attempts": self.move_attempts,
            "unique_positions": len(self.positions),
            "depths_visited": sorted(self.depths, key=str),
            "movement_stalled": self.move_attempts >= 5 and len(self.positions) <= 1,
            "hostile_entities_seen": len(self.hostiles),
            "npc_entities_seen": len(self.npcs),
            "npc_dialogue_packets": self.npc_dialogue_packets,
            "attacks_attempted": self.action_counts["attack"],
            "interactions_attempted": self.action_counts["interact"],
            "dialogue_choices_sent": self.action_counts["dialogue"],
            "respawns_attempted": self.action_counts["respawn"],
            "min_hp": self.min_hp,
            "kills_gained": kills_delta,
            "ack_total_ms": round(self.response_total_ms, 2),
            "ack_samples": self.response_count,
            "avg_ack_ms": round(response_avg, 2) if response_avg is not None else None,
            "max_ack_ms": round(self.response_max_ms, 2) if self.response_count else None,
        }


def format_report(results: list[dict[str, Any]], duration: float) -> str:
    """Format the run summary without implying that attempted actions succeeded."""
    totals: Counter[str] = Counter()
    for result in results:
        totals.update(result.get("metrics", {}).get("action_counts", {}))

    actions = sum(result.get("actions", 0) for result in results)
    states = sum(result.get("states", 0) for result in results)
    errors = sum(result.get("errors", 0) for result in results)
    violations = sum(result.get("violations", 0) for result in results)
    connected = sum(bool(result.get("connected")) for result in results)
    positions = sum(result.get("metrics", {}).get("unique_positions", 0) for result in results)
    hostiles = sum(result.get("metrics", {}).get("hostile_entities_seen", 0) for result in results)
    npcs = sum(result.get("metrics", {}).get("npc_entities_seen", 0) for result in results)
    dialogue_packets = sum(result.get("metrics", {}).get("npc_dialogue_packets", 0) for result in results)
    kills = sum(result.get("metrics", {}).get("kills_gained", 0) for result in results)
    stalled = [
        result["name"] for result in results
        if result.get("metrics", {}).get("movement_stalled")
    ]
    ack_total_ms = sum(
        result.get("metrics", {}).get("ack_total_ms", 0.0)
        for result in results
    )
    ack_samples = sum(
        result.get("metrics", {}).get("ack_samples", 0)
        for result in results
    )
    avg_ack = ack_total_ms / ack_samples if ack_samples else None
    max_ack_values = [
        result["metrics"]["max_ack_ms"]
        for result in results
        if result.get("metrics", {}).get("max_ack_ms") is not None
    ]
    max_ack = max(max_ack_values) if max_ack_values else None

    lines = [
        "Everwild Test Lab — Report",
        "=" * 34,
        f"Agents:             {connected}/{len(results)} connected",
        f"Duration:           {duration:.1f}s",
        f"Actions / states:   {actions} / {states}",
        f"Errors:             {errors}",
        f"Violations:         {violations}",
        "",
        "ACTIVITY (attempted actions)",
        f"  Move:             {totals['move']}",
        f"  Attack:           {totals['attack']}",
        f"  Interact:         {totals['interact']}",
        f"  Dialogue choice:  {totals['dialogue']}",
        f"  Wait:             {totals['wait']}",
        f"  Respawn:          {totals['respawn']}",
        "",
        "WORLD OBSERVATIONS",
        f"  Unique positions: {positions} (sum across agents)",
        f"  Hostile sightings:{hostiles:>6}",
        f"  NPC sightings:    {npcs}",
        f"  NPC dialogue packets: {dialogue_packets}",
        f"  Kills gained:     {kills}",
        f"  Movement stalled: {', '.join(stalled) if stalled else 'not detected'}",
        "",
        "ACK ROUND-TRIP",
        f"  Average:          {avg_ack:.2f} ms" if avg_ack is not None else "  Average:          n/a",
        f"  Maximum:          {max_ack:.2f} ms" if max_ack is not None else "  Maximum:          n/a",
        "",
        "PER AGENT",
    ]
    for result in results:
        metrics = result.get("metrics", {})
        depths = ",".join(map(str, metrics.get("depths_visited", []))) or "-"
        flags = " MOVEMENT_STALLED" if metrics.get("movement_stalled") else ""
        lines.append(
            f"  {result['name']}: actions={result['actions']} "
            f"positions={metrics.get('unique_positions', 0)} "
            f"depths={depths} min_hp={metrics.get('min_hp')} "
            f"kills=+{metrics.get('kills_gained', 0)}{flags}"
        )
    lines.extend([
        "",
        "Note: interactions, attacks and respawns are attempts, not proof of success.",
        "Only visible client state is measured; hidden server state is not inspected.",
    ])
    return "\n".join(lines)
