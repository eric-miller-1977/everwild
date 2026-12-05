#!/usr/bin/env python3
"""Headless deterministic client for observing and exercising NPC behavior.

This tool uses the public TCP/JSON Lines client protocol. It does not import
server modules, mutate server state directly, or run an AI loop inside the
server process.
"""
import argparse
from collections import defaultdict, deque
import json
import math
import random
import socket
import statistics
import time
from pathlib import Path


PROTOCOL_VERSION = 1
# The server's 64 KiB input cap does not constrain outbound state snapshots.
MAX_LINE_BYTES = 4 * 1024 * 1024
WALKABLE_TILES = {0, 3, 7, 8, 9, 10, 11, 12, 14}
NEIGHBORS = ((0, -1), (1, 0), (0, 1), (-1, 0))
ACTION_COOLDOWNS = {"move": 0.12, "attack": 0.45}


def visible_walkable_cells(state, walkable_tiles=WALKABLE_TILES):
    """Decode currently visible walkable cells from a protocol state packet."""
    view = state.get("view") or {}
    rows = view.get("rows") or ()
    try:
        x0, y0 = int(view["x0"]), int(view["y0"])
    except (KeyError, TypeError, ValueError):
        return set()

    cells = set()
    for row_index, row in enumerate(rows):
        if not isinstance(row, str):
            continue
        for column_index, symbol in enumerate(row):
            if "a" <= symbol <= "o":
                tile = ord(symbol) - ord("a")
                if tile in walkable_tiles:
                    cells.add((x0 + column_index, y0 + row_index))
    me = state.get("me") or {}
    if isinstance(me.get("x"), int) and isinstance(me.get("y"), int):
        cells.add((me["x"], me["y"]))
    return cells


def _hostile_entities(state):
    return [
        entity for entity in state.get("entities", ())
        if isinstance(entity, dict)
        and entity.get("att") == "hostile"
        and isinstance(entity.get("x"), int)
        and isinstance(entity.get("y"), int)
    ]


