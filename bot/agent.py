"""Autonomous black-box test agent for the Everwild network protocol.

The agent uses only protocol packets and ordinary player commands. It never
imports server modules or reads server-side game state.
"""
from __future__ import annotations

import json
import math
import queue
import random
import secrets
import time
from collections import Counter, deque

from .brain import INPUT_SIZE, NeuralBrain
from .navigation import ExplorationMap, FLOOR_TILE, Navigator, discover_room_exits


# Stable tile IDs from server/game/config.py and the v1 welcome tile table.
TREE_TILE = 1
ROCK_TILE = 2
PROTOCOL_VERSION = 1

WEAPON_PRIORITY = (
    "king_blade", "crossbow", "bow", "hammer", "axe",
    "spear", "sword", "stone_weapon",
)
MELEE_REACH = {
    "king_blade": 1, "hammer": 1, "axe": 1, "spear": 2,
    "sword": 1,
}
RANGED_REACH = {"bow": 5, "crossbow": 6, "stone_weapon": 4}
DEBUG_CATEGORIES = frozenset({
    "goal", "movement", "combat", "survival", "exploration", "inventory",
})


def parse_debug_categories(value):
    """Parse comma-separated autoplay debug categories."""
    requested = {part.strip().lower() for part in (value or "").split(",")
                 if part.strip()}
    if "all" in requested:
        requested.remove("all")
        requested.update(DEBUG_CATEGORIES)
    unknown = requested - DEBUG_CATEGORIES
    if unknown:
        raise ValueError("unknown debug categories: " + ", ".join(sorted(unknown)))
    return frozenset(requested)


BOT_NAMES = (
    "Badger", "Cedar", "Comet", "Clover", "Ember", "Falcon",
    "Juniper", "Marten", "Moss", "Otter", "Pebble", "Raven",
    "Thistle", "Willow",
)


def random_bot_name():
    """Return a random one-word name without consuming the agent's RNG state."""
    return secrets.choice(BOT_NAMES)


TOOLS_FOR_TILE = {TREE_TILE: "hatchet", ROCK_TILE: "pickaxe"}
DIRECTIONS = (
    (1, 0), (0, 1), (-1, 0), (0, -1),
    (1, 1), (-1, 1), (-1, -1), (1, -1),
)
CARDINAL_DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))


