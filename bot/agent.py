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

from .navigation import FLOOR_TILE, Navigator, can_step, discover_room_exits
from .combat import best_attack_angle
from .roles import ROLES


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
                 event_recorder=None, viewer=None, role='explorer'):
        self.net = net
        self.event_recorder = event_recorder
        self.viewer = viewer
        self.stop_requested = False
        self.recent_logs = deque(maxlen=40)
        if role not in ROLES:
            raise ValueError(f'unknown bot role: {role}')
        self.name = name
        self.role = role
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
        self.exploration_target = None
        self.missed_targets = {}
        self.current_goal = None
        self.goal_scores = {}
        self.packet_logs = []
        self.pending_attack = None
        self.combat_target_signature = None
        self.combat_target_position = None
        self.combat_target_anchor = None
        self.combat_target_token = 0
        self.combat_reposition_required = False
        self.roam_target = None
        self.failed_frontiers = {}
        self.last_move_direction = None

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
                if "role" in packet.get("me", {}):
                    server_role = packet["me"].get("role")
                    self.role = server_role if server_role in ROLES else "explorer"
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
                # A miss is a tactical failure, not a reason to forget the
                # enemy. Re-evaluate angle and position on the next decision.
                self.combat_reposition_required = True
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
        if not self.state or not self.welcome:
            return {}, {}
        view = self.state.get("view", {})
        x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
        walkable = {int(t["id"]): bool(t.get("walkable"))
                    for t in self.welcome.get("tiles", [])}
        cells = {}
        for row_index, row in enumerate(view.get("rows", [])):
            for col_index, char in enumerate(row):
                if char == " ":
                    continue
                tile_id = ord(char.lower()) - ord("a")
                if tile_id >= 0:
                    cells[(x0 + col_index, y0 + row_index)] = tile_id
        return cells, walkable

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
        """Learn from the authoritative state instead of assuming a command worked."""
        if action.get("t") != "move" or not before or not after:
            return
        old_me, new_me = before.get("me", {}), after.get("me", {})
        old_pos = (int(old_me.get("x", 0)), int(old_me.get("y", 0)))
        new_pos = (int(new_me.get("x", 0)), int(new_me.get("y", 0)))
        if new_pos != old_pos:
            self.stats["move_succeeded"] += 1
            self.position_visits[new_pos] += 1
            self.last_move_direction = (
                new_pos[0] - old_pos[0], new_pos[1] - old_pos[1]
            )
            self._debug("movement", f"moved {old_pos}->{new_pos}")
            self.failed_cells.pop(new_pos, None)
            return
        if after.get("dead") or int(new_me.get("hp", 0)) <= 0:
            return
        destination = (old_pos[0] + int(action.get("dx", 0)),
                       old_pos[1] + int(action.get("dy", 0)))
        reason = self._move_destination_kind(before, destination)
        self._debug("movement", f"blocked destination={destination} reason={reason}")
        self.failed_cells[destination] = time.monotonic() + 8.0
        self.navigator.invalidate_cell(destination)
        self.stats["move_blocked"] += 1
        self.stats[f"move_blocked_{reason}"] += 1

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

    def _target_step(self, target, goal_key=None, anchor=None):
        """Approach a stable target anchor; small target movements keep the route."""
        x, y = (
            (int(target["x"]), int(target["y"]))
            if anchor is None else (int(anchor[0]), int(anchor[1]))
        )
        goals = {(x + dx, y + dy) for dx, dy in DIRECTIONS}
        if goal_key is None:
            goal_key = ("combat", target.get("name"), x, y)
        return self._path_step(goals, goal_key=goal_key)

    def _combat_reposition_step(self, target, reach, ranged):
        """Path to a known cell from which the target can actually be hit."""
        me = self.state.get("me", {})
        start = (int(me.get("x", 0)), int(me.get("y", 0)))
        cells, walkable = self._known_map()
        blocked = self._blocked_cells()
        tx, ty = int(target["x"]), int(target["y"])
        firing_positions = set()

        for cell, tile in cells.items():
            if cell in blocked and cell != start:
                continue
            if not walkable.get(tile, False):
                continue
            if math.hypot(tx - cell[0], ty - cell[1]) > reach + 0.5:
                continue
            angle = best_attack_angle(
                cell, target, self.state.get("entities", []),
                cells, reach, ranged=ranged,
            )
            if angle is not None:
                firing_positions.add(cell)

        if start in firing_positions:
            return None
        if not firing_positions:
            return None

        return self._path_step(
            firing_positions,
            goal_key=("combat-position", self.combat_target_token, tx, ty),
        )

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
        """Track a visible hostile by its public signature while it moves."""
        px, py = int(me["x"]), int(me["y"])
        targets = [
            entity for entity in entities
            if entity.get("att") == "hostile"
            and int(entity.get("hp", 0)) > 0
            and entity.get("kind") not in ("chest", "livestock")
        ]

        def signature(entity):
            # The public protocol has no entity UUID. Signature plus previous
            # position is the strongest identity available without server access.
            return (entity.get("kind"), entity.get("ch"), entity.get("name"))

        if self.combat_target_signature is not None:
            matches = [
                entity for entity in targets
                if signature(entity) == self.combat_target_signature
            ]
            if matches:
                previous = self.combat_target_position
                tracked = min(
                    matches,
                    key=lambda entity: self._distance(
                        previous or (px, py),
                        (int(entity["x"]), int(entity["y"])),
                    ),
                )
                position = (int(tracked["x"]), int(tracked["y"]))
                movement = self._distance(previous or position, position)
                if movement <= 4:
                    anchor = self.combat_target_anchor or position
                    weapon = me.get("weapon") or "sword"
                    reach = RANGED_REACH.get(
                        weapon, MELEE_REACH.get(weapon, 1)
                    )
                    bot_near_anchor = self._distance((px, py), anchor) <= 1
                    target_out_of_reach = math.hypot(
                        position[0] - px, position[1] - py
                    ) > reach + 0.5
                    if (
                        movement >= 2
                        or (bot_near_anchor and target_out_of_reach)
                        or self.combat_reposition_required
                    ):
                        self.combat_target_anchor = position
                        self.navigator.forget_route(
                            ("combat", self.combat_target_token)
                        )
                    self.combat_target_position = position
                    self.combat_reposition_required = False
                    return tracked

        self.combat_target_signature = None
        self.combat_target_position = None
        self.combat_target_anchor = None
        self.combat_reposition_required = False
        selected = min(
            targets,
            key=lambda entity: self._distance(
                (px, py), (int(entity["x"]), int(entity["y"]))
            ),
            default=None,
        )
        if selected is not None:
            self.combat_target_token += 1
            self.combat_target_signature = signature(selected)
            self.combat_target_position = (
                int(selected["x"]), int(selected["y"])
            )
            self.combat_target_anchor = self.combat_target_position
        return selected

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
        frontiers = set()

        for (x, y), tile in cells.items():
            if not walkable.get(tile, False):
                continue
            if any(
                0 <= x + dx < width and 0 <= y + dy < height
                and (x + dx, y + dy) not in cells
                for dx, dy in CARDINAL_DIRECTIONS
            ):
                frontiers.add((x, y))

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

    def _choose_goal(self, candidates):
        """Select the highest-utility goal, with a small hysteresis margin."""
        if not candidates:
            self.current_goal = None
            self.goal_scores = {}
            return None
        self.goal_scores = {item["key"]: round(item["score"], 1)
                            for item in candidates}
        best = max(candidates, key=lambda item: item["score"])
        current = next((item for item in candidates
                        if item["key"] == self.current_goal), None)
        if current and current["score"] >= best["score"] - 9.0:
            chosen = current
        else:
            chosen = best
            if chosen["key"] != self.current_goal:
                self.stats["goal_switches"] += 1
        self.current_goal = chosen["key"]
        self.stats[f"goal_{chosen['name']}"] += 1
        self._debug(
            "goal",
            f"selected={chosen['key']} score={chosen['score']:.1f} "
            f"candidates={json.dumps(self.goal_scores, ensure_ascii=False)}",
        )
        if chosen["name"] == "survival":
            self._debug("survival", f"selected={chosen['key']} score={chosen['score']:.1f}")
        return chosen

    def decide(self):
        packet = self.state
        if not packet:
            return None
        me = packet.get("me", {})
        inventory = self._inventory(me)
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        if packet.get("dead") or int(me.get("hp", 0)) <= 0:
            self.current_goal = None
            self.stats["deaths"] += 1
            return {"t": "respawn"}

        hp = int(me.get("hp", 0))
        maxhp = max(1, int(me.get("maxhp", 1)))
        hp_ratio = max(0.0, min(1.0, hp / maxhp))
        best_weapon = self._best_weapon(inventory)
        entities = packet.get("entities", [])
        candidates = []

        # Leaving a house is a persistent behavior, not another exploration probe.
        escape_step = self._interior_escape_step()
        if self.behavior_state == "escape_interior":
            escape_action = (
                {"t": "move", "dx": escape_step[0], "dy": escape_step[1]}
                if escape_step else {"t": "wait"}
            )
            candidates.append({
                "key": "escape:interior", "name": "escape",
                "score": 76.0, "action": escape_action,
            })

        # Survival competes with combat instead of being a hard-coded threshold.
        heal_item = self._best_heal(inventory, hp, maxhp)
        if heal_item and hp_ratio < 0.82:
            heal_values = {
                "egg": 2, "milk": 4, "meat": 5, "bread": 8,
                "potion": 12, "vegetable_stew": 12,
            }
            heal_amount = heal_values[heal_item]
            heal_score = 43.0 + (1.0 - hp_ratio) * 68.0
            if heal_amount < maxhp - hp:
                heal_score -= 4.0
            candidates.append({
                "key": "survival", "name": "survival", "score": heal_score,
                "action": {"t": "use", "item": heal_item},
            })

        hostile = self._nearest_hostile(me, entities)
        if hostile:
            dx, dy = int(hostile["x"]) - px, int(hostile["y"]) - py
            weapon = me.get("weapon") or best_weapon or "sword"
            reach = RANGED_REACH.get(weapon, MELEE_REACH.get(weapon, 1))
            distance = math.hypot(dx, dy)
            cells, _ = self._known_map()

            if distance <= reach + 0.5:
                angle = best_attack_angle(
                    (px, py), hostile, entities, cells, reach,
                    ranged=weapon in RANGED_REACH,
                )
                if angle is not None:
                    combat_action = {"t": "attack", "angle": angle}
                    combat_score = 82.0
                else:
                    step = self._combat_reposition_step(
                        hostile, reach, weapon in RANGED_REACH
                    )
                    combat_action = (
                        {"t": "move", "dx": step[0], "dy": step[1]}
                        if step else {"t": "wait"}
                    )
                    combat_score = 70.0
                    self._debug(
                        "combat",
                        f"reposition target=({hostile['x']},{hostile['y']}) step={step}",
                    )
            else:
                step = self._target_step(
                    hostile,
                    goal_key=("combat", self.combat_target_token),
                    anchor=self.combat_target_anchor,
                )
                combat_action = (
                    {"t": "move", "dx": step[0], "dy": step[1]}
                    if step else None
                )
                combat_score = 66.0
            if combat_action:
                if best_weapon and me.get("weapon") != best_weapon:
                    combat_action = {"t": "equip", "item": best_weapon}
                combat_score -= max(0.0, 0.65 - hp_ratio) * 58.0
                target_key = (
                    hostile.get("name") or hostile.get("kind") or "hostile",
                    self.combat_target_token,
                )
                candidates.append({
                    "key": f"combat:{target_key}", "name": "combat",
                    "score": combat_score, "action": combat_action,
                })

        # Gatherers pursue their profession's resource when one is visible.
        # Exploration remains their fallback when no suitable resource is known.
        if self.role in ("lumberjack", "miner"):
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
                        "key": f"profession:{self.role}:{resource['x']}:{resource['y']}",
                        "name": self.role, "score": 58.0, "action": work_action,
                    })

        # Hunters pursue wild prey; ordinary hostile combat remains shared by
        # all professions and has higher priority.
        if self.role == "hunter":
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
                    cells, _ = self._known_map()
                    angle = best_attack_angle(
                        (px, py), target, entities, cells, reach,
                        ranged=weapon in RANGED_REACH,
                    )
                    if angle is not None:
                        hunt_action = {"t": "attack", "angle": angle}
                    else:
                        step = self._combat_reposition_step(
                            target, reach, weapon in RANGED_REACH
                        )
                        hunt_action = (
                            {"t": "move", "dx": step[0], "dy": step[1]}
                            if step else {"t": "wait"}
                        )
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
                        "name": "hunt", "score": 62.0, "action": hunt_action,
                    })

        frontier_step = self._frontier_step()
        if frontier_step:
            self._debug("exploration", f"frontier_step={frontier_step} from=({px},{py})")
        if frontier_step:
            candidates.append({
                "key": "explore:frontier", "name": "explore",
                "score": 31.0,
                "action": {"t": "move", "dx": frontier_step[0],
                           "dy": frontier_step[1]},
            })
        else:
            fallback_step = self._fallback_step()
            if fallback_step:
                candidates.append({
                    "key": "explore:roam", "name": "explore",
                    "score": 22.0,
                    "action": {"t": "move", "dx": fallback_step[0],
                               "dy": fallback_step[1]},
                })

        # Equipping a better weapon is a low-priority preparation task. It must
        # not interrupt healing or a more valuable immediate objective.
        if best_weapon and me.get("weapon") != best_weapon:
            candidates.append({
                "key": "prepare:weapon", "name": "prepare", "score": 40.0,
                "action": {"t": "equip", "item": best_weapon},
            })

        chosen = self._choose_goal(candidates)
        return chosen["action"] if chosen else {"t": "wait"}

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
        print(
            f"[bot] {elapsed:.1f}s actions={self.actions} "
            f"pos=({me.get('x', '?')},{me.get('y', '?')}) "
            f"hp={me.get('hp', '?')}/{me.get('maxhp', '?')} "
            f"level={me.get('level', '?')} kills={me.get('kills', '?')} "
            f"role={self.role} state={self.behavior_state} "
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
            f"[bot] connected as {self.name}; role={self.role}; "
            "autonomous mode started"
        )
        if self.event_recorder:
            self.event_recorder.record("run_start", name=self.name,
                                       role=self.role,
                                       protocol_version=self.welcome.get("version"))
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