def _distance(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def _occupied_cells(state):
    occupied = {
        (entity["x"], entity["y"])
        for entity in state.get("entities", ())
        if isinstance(entity, dict)
        and isinstance(entity.get("x"), int)
        and isinstance(entity.get("y"), int)
    }
    occupied.update(
        (player["x"], player["y"])
        for player in state.get("players", ())
        if isinstance(player, dict)
        and isinstance(player.get("x"), int)
        and isinstance(player.get("y"), int)
    )
    return occupied


def _first_step_to_adjacent_cell(state, target, walkable, occupied):
    """Find a cardinal shortest path to a free cell adjacent to target."""
    me = state.get("me") or {}
    start = (me.get("x"), me.get("y"))
    if not all(isinstance(value, int) for value in start):
        return None
    goals = {
        (target["x"] + dx, target["y"] + dy)
        for dx, dy in NEIGHBORS
    }
    goals &= walkable
    goals -= occupied
    if start in goals:
        return None

    queue = deque([start])
    parent = {start: None}
    destination = None
    while queue:
        current = queue.popleft()
        for dx, dy in NEIGHBORS:
            neighbor = (current[0] + dx, current[1] + dy)
            if (neighbor in parent or neighbor not in walkable
                    or (neighbor in occupied and neighbor not in goals)):
                continue
            parent[neighbor] = current
            if neighbor in goals:
                destination = neighbor
                queue.clear()
                break
            queue.append(neighbor)

    if destination is None:
        return None
    node = destination
    while parent[node] != start:
        node = parent[node]
    return {"t": "move", "dx": node[0] - start[0], "dy": node[1] - start[1]}


def _engage_action(state, walkable, occupied):
    me = state.get("me") or {}
    start = (me.get("x"), me.get("y"))
    hostiles = _hostile_entities(state)
    if not all(isinstance(value, int) for value in start) or not hostiles:
        return None
    target = min(
        hostiles,
        key=lambda entity: (
            _distance(start, (entity["x"], entity["y"])),
            str(entity.get("name", "")), entity["y"], entity["x"],
        ),
    )
    dx, dy = target["x"] - start[0], target["y"] - start[1]
    if max(abs(dx), abs(dy)) <= 1:
        return {
            "t": "attack",
            "dx": (dx > 0) - (dx < 0),
            "dy": (dy > 0) - (dy < 0),
        }
    return _first_step_to_adjacent_cell(state, target, walkable, occupied)


def _flee_action(state, walkable, occupied):
    me = state.get("me") or {}
    start = (me.get("x"), me.get("y"))
    hostiles = _hostile_entities(state)
    if not all(isinstance(value, int) for value in start) or not hostiles:
        return None
    choices = []
    for dx, dy in NEIGHBORS:
        cell = (start[0] + dx, start[1] + dy)
        if cell not in walkable or cell in occupied:
            continue
        nearest_after = min(
            _distance(cell, (enemy["x"], enemy["y"])) for enemy in hostiles
        )
        nearest_before = min(
            _distance(start, (enemy["x"], enemy["y"])) for enemy in hostiles
        )
        if nearest_after > nearest_before:
            choices.append((nearest_after, cell[1], cell[0], dx, dy))
    if not choices:
        return None
    _, _, _, dx, dy = max(choices)
    return {"t": "move", "dx": dx, "dy": dy}


def choose_agent_action(state, policy, rng, retreat_threshold=0.35,
                        walkable_tiles=WALKABLE_TILES):
    """Return one deterministic client command for the selected policy."""
    if policy == "observe":
        return None

    walkable = visible_walkable_cells(state, walkable_tiles)
    occupied = _occupied_cells(state)
    me = state.get("me") or {}

    if policy == "wander":
        start = (me.get("x"), me.get("y"))
        if not all(isinstance(value, int) for value in start):
            return None
        choices = [
            (dx, dy) for dx, dy in NEIGHBORS
            if (start[0] + dx, start[1] + dy) in walkable
            and (start[0] + dx, start[1] + dy) not in occupied
        ]
        if not choices:
            return None
        dx, dy = rng.choice(choices)
        return {"t": "move", "dx": dx, "dy": dy}

    if policy == "survive":
        hp, max_hp = me.get("hp"), me.get("maxhp")
        if (isinstance(hp, (int, float)) and isinstance(max_hp, (int, float))
                and max_hp > 0 and hp / max_hp <= retreat_threshold):
            return _flee_action(state, walkable, occupied)

    return _engage_action(state, walkable, occupied)


class ObservationMetrics:
    """Measure visible outcomes only; hidden server-side FSM state is not exposed."""

    def __init__(self):
        self.snapshot_count = 0
        self.entity_observations = 0
        self.hostile_observations = 0
        self.observed_entity_moves = 0
        self.observed_entity_hp_loss_events = 0
        self.observed_entity_hp_lost = 0
        self.unique_entity_signatures = set()
        self.last_tick = None
        self.last_state_at = None
        self._last_state_signature = None
        self.state_intervals_ms = []
        self.player_hp_min = None
        self.player_hp_max = None
        self.player_death_observed = False
        self._tracks = defaultdict(list)
        self._next_track_id = 1

    def observe(self, state, received_at):
        tick = state.get("tick")
        me = state.get("me") or {}
        entity_signature = tuple(sorted(
            json.dumps(item, sort_keys=True, ensure_ascii=True)
            for item in state.get("entities", ()) if isinstance(item, dict)
        ))
        state_signature = (
            me.get("x"), me.get("y"), me.get("hp"), me.get("maxhp"),
            bool(state.get("dead")), entity_signature,
        )
        same_tick = isinstance(tick, int) and tick == self.last_tick
        if same_tick and state_signature == self._last_state_signature:
            return
        if not same_tick:
            if self.last_state_at is not None:
                self.state_intervals_ms.append(
                    (received_at - self.last_state_at) * 1000.0
                )
            self.last_state_at = received_at
            self.last_tick = tick if isinstance(tick, int) else self.last_tick
        self._last_state_signature = state_signature
        self.snapshot_count += 1

        hp = me.get("hp")
        if isinstance(hp, (int, float)):
            self.player_hp_min = hp if self.player_hp_min is None else min(self.player_hp_min, hp)
            self.player_hp_max = hp if self.player_hp_max is None else max(self.player_hp_max, hp)
        self.player_death_observed = self.player_death_observed or bool(state.get("dead"))

        current_tracks = defaultdict(list)
        used_track_ids = set()
        entities = sorted(
            (item for item in state.get("entities", ()) if isinstance(item, dict)),
            key=lambda item: (
                str(item.get("kind", "")), str(item.get("ch", "")),
                str(item.get("name", "")), item.get("y", 0), item.get("x", 0),
            ),
        )
        for entity in entities:
            if not all(isinstance(entity.get(key), int) for key in ("x", "y")):
                continue
            signature = (
                str(entity.get("kind", "")), str(entity.get("ch", "")),
                str(entity.get("name", "")),
            )
            self.unique_entity_signatures.add(signature)
            self.entity_observations += 1
            if entity.get("att") == "hostile":
                self.hostile_observations += 1

            previous = [
                track for track in self._tracks[signature]
                if track["track_id"] not in used_track_ids
                and isinstance(tick, int)
                and 0 <= tick - track["tick"] <= 4
                and _distance((entity["x"], entity["y"]),
                              (track["x"], track["y"])) <= max(1, tick - track["tick"])
            ]
            match = min(
                previous,
                key=lambda track: (
                    _distance((entity["x"], entity["y"]), (track["x"], track["y"])),
                    track["track_id"],
                ),
                default=None,
            )
            if match is None:
                match = {
                    "track_id": self._next_track_id,
                    "x": entity["x"], "y": entity["y"],
                    "hp": entity.get("hp"), "tick": tick,
                }
                self._next_track_id += 1
            else:
                used_track_ids.add(match["track_id"])
                if (match["x"], match["y"]) != (entity["x"], entity["y"]):
                    self.observed_entity_moves += 1
                old_hp, new_hp = match.get("hp"), entity.get("hp")
                if (isinstance(old_hp, (int, float))
                        and isinstance(new_hp, (int, float)) and new_hp < old_hp):
                    self.observed_entity_hp_loss_events += 1
                    self.observed_entity_hp_lost += old_hp - new_hp
            updated = {
                "track_id": match["track_id"],
                "x": entity["x"], "y": entity["y"],
                "hp": entity.get("hp"), "tick": tick,
            }
            current_tracks[signature].append(updated)

        for signature, tracks in self._tracks.items():
            current_tracks[signature].extend(
                track for track in tracks
                if isinstance(tick, int) and 0 <= tick - track["tick"] <= 4
                and track["track_id"] not in used_track_ids
            )
        self._tracks = current_tracks

    def summary(self, elapsed_seconds, policy, actions_sent, errors):
        intervals = sorted(self.state_intervals_ms)
        p95 = intervals[max(0, math.ceil(0.95 * len(intervals)) - 1)] if intervals else None
        return {
            "policy": policy,
            "elapsed_seconds": round(elapsed_seconds, 3),
            "snapshots": self.snapshot_count,
            "last_tick": self.last_tick,
            "actions_sent": actions_sent,
            "server_errors": errors,
            "unique_visible_entity_signatures": len(self.unique_entity_signatures),
            "entity_observations": self.entity_observations,
            "hostile_observations": self.hostile_observations,
            "observed_entity_moves": self.observed_entity_moves,
            "observed_entity_hp_loss_events": self.observed_entity_hp_loss_events,
            "observed_entity_hp_lost": self.observed_entity_hp_lost,
            "player_hp_min": self.player_hp_min,
            "player_hp_max": self.player_hp_max,
            "player_death_observed": self.player_death_observed,
            "state_interval_avg_ms": (
                round(statistics.fmean(intervals), 2) if intervals else None
            ),
            "state_interval_p95_ms": round(p95, 2) if p95 is not None else None,
        }


def _write_record(stream, direction, message, started_at):
    stream.write(json.dumps({
        "timestamp": time.time(),
        "elapsed_ms": round((time.monotonic() - started_at) * 1000.0, 3),
        "direction": direction,
        "message": message,
    }, ensure_ascii=False) + "\n")
    stream.flush()


def run_testlab(args):
    started_at = time.monotonic()
    deadline = started_at + args.duration
    metrics = ObservationMetrics()
    actions_sent = 0
    server_errors = 0
    request_number = 0
    last_action_tick = None
    last_action_at = {}
    last_ping_at = started_at
    rng = random.Random(args.seed)
    buffer = bytearray()
    welcomed = False
    walkable_tiles = WALKABLE_TILES

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as log_stream:
        with socket.create_connection((args.host, args.port), timeout=5.0) as sock:
            sock.settimeout(1.0)
            hello = {
                "t": "hello", "name": args.name,
                "half_w": args.half_w, "half_h": args.half_h,
            }
            sock.sendall((json.dumps(hello) + "\n").encode("utf-8"))
            _write_record(log_stream, "outbound", hello, started_at)

            while time.monotonic() < deadline:
                try:
                    chunk = sock.recv(65536)
                except socket.timeout:
                    now = time.monotonic()
                    if now - last_ping_at >= 30.0:
                        ping = {"t": "ping"}
                        sock.sendall((json.dumps(ping) + "\n").encode("utf-8"))
                        _write_record(log_stream, "outbound", ping, started_at)
                        last_ping_at = now
                    continue
                if not chunk:
                    break
                buffer.extend(chunk)

                while b"\n" in buffer:
                    raw_line, _, remainder = buffer.partition(b"\n")
                    buffer = bytearray(remainder)
                    if not raw_line:
                        continue
                    if len(raw_line) > MAX_LINE_BYTES:
                        raise RuntimeError("server snapshot exceeded the 4 MiB TestLab safety limit")
                    try:
                        message = json.loads(raw_line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise RuntimeError(f"invalid server JSON line: {exc}") from exc
                    if not isinstance(message, dict):
                        continue
                    _write_record(log_stream, "inbound", message, started_at)

                    kind = message.get("t")
                    if kind == "welcome":
                        if message.get("version") != PROTOCOL_VERSION:
                            raise RuntimeError(
                                "protocol version mismatch: "
                                f"server={message.get('version')}, client={PROTOCOL_VERSION}"
                            )
                        server_tiles = message.get("tiles")
                        if isinstance(server_tiles, list):
                            advertised = {
                                tile.get("id") for tile in server_tiles
                                if isinstance(tile, dict)
                                and isinstance(tile.get("id"), int)
                                and not isinstance(tile.get("id"), bool)
                                and tile.get("walkable") is True
                            }
                            if advertised:
                                walkable_tiles = advertised
                        welcomed = True
                    elif kind == "error":
                        server_errors += 1
                        if not welcomed:
                            raise RuntimeError(
                                message.get("text") or "server rejected the hello message"
                            )
                    elif kind == "state":
                        metrics.observe(message, time.monotonic())
                        tick = message.get("tick")
                        if (args.policy != "observe" and isinstance(tick, int)
                                and tick != last_action_tick
                                and not message.get("dead")):
                            action = choose_agent_action(
                                message, args.policy, rng, args.retreat_threshold,
                                walkable_tiles=walkable_tiles,
                            )
                            if action is not None:
                                action_kind = action["t"]
                                now = time.monotonic()
                                cooldown = ACTION_COOLDOWNS.get(action_kind, 0.2)
                                if now - last_action_at.get(action_kind, 0.0) >= cooldown:
                                    request_number += 1
                                    action["req_id"] = f"npc-testlab-{request_number}"
                                    sock.sendall(
                                        (json.dumps(action, ensure_ascii=False) + "\n").encode("utf-8")
                                    )
                                    _write_record(log_stream, "outbound", action, started_at)
                                    actions_sent += 1
                                    last_action_at[action_kind] = now
                            last_action_tick = tick

                if len(buffer) > MAX_LINE_BYTES:
                    raise RuntimeError("server snapshot exceeded the 4 MiB TestLab safety limit")

        if not welcomed:
            raise RuntimeError("connection closed before the welcome handshake completed")
        elapsed = time.monotonic() - started_at
        summary = metrics.summary(elapsed, args.policy, actions_sent, server_errors)
        summary["welcomed"] = welcomed
        summary["seed"] = args.seed
        summary["jsonl_path"] = str(args.output)
        log_stream.write(json.dumps({
            "timestamp": time.time(), "direction": "summary", "message": summary,
        }, ensure_ascii=False) + "\n")
        log_stream.flush()
    return summary


def _positive_float(value):
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("value must be a finite number greater than zero")
    return parsed


def build_parser():
    parser = argparse.ArgumentParser(
        description="Headless deterministic Everwild NPC observation client",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7777)
    parser.add_argument("--name", default="NPC-TestLab")
    parser.add_argument("--duration", type=_positive_float, default=120.0)
    parser.add_argument("--seed", type=int, default=1,
                        help="deterministic agent tie-breaking seed")
    parser.add_argument("--policy", choices=("observe", "engage", "survive", "wander"),
                        default="observe")
    parser.add_argument("--retreat-threshold", type=float, default=0.35)
    parser.add_argument("--half-w", type=int, default=40)
    parser.add_argument("--half-h", type=int, default=40)
    parser.add_argument("--output", type=Path, default=Path("npc-testlab.jsonl"))
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if not 0.0 <= args.retreat_threshold <= 1.0:
        parser.error("--retreat-threshold must be between 0 and 1")
    if not 5 <= args.half_w <= 40 or not 5 <= args.half_h <= 40:
        parser.error("--half-w and --half-h must be between 5 and 40")
    try:
        summary = run_testlab(args)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"npc_testlab: {exc}\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