class AutoPlayer:
    """Small reactive agent that plays through the public TCP client protocol."""

    def __init__(self, net, name, max_actions=0, report_interval=30.0,
                 action_delay=0.5, combat_debug=False, debug_categories=None,
                 event_recorder=None, viewer=None, brain=None):
        self.net = net
        self.event_recorder = event_recorder
        self.viewer = viewer
        self.stop_requested = False
        self.recent_logs = deque(maxlen=40)
        self.name = name
        self.brain = brain or NeuralBrain()
        self.max_actions = max(0, int(max_actions))
        self.report_interval = max(1.0, float(report_interval))
        self.action_delay = max(0.0, float(action_delay))
        self.debug_categories = frozenset(debug_categories or ())
        if combat_debug:
            self.debug_categories = self.debug_categories | {"combat"}
        self.combat_debug = "combat" in self.debug_categories  # legacy alias
        self.request_seq = 0
        self.last_action_errors = []
        self.last_action_ack = None
        self.welcome = None
        self.state = None
        self.actions = 0
        self.started = time.monotonic()
        self.last_report = self.started
        self.stats = Counter()
        self.rng = random.Random()
        self.failed_cells = {}
        self.navigator = Navigator()
        self.escape_room = None
        self.behavior_state = "normal"
        self.position_visits = Counter()
        self.exploration_maps = {}
        self.exploration_map = None
        self.map_key = None
        self.exploration_target = None
        self.missed_targets = {}
        self.current_goal = None
        self.goal_scores = {}
        self.packet_logs = []
        self.pending_attack = None
        self.roam_target = None
        self.failed_frontiers = {}
        self.last_move_direction = None
        self.last_decision = None
        self.pending_transition = None

    def _refresh_viewer(self):
        if self.viewer is not None:
            self.viewer.draw(self)

    def _emit(self, message):
        """Send diagnostics to the terminal, or to the optional spectator view."""
        if self.viewer is not None:
            self.recent_logs.append(str(message))
            self._refresh_viewer()
        else:
            print(str(message), flush=True)

    def _debug(self, category, message):
        if category in self.debug_categories:
            self._emit(f"[debug:{category}] {message}")

    @staticmethod
    def _inventory(me):
        return {str(item): int(count) for item, count in me.get("inventory", [])
                if isinstance(item, str) and isinstance(count, int)}

    @staticmethod
    def _distance(a, b):
        return max(abs(a[0] - b[0]), abs(a[1] - b[1]))

    @staticmethod
    def _angle(dx, dy):
        return math.degrees(math.atan2(dy, dx)) % 360

    def _read_packet(self, timeout=1.0):
        try:
            return self.net.inbox.get(timeout=timeout)
        except queue.Empty:
            return None

    def _wait_for_state(self, timeout=8.0, req_id=None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            packet = self._read_packet(min(0.5, deadline - time.monotonic()))
            if not packet:
                self._refresh_viewer()
                if self.stop_requested and req_id is None:
                    return self.state is not None
                continue
            kind = packet.get("t")
            if kind == "welcome":
                self.welcome = packet
            elif kind == "log":
                lines = [str(line) for line in packet.get("lines", [])]
                self.packet_logs.extend(lines)
                self.recent_logs.extend(lines)
                self._refresh_viewer()
            elif kind == "chat":
                self._emit(f'<{packet.get("from", "?")}> {packet.get("text", "")}')
            elif kind == "info":
                self._emit(packet.get("text", ""))
            elif kind == "state":
                self.state = packet
                self._known_map()
                if packet.get("ack") is not None:
                    self.last_action_ack = packet["ack"]
                self.stats["state_packets"] += 1
                self._finish_combat_journal(packet)
                self._refresh_viewer()
                return True
            elif kind == "_closed":
                self.stats["disconnects"] += 1
                self._emit("[bot] connection lost")
                return False
            elif kind == "error":
                self.stats["server_errors"] += 1
                self.last_action_errors.append(packet)
                self._emit(f"[bot] server error: {packet.get('text', 'unknown')}")
                if self.combat_debug and self.pending_attack:
                    self._emit(
                        "[combat-debug] server_error "
                        f"req_id={packet.get('req_id', '?')} "
                        f"code={packet.get('code', '?')} "
                        f"retry_after={packet.get('retry_after', '?')} "
                        f"text={packet.get('text', 'unknown')}"
                    )
            elif kind == "ack":
                ack_id = packet.get("req_id")
                self.last_action_ack = ack_id
                if req_id is not None and ack_id == req_id:
                    return True
        return self.state is not None

    def _finish_combat_journal(self, state):
        """Report attack outcomes using the server's actual log/state packets."""
        logs, self.packet_logs = self.packet_logs, []
        pending, self.pending_attack = self.pending_attack, None
        if pending:
            hit_line = next((line for line in logs if line.startswith("Ты бьёшь:")), None)
            miss_line = next((line for line in logs if line == "В той стороне никого."), None)
            target = None
            if pending.get("target_name"):
                target = next((
                    entity for entity in state.get("entities", [])
                    if entity.get("name") == pending["target_name"]
                    and int(entity.get("x", -999)) == pending["target_x"]
                    and int(entity.get("y", -999)) == pending["target_y"]
                ), None)
            target_hp = target.get("hp") if target else None
            if hit_line:
                outcome = "hit" if target else "hit_or_target_killed_or_out_of_view"
            elif miss_line:
                outcome = "miss"
                key = (pending.get("target_name"), pending.get("target_x"),
                       pending.get("target_y"))
                self.missed_targets[key] = time.monotonic() + 4.0
                self.stats["attack_miss"] += 1
            else:
                outcome = "no_confirming_server_log"
            if target and target_hp is not None and target_hp < pending["target_hp"]:
                outcome = "hit"
            elif target and target_hp == pending["target_hp"] and hit_line:
                outcome = "hit_log_but_hp_unchanged"
            me = state.get("me", {})
            if self.combat_debug:
                self._emit(
                    "[combat-debug] outcome "
                    f"req_id={pending.get('req_id', '?')} "
                    f"ack={self.last_action_ack!r} "
                    f"errors={[(e.get('code'), e.get('text')) for e in self.last_action_errors]!r} "
                    f"server_logs={logs!r}"
                )
            if self.combat_debug:
                self._emit(
                    "[combat] attack "
                    f"target={pending.get('target_name') or '?'} "
                    f"kind={pending.get('target_kind') or '?'} "
                    f"distance={pending.get('distance', '?')} "
                    f"weapon={pending.get('weapon') or '?'} "
                    f"angle={pending['angle']:.1f} "
                    f"player_hp={pending.get('player_hp', '?')}->{me.get('hp', '?')} "
                    f"target_hp={pending.get('target_hp', '?')}->{target_hp if target_hp is not None else '?'} "
                    f"result={outcome}"
                )
        # Keep every server combat-related log visible; do not guess its meaning.
        if self.combat_debug:
            for line in logs:
                if any(word in line.lower() for word in ("бьёт", "удар", "урон", "атак", "ранен")):
                    self._emit(f"[combat] server_log={line}")

    def _known_map(self):
        """Return the accumulated map, merging the latest server viewport."""
        if not self.state or not self.welcome:
            return {}, {}

        level = self.state.get("level", {})
        width = int(level.get("w", 0))
        height = int(level.get("h", 0))
        key = (
            level.get("name"), int(level.get("depth", 0)),
            bool(level.get("dungeon", False)), width, height,
        )
        if key != self.map_key:
            previous_key = self.map_key
            if key not in self.exploration_maps:
                visits = self.position_visits if previous_key is None else None
                self.exploration_maps[key] = ExplorationMap(
                    width, height, visits=visits,
                )
            self.exploration_map = self.exploration_maps[key]
            self.position_visits = self.exploration_map.visits
            self.map_key = key

            # Routes and temporary failures belong to the old level. Terrain
            # memory and visit counts remain stored in exploration_maps.
            self.navigator.clear()
            self.failed_cells.clear()
            self.failed_frontiers.clear()
            self.exploration_target = None
            self.roam_target = None
            self.escape_room = None
            self.behavior_state = "normal"
            self.last_move_direction = None
            self.current_goal = None
            if previous_key is not None:
                me = self.state.get("me", {})
                self.exploration_map.mark_visited((
                    int(me.get("x", 0)), int(me.get("y", 0)),
                ))

        view = self.state.get("view", {})
        self.exploration_map.observe_view(
            int(view.get("x0", 0)),
            int(view.get("y0", 0)),
            view.get("rows", []),
        )
        walkable = {
            int(tile["id"]): bool(tile.get("walkable"))
            for tile in self.welcome.get("tiles", [])
        }
        return self.exploration_map.cells, walkable

    def _blocked_cells(self):
        """Return occupied cells plus destinations that recently rejected movement."""
        now = time.monotonic()
        self.failed_cells = {
            cell: expires for cell, expires in self.failed_cells.items()
            if expires > now
        }
        blocked = {
            (int(e.get("x", -999)), int(e.get("y", -999)))
            for e in self.state.get("entities", [])
            if int(e.get("hp", 1)) > 0
        }
        blocked.update(
            (int(p.get("x", -999)), int(p.get("y", -999)))
            for p in self.state.get("players", [])
            if int(p.get("hp", 1)) > 0
        )
        blocked.update(self.failed_cells)
        return blocked

    def _move_destination_kind(self, state, destination):
        """Classify a rejected move using only the last known public state."""
        view = state.get("view", {})
        x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
        cells = {}
        for row_index, row in enumerate(view.get("rows", [])):
            for col_index, char in enumerate(row):
                if char == " ":
                    continue
                tile_id = ord(char.lower()) - ord("a")
                if tile_id >= 0:
                    cells[(x0 + col_index, y0 + row_index)] = tile_id
        walkable = {
            int(tile["id"]): bool(tile.get("walkable"))
            for tile in (self.welcome or {}).get("tiles", [])
        }

        entities = state.get("entities", [])
        if any(
            int(entity.get("hp", 1)) > 0
            and (int(entity.get("x", -999)), int(entity.get("y", -999))) == destination
            for entity in entities
        ):
            return "occupied"
        players = state.get("players", [])
        if any(
            int(player.get("hp", 1)) > 0
            and (int(player.get("x", -999)), int(player.get("y", -999))) == destination
            for player in players
        ):
            return "occupied"
        if destination not in cells:
            return "unknown"
        if not walkable.get(cells[destination], False):
            return "terrain"
        return "other"

    def _record_action_result(self, action, before, after):
        """Turn authoritative state changes into a small learning reward."""
        if not before or not after:
            return
        old_me, new_me = before.get("me", {}), after.get("me", {})
        old_pos = (int(old_me.get("x", 0)), int(old_me.get("y", 0)))
        new_pos = (int(new_me.get("x", 0)), int(new_me.get("y", 0)))
        old_hp = int(old_me.get("hp", 0))
        new_hp = int(new_me.get("hp", 0))
        reward = -0.01
        reward += (new_hp - old_hp) * 0.08
        reward += max(0, int(new_me.get("kills", 0)) - int(old_me.get("kills", 0))) * 0.75

        old_inventory = self._inventory(old_me)
        new_inventory = self._inventory(new_me)
        item_delta = sum(new_inventory.values()) - sum(old_inventory.values())
        reward += max(-0.2, min(0.2, item_delta * 0.025))

        known_now = len(self.exploration_map.cells) if self.exploration_map else 0
        known_before = self.last_decision[2] if self.last_decision else known_now
        newly_known = max(0, known_now - known_before)
        reward += min(0.35, newly_known * 0.025)

        if action.get("t") == "move":
            if new_pos != old_pos:
                self.stats["move_succeeded"] += 1
                previous_map_key = self.map_key
                self._known_map()
                if previous_map_key is None or previous_map_key == self.map_key:
                    was_visited = self.position_visits[new_pos] > 0
                    self.position_visits[new_pos] += 1
                    reward += 0.05 if was_visited else 0.30
                self.last_move_direction = (
                    new_pos[0] - old_pos[0], new_pos[1] - old_pos[1]
                )
                self._debug("movement", f"moved {old_pos}->{new_pos}")
                self.failed_cells.pop(new_pos, None)
            elif not after.get("dead") and new_hp > 0:
                destination = (
                    old_pos[0] + int(action.get("dx", 0)),
                    old_pos[1] + int(action.get("dy", 0)),
                )
                reason = self._move_destination_kind(before, destination)
                self._debug(
                    "movement",
                    f"blocked destination={destination} reason={reason}",
                )
                self.failed_cells[destination] = time.monotonic() + 8.0
                self.navigator.invalidate_cell(destination)
                self.stats["move_blocked"] += 1
                self.stats[f"move_blocked_{reason}"] += 1
                reward -= 0.40

        terminal = bool(after.get("dead") or new_hp <= 0)
        if terminal:
            reward -= 2.0
            self.stats["deaths"] += 1

        if self.last_decision is not None:
            state_features, intent, _ = self.last_decision
            if terminal:
                self.brain.learn_transition(
                    state_features, intent, reward,
                    [0.0] * INPUT_SIZE, (), done=True,
                )
                self.pending_transition = None
            else:
                self.pending_transition = (state_features, intent, reward)
            self.last_decision = None
        self.stats["learning_reward"] += round(reward, 3)

    def _finish_pending_learning(self, next_state=None, next_intents=(), done=False):
        """Complete the previous Q-learning transition when its next state exists."""
        if self.pending_transition is None:
            return
        state_features, intent, reward = self.pending_transition
        self.brain.learn_transition(
            state_features, intent, reward,
            next_state if next_state is not None else [0.0] * INPUT_SIZE,
            next_intents,
            done=done,
        )
        self.pending_transition = None

    def _path_step(self, goal_cells, goal_key=None):
        """Return the next route step, preserving a valid plan between turns."""
        me = self.state.get("me", {})
        start = (int(me.get("x", 0)), int(me.get("y", 0)))
        if goal_key is None:
            goal_key = ("goals", tuple(sorted(goal_cells)))
        if start in goal_cells or not goal_cells:
            self.navigator.forget_route(goal_key)
            return None
        cells, walkable = self._known_map()
        blocked = self._blocked_cells()
        return self.navigator.next_step(
            start, goal_cells, cells, walkable, blocked, goal_key=goal_key,
        )

    def _target_step(self, target):
        x, y = int(target["x"]), int(target["y"])
        goals = {(x + dx, y + dy) for dx, dy in DIRECTIONS}
        goal_key = ("combat", target.get("name"), x, y)
        return self._path_step(goals, goal_key=goal_key)

    def _interior_escape_step(self):
        """Move from a generated house interior through its actual door."""
        level = self.state.get("level", {})
        if level.get("dungeon"):
            if self.escape_room is not None:
                self.escape_room = None
                self.behavior_state = "normal"
                self.navigator.clear_prefix("escape_interior")
            return None

        me = self.state.get("me", {})
        start = (int(me.get("x", 0)), int(me.get("y", 0)))
        cells, walkable = self._known_map()
        if self.escape_room is None:
            if cells.get(start) != FLOOR_TILE:
                return None
            self.escape_room = discover_room_exits(
                start, cells, walkable,
                int(level.get("w", 0)), int(level.get("h", 0)),
            )
            if self.escape_room is None:
                return None
            self.behavior_state = "escape_interior"
            self.navigator.clear_prefix("escape_interior")
            self._debug(
                "movement",
                f"state=escape_interior floors={len(self.escape_room['floors'])}",
            )

        room = self.escape_room
        floors, exits = room["floors"], room["exits"]
        if start not in floors and start not in exits:
            self.escape_room = None
            self.behavior_state = "normal"
            self.navigator.clear_prefix("escape_interior")
            self._debug("movement", f"state=normal left_interior at={start}")
            return None

        blocked = self._blocked_cells()
        if start in exits:
            outside = exits[start]
            outside_tile = cells.get(outside)
            if (outside not in blocked
                    and (outside_tile is None or walkable.get(outside_tile, False))):
                return outside[0] - start[0], outside[1] - start[1]

        available_doors = set()
        for door, outside in exits.items():
            outside_tile = cells.get(outside)
            if door in blocked or outside in blocked:
                continue
            if outside_tile is None or walkable.get(outside_tile, False):
                available_doors.add(door)
        if start in exits:
            available_doors.discard(start)
        if not available_doors:
            self.navigator.clear_prefix("escape_interior")
            self._debug("movement", "escape_interior waiting_for_available_exit")
            return None

        goal_key = ("escape_interior", tuple(sorted(floors)),
                    tuple(sorted(available_doors)))
        return self._path_step(available_doors, goal_key=goal_key)

    def _best_weapon(self, inventory):
        for weapon in WEAPON_PRIORITY:
            if inventory.get(weapon, 0) <= 0:
                continue
            ammo = {"bow": "arrow", "crossbow": "bolt",
                    "stone_weapon": "stone"}.get(weapon)
            if ammo and inventory.get(ammo, 0) <= 0:
                continue
            return weapon
        return "sword" if inventory.get("sword", 0) else None

    def _nearest_hostile(self, me, entities):
        px, py = int(me["x"]), int(me["y"])
        now = time.monotonic()
        self.missed_targets = {
            key: expires for key, expires in self.missed_targets.items()
            if expires > now
        }
        targets = [
            e for e in entities
            if e.get("att") == "hostile" and int(e.get("hp", 0)) > 0
            and e.get("kind") not in ("chest", "livestock")
            and (e.get("name"), int(e["x"]), int(e["y"])) not in self.missed_targets
        ]
        return min(targets, key=lambda e: self._distance(
            (px, py), (int(e["x"]), int(e["y"]))), default=None)

    def _resource_target(self, me):
        cells, _ = self._known_map()
        px, py = int(me["x"]), int(me["y"])
        inventory = self._inventory(me)
        candidates = []
        occupied = self._blocked_cells()
        for (x, y), tile in cells.items():
            tool = TOOLS_FOR_TILE.get(tile)
            if tool and inventory.get(tool, 0) > 0 and (x, y) not in occupied:
                candidates.append((self._distance((px, py), (x, y)), x, y, tile, tool))
        for _, x, y, tile, tool in sorted(candidates):
            goals = {(x + dx, y + dy) for dx, dy in DIRECTIONS}
            step = self._path_step(goals, goal_key=("resource", x, y))
            if step is not None or (max(abs(x - px), abs(y - py)) == 1):
                return {"x": x, "y": y, "tile": tile, "tool": tool,
                        "step": step}
        return None

    def _frontier_step(self):
        """Choose a reachable frontier and keep its route until it is explored."""
        now = time.monotonic()
        self.failed_frontiers = {
            cell: expires for cell, expires in self.failed_frontiers.items()
            if expires > now
        }
        cells, walkable = self._known_map()
        level = self.state.get("level", {})
        width, height = int(level.get("w", 0)), int(level.get("h", 0))
        me = self.state.get("me", {})
        start = (int(me.get("x", 0)), int(me.get("y", 0)))
        blocked = self._blocked_cells()
        frontiers = self.exploration_map.frontier_cells(
            walkable, blocked,
        )
        self._debug(
            "exploration",
            f"map={len(cells)}/{width * height} "
            f"visited={sum(1 for count in self.position_visits.values() if count)} "
            f"frontiers={len(frontiers)}",
        )

        def probe_from(cell):
            unknown = [
                (dx, dy) for dx, dy in CARDINAL_DIRECTIONS
                if 0 <= cell[0] + dx < width
                and 0 <= cell[1] + dy < height
                and (cell[0] + dx, cell[1] + dy) not in cells
                and (cell[0] + dx, cell[1] + dy) not in blocked
            ]
            if not unknown:
                return None
            if self.last_move_direction in unknown:
                return self.last_move_direction
            return next(
                (direction for direction in CARDINAL_DIRECTIONS
                 if direction in unknown),
                None,
            )

        target = self.exploration_target
        if (
            target not in frontiers or target in blocked
            or target in self.failed_frontiers
        ):
            if target is not None:
                self.navigator.forget_route(("exploration", target))
            self.exploration_target = None
            target = None

        if target == start:
            step = probe_from(start)
            self.exploration_target = None
            self.navigator.forget_route(("exploration", target))
            if step is not None:
                return step
            target = None

        if target is not None:
            step = self._path_step({target}, goal_key=("exploration", target))
            if step is not None:
                return step
            self._debug("exploration", f"target_unreachable={target}")
            self.failed_frontiers[target] = now + 12.0
            self.navigator.forget_route(("exploration", target))
            self.exploration_target = None

        def target_score(cell):
            distance = self._distance(start, cell)
            visits = self.position_visits[cell]
            road_bonus = 3 if cells.get(cell) == 7 else 0
            return distance + visits * 4 - road_bonus, cell[1], cell[0]

        candidates = sorted(
            frontiers - blocked - set(self.failed_frontiers),
            key=target_score,
        )
        for candidate in candidates:
            if candidate == start:
                step = probe_from(start)
                if step is not None:
                    self.exploration_target = None
                    return step
                continue
            step = self._path_step(
                {candidate}, goal_key=("exploration", candidate)
            )
            if step is not None:
                self.exploration_target = candidate
                self._debug(
                    "exploration",
                    f"target_selected={candidate} tile={cells.get(candidate)}",
                )
                return step
            self.failed_frontiers[candidate] = now + 12.0
            self.navigator.forget_route(("exploration", candidate))

        self.exploration_target = None
        return None

    def _fallback_step(self):
        """Follow a persistent waypoint; never choose a random adjacent cell."""
        me = self.state.get("me", {})
        start = (int(me.get("x", 0)), int(me.get("y", 0)))
        cells, walkable = self._known_map()
        blocked = self._blocked_cells()

        if self.roam_target == start:
            self.navigator.forget_route(("roam", self.roam_target))
            self.roam_target = None
        if self.roam_target is not None and (
            self.roam_target in blocked
            or not walkable.get(cells.get(self.roam_target, -1), False)
        ):
            self.navigator.forget_route(("roam", self.roam_target))
            self.roam_target = None

        candidates = []
        if self.roam_target is not None:
            candidates.append(self.roam_target)
        candidates.extend(sorted(
            (
                cell for cell, tile in cells.items()
                if cell != start and cell not in blocked
                and walkable.get(tile, False)
                and cell != self.roam_target
            ),
            key=lambda cell: (
                self.position_visits[cell],
                self._distance(start, cell),
                cell[1], cell[0],
            ),
        ))

        for target in candidates:
            step = self._path_step({target}, goal_key=("roam", target))
            if step is not None:
                self.roam_target = target
                self._debug("exploration", f"roam_waypoint={target}")
                return step
            self.navigator.forget_route(("roam", target))
            if target == self.roam_target:
                self.roam_target = None

        # The server permits a one-cell diagonal move when its destination is
        # free, even if both side cells are occupied. Navigator deliberately
        # avoids corner cutting for planned routes, so use this exact server
        # rule only as a final escape from a locally boxed-in position.
        escape_options = []
        for index, (dx, dy) in enumerate(DIRECTIONS):
            destination = (start[0] + dx, start[1] + dy)
            if destination in blocked:
                continue
            tile = cells.get(destination)
            if tile is None or not walkable.get(tile, False):
                continue
            escape_options.append((
                self.position_visits[destination], index, dx, dy, destination
            ))

        if escape_options:
            _, _, dx, dy, destination = min(escape_options)
            self.roam_target = destination
            self._debug(
                "movement",
                f"emergency_escape_step={(dx, dy)} waypoint={destination}",
            )
            return dx, dy

        return None

    @staticmethod
    def _best_heal(inventory, hp, maxhp):
        """Choose the smallest available heal that meaningfully restores HP."""
        healing = {
            "egg": 2, "milk": 4, "meat": 5, "bread": 8,
            "potion": 12, "vegetable_stew": 12,
        }
        missing = max(0, maxhp - hp)
        available = [
            (amount, item) for item, amount in healing.items()
            if inventory.get(item, 0) > 0
        ]
        if not available:
            return None
        enough = [(amount, item) for amount, item in available
                  if amount >= min(missing, 5)]
        return min(enough or available)[1]

    def _state_features(self):
        """Encode the public game state as 16 bounded inputs for the network."""
        me = self.state.get("me", {})
        level = self.state.get("level", {})
        inventory = self._inventory(me)
        hp = max(0, int(me.get("hp", 0)))
        max_hp = max(1, int(me.get("maxhp", 1)))
        hp_ratio = min(1.0, hp / max_hp)
        cells, walkable = self._known_map()
        blocked = self._blocked_cells()
        frontiers = (
            self.exploration_map.frontier_cells(walkable, blocked)
            if self.exploration_map is not None else set()
        )
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        entities = self.state.get("entities", [])

        hostiles = [
            entity for entity in entities
            if entity.get("att") == "hostile"
            and int(entity.get("hp", 0)) > 0
            and entity.get("kind") not in ("chest", "livestock")
        ]
        prey = [
            entity for entity in entities
            if entity.get("kind") == "animal"
            and entity.get("ch") in ("k", "d", "e")
            and entity.get("owner") is None
            and int(entity.get("village", -1)) == -1
            and int(entity.get("hp", 0)) > 0
        ]
        resource_cells = [
            (x, y) for (x, y), tile in cells.items()
            if tile in TOOLS_FOR_TILE
            and inventory.get(TOOLS_FOR_TILE[tile], 0) > 0
            and (x, y) not in blocked
        ]
        position = (px, py)

        def nearest_distance(points):
            return min(
                (self._distance(position, point) for point in points),
                default=100,
            )

        hostile_distance = nearest_distance([
            (int(entity["x"]), int(entity["y"])) for entity in hostiles
        ])
        resource_distance = nearest_distance(resource_cells)
        frontier_distance = nearest_distance(frontiers)

        total_cells = max(1, int(level.get("w", 0)) * int(level.get("h", 0)))
        known_ratio = min(1.0, len(cells) / total_cells)
        visited_count = sum(1 for count in self.position_visits.values() if count > 0)
        visited_ratio = min(1.0, visited_count / total_cells)
        food_count = sum(
            inventory.get(item, 0)
            for item in ("egg", "milk", "meat", "bread", "vegetable_stew")
        )
        healing_count = food_count + inventory.get("potion", 0)
        tool_count = inventory.get("hatchet", 0) + inventory.get("pickaxe", 0)
        has_weapon = self._best_weapon(inventory) is not None

        return [
            hp_ratio,
            1.0 - hp_ratio,
            min(1.0, food_count / 10.0),
            min(1.0, healing_count / 8.0),
            min(1.0, len(hostiles) / 8.0),
            min(1.0, hostile_distance / 40.0),
            min(1.0, len(prey) / 8.0),
            min(1.0, len(resource_cells) / 20.0),
            min(1.0, resource_distance / 50.0),
            min(1.0, len(frontiers) / 100.0),
            min(1.0, frontier_distance / 100.0),
            known_ratio,
            visited_ratio,
            1.0 if has_weapon else 0.0,
            min(1.0, tool_count / 2.0),
            min(1.0, int(me.get("level", 1)) / 20.0),
        ]

    def _choose_goal(self, candidates):
        """Let the neural policy choose among actions that are currently valid."""
        if not candidates:
            candidates = [{
                "key": "wait", "name": "wait", "intent": "wait",
                "action": {"t": "wait"},
            }]
        features = self._state_features()
        intents = [item["intent"] for item in candidates]
        self._finish_pending_learning(features, intents, done=False)

        q_values = self.brain.predict(features)
        chosen_intent = self.brain.choose(features, intents)
        chosen = next(item for item in candidates
                      if item["intent"] == chosen_intent)
        self.goal_scores = {
            item["intent"]: round(q_values[item["intent"]], 3)
            for item in candidates
        }
        if chosen["key"] != self.current_goal:
            self.stats["goal_switches"] += 1
        self.current_goal = chosen["key"]
        self.stats[f"goal_{chosen_intent}"] += 1
        known_cells = len(self.exploration_map.cells) if self.exploration_map else 0
        self.last_decision = (features, chosen_intent, known_cells)
        self._debug(
            "goal",
            f"neural_intent={chosen_intent} "
            f"q={q_values[chosen_intent]:.3f} epsilon={self.brain.epsilon:.3f} "
            f"available={json.dumps(self.goal_scores, ensure_ascii=False)}",
        )
        return chosen

    def decide(self):
        packet = self.state
        if not packet:
            return None
        me = packet.get("me", {})
        inventory = self._inventory(me)
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        if packet.get("dead") or int(me.get("hp", 0)) <= 0:
            self._finish_pending_learning(done=True)
            self.current_goal = None
            self.stats["deaths"] += 1
            return {"t": "respawn"}

        hp = int(me.get("hp", 0))
        maxhp = max(1, int(me.get("maxhp", 1)))
        best_weapon = self._best_weapon(inventory)
        entities = packet.get("entities", [])
        candidates = []

        # Exiting a house is a valid intention, not a profession.
        escape_step = self._interior_escape_step()
        if self.behavior_state == "escape_interior":
            escape_action = (
                {"t": "move", "dx": escape_step[0], "dy": escape_step[1]}
                if escape_step else {"t": "wait"}
            )
            candidates.append({
                "key": "escape:interior", "name": "escape",
                "intent": "escape", "action": escape_action,
            })

        # The network learns when spending food or a potion is worthwhile.
        heal_item = self._best_heal(inventory, hp, maxhp)
        if heal_item and hp < maxhp:
            candidates.append({
                "key": "survival", "name": "survival",
                "intent": "survival",
                "action": {"t": "use", "item": heal_item},
            })

        hostile = self._nearest_hostile(me, entities)
        if hostile:
            dx, dy = int(hostile["x"]) - px, int(hostile["y"]) - py
            weapon = me.get("weapon") or best_weapon or "sword"
            reach = RANGED_REACH.get(weapon, MELEE_REACH.get(weapon, 1))
            distance = math.hypot(dx, dy)
            if distance <= reach + 0.5:
                combat_action = {"t": "attack", "angle": self._angle(dx, dy)}
            else:
                step = self._target_step(hostile)
                combat_action = (
                    {"t": "move", "dx": step[0], "dy": step[1]}
                    if step else None
                )
            if combat_action:
                if best_weapon and me.get("weapon") != best_weapon:
                    combat_action = {"t": "equip", "item": best_weapon}
                target_key = (
                    hostile.get("name") or hostile.get("kind") or "hostile",
                    int(hostile["x"]), int(hostile["y"]),
                )
                candidates.append({
                    "key": f"combat:{target_key}", "name": "combat",
                    "intent": "combat", "action": combat_action,
                })

        # Resource work is available to every bot that owns the required tool.
        resource = self._resource_target(me)
        if resource:
            dx, dy = resource["x"] - px, resource["y"] - py
            if max(abs(dx), abs(dy)) == 1:
                work_action = {"t": "tool", "dx": dx, "dy": dy}
            elif resource["step"]:
                work_action = {
                    "t": "move", "dx": resource["step"][0],
                    "dy": resource["step"][1],
                }
            else:
                work_action = None
            if work_action:
                if me.get("tool") != resource["tool"]:
                    work_action = {"t": "equip", "item": resource["tool"]}
                candidates.append({
                    "key": f"gather:{resource['x']}:{resource['y']}",
                    "name": "gather", "intent": "gather",
                    "action": work_action,
                })

        # Wild prey is another possible activity for every bot.
        prey = [
            entity for entity in entities
            if entity.get("ch") in ("k", "d", "e")
            and entity.get("kind") == "animal"
            and entity.get("owner") is None
            and int(entity.get("village", -1)) == -1
            and int(entity.get("hp", 0)) > 0
        ]
        if prey:
            target = min(prey, key=lambda entity: self._distance(
                (px, py), (int(entity["x"]), int(entity["y"]))
            ))
            dx, dy = int(target["x"]) - px, int(target["y"]) - py
            weapon = me.get("weapon") or best_weapon or "sword"
            reach = RANGED_REACH.get(weapon, MELEE_REACH.get(weapon, 1))
            if math.hypot(dx, dy) <= reach + 0.5:
                hunt_action = {"t": "attack", "angle": self._angle(dx, dy)}
            else:
                step = self._target_step(target)
                hunt_action = (
                    {"t": "move", "dx": step[0], "dy": step[1]}
                    if step else None
                )
            if hunt_action:
                if best_weapon and me.get("weapon") != best_weapon:
                    hunt_action = {"t": "equip", "item": best_weapon}
                candidates.append({
                    "key": f"hunt:{target.get('name', 'prey')}:{target['x']}:{target['y']}",
                    "name": "hunt", "intent": "hunt", "action": hunt_action,
                })

        frontier_step = self._frontier_step()
        if frontier_step:
            self._debug(
                "exploration",
                f"frontier_step={frontier_step} from=({px},{py})",
            )
            candidates.append({
                "key": "explore:frontier", "name": "explore",
                "intent": "explore",
                "action": {
                    "t": "move", "dx": frontier_step[0], "dy": frontier_step[1],
                },
            })

        if best_weapon and me.get("weapon") != best_weapon:
            candidates.append({
                "key": "prepare:weapon", "name": "prepare",
                "intent": "prepare",
                "action": {"t": "equip", "item": best_weapon},
            })

        candidates.append({
            "key": "wait", "name": "wait", "intent": "wait",
            "action": {"t": "wait"},
        })
        chosen = self._choose_goal(candidates)
        return chosen["action"]

    def _report(self, force=False):
        now = time.monotonic()
        if not force and now - self.last_report < self.report_interval:
            return
        if self.viewer is not None:
            self.stats.clear()
            self.last_report = now
            self._refresh_viewer()
            return
        elapsed = max(0.001, now - self.started)
        fields = " ".join(f"{k}={v}" for k, v in sorted(self.stats.items()))
        navigation = json.dumps(dict(self.navigator.stats), ensure_ascii=False,
                                sort_keys=True)
        me = (self.state or {}).get("me", {})
        map_summary = "-"
        if self.exploration_map is not None:
            visited = sum(1 for count in self.position_visits.values() if count)
            map_summary = (
                f"{len(self.exploration_map.cells)}/{self.exploration_map.total_cells} "
                f"visited={visited}"
            )
        print(
            f"[bot] {elapsed:.1f}s actions={self.actions} "
            f"pos=({me.get('x', '?')},{me.get('y', '?')}) "
            f"hp={me.get('hp', '?')}/{me.get('maxhp', '?')} "
            f"level={me.get('level', '?')} kills={me.get('kills', '?')} "
            f"map={map_summary} "
            f"state={self.behavior_state} "
            f"brain_steps={self.brain.training_steps} "
            f"epsilon={self.brain.epsilon:.3f} "
            f"goal={self.current_goal or '-'} "
            f"goal_scores={json.dumps(self.goal_scores, ensure_ascii=False)} "
            f"inventory={json.dumps(self._inventory(me), ensure_ascii=False)} "
            f"navigation={navigation} {fields}",
            flush=True,
        )
        self.stats.clear()
        self.last_report = now

    def run(self):
        if not self._wait_for_state():
            if self.stop_requested:
                return 0
            self._emit("[bot] did not receive initial state")
            return 1
        if not self.welcome or self.welcome.get("version") != PROTOCOL_VERSION:
            version = self.welcome.get("version") if self.welcome else None
            self._emit(
                f"[bot] incompatible protocol version: server={version}, "
                f"supported={PROTOCOL_VERSION}"
            )
            close = getattr(self.net, "close", None)
            if close is not None:
                close()
            return 2
        self._emit(
            f"[bot] connected as {self.name}; neural learning mode started"
        )
        if self.event_recorder:
            self.event_recorder.record(
                "run_start", name=self.name,
                protocol_version=self.welcome.get("version"),
            )
        self._known_map()
        me = self.state.get("me", {})
        self.position_visits[(int(me.get("x", 0)), int(me.get("y", 0)))] += 1
        try:
            while (not self.stop_requested
                   and (self.max_actions <= 0 or self.actions < self.max_actions)):
                action = self.decide()
                if action is None:
                    if not self._wait_for_state() or self.stop_requested:
                        break
                    continue
                self.request_seq += 1
                req_id = f"{self.name}:bot:{self.request_seq}"
                self.last_action_errors = []
                self.last_action_ack = None
                if action.get("t") == "equip":
                    self._debug("inventory", f"equip item={action.get('item')}")
                if action.get("t") == "attack":
                    me = self.state.get("me", {})
                    hostile = self._nearest_hostile(me, self.state.get("entities", []))
                    if hostile:
                        dx = int(hostile["x"]) - int(me.get("x", 0))
                        dy = int(hostile["y"]) - int(me.get("y", 0))
                        self.pending_attack = {
                            "target_name": hostile.get("name"),
                            "target_kind": hostile.get("kind"),
                            "target_x": int(hostile["x"]),
                            "target_y": int(hostile["y"]),
                            "target_hp": int(hostile.get("hp", 0)),
                            "distance": round(math.hypot(dx, dy), 2),
                            "weapon": me.get("weapon"),
                            "angle": float(action.get("angle", 0.0)),
                            "player_hp": me.get("hp"),
                            "req_id": req_id,
                        }
                        if self.combat_debug:
                            self._emit(
                                "[combat-debug] send "
                                f"req_id={req_id} player=({me.get('x')},{me.get('y')}) "
                                f"target=({hostile.get('x')},{hostile.get('y')}) "
                                f"target_hp={hostile.get('hp')} weapon={me.get('weapon')} "
                                f"angle={float(action.get('angle', 0.0)):.1f}"
                            )
                before_state = self.state
                if self.event_recorder:
                    self.event_recorder.record(
                        "decision", req_id=req_id, action=action,
                        goal=self.current_goal,
                        behavior_state=self.behavior_state,
                    )
                self.net.send(req_id=req_id, **action)
                self.actions += 1
                self.stats[action["t"]] += 1
                if self.action_delay:
                    time.sleep(self.action_delay)
                if not self._wait_for_state(req_id=req_id):
                    break
                self._record_action_result(action, before_state, self.state)
                if self.stop_requested:
                    break
                if self.event_recorder:
                    before_me = (before_state or {}).get("me", {})
                    after_me = self.state.get("me", {})
                    self.event_recorder.record(
                        "action_result", req_id=req_id, action=action,
                        before_position=[before_me.get("x"), before_me.get("y")],
                        after_position=[after_me.get("x"), after_me.get("y")],
                        before_hp=before_me.get("hp"), after_hp=after_me.get("hp"),
                        dead=self.state.get("dead", False),
                    )
                self._report()
        except KeyboardInterrupt:
            self._emit("[bot] stopped by user")
        finally:
            self._finish_pending_learning(done=True)
            try:
                self.brain.save()
            except OSError as exc:
                self._emit(f"[brain] could not save model: {exc}")
            self._report(force=True)
            if self.event_recorder:
                self.event_recorder.record(
                    "run_end", actions=self.actions, stats=dict(self.stats),
                    navigation=dict(self.navigator.stats),
                )
            close = getattr(self.net, "close", None)
            if close is not None:
                close()
            else:
                try:
                    self.net.sock.close()
                except OSError:
                    pass
        return 0
