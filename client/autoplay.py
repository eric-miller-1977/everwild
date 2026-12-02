"""Autonomous black-box test player for the Everwild network protocol.

The agent deliberately uses only welcome/state packets and ordinary client
commands. It never imports server modules or reads server-side game state.
"""
from __future__ import annotations

import json
import math
import queue
import random
import time
from collections import Counter, deque


# Stable tile IDs from server/game/config.py and the v1 welcome tile table.
TREE_TILE = 1
ROCK_TILE = 2

WEAPON_PRIORITY = (
    "king_blade", "crossbow", "bow", "hammer", "axe",
    "spear", "sword", "stone_weapon",
)
MELEE_REACH = {
    "king_blade": 1, "hammer": 1, "axe": 1, "spear": 2,
    "sword": 1, "stone_weapon": 1,
}
RANGED_REACH = {"bow": 6, "crossbow": 8}
TOOLS_FOR_TILE = {TREE_TILE: "hatchet", ROCK_TILE: "pickaxe"}
DIRECTIONS = (
    (1, 0), (0, 1), (-1, 0), (0, -1),
    (1, 1), (-1, 1), (-1, -1), (1, -1),
)


class AutoPlayer:
    """Small reactive agent that plays through the public TCP client protocol."""

    def __init__(self, net, name, max_actions=0, report_interval=30.0,
                 action_delay=0.5):
        self.net = net
        self.name = name
        self.max_actions = max(0, int(max_actions))
        self.report_interval = max(1.0, float(report_interval))
        self.action_delay = max(0.0, float(action_delay))
        self.welcome = None
        self.state = None
        self.actions = 0
        self.started = time.monotonic()
        self.last_report = self.started
        self.stats = Counter()
        self.rng = random.Random()
        self.frontier_attempts = {}
        self.packet_logs = []
        self.pending_attack = None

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

    def _wait_for_state(self, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            packet = self._read_packet(min(0.5, deadline - time.monotonic()))
            if not packet:
                continue
            kind = packet.get("t")
            if kind == "welcome":
                self.welcome = packet
            elif kind == "log":
                self.packet_logs.extend(str(line) for line in packet.get("lines", []))
            elif kind == "state":
                self.state = packet
                self.stats["state_packets"] += 1
                self._finish_combat_journal(packet)
                return True
            elif kind == "_closed":
                self.stats["disconnects"] += 1
                return False
            elif kind == "error":
                self.stats["server_errors"] += 1
                print(f"[autoplay] server error: {packet.get('text', 'unknown')}",
                      flush=True)
        return self.state is not None

    def _finish_combat_journal(self, state):
        """Correlate the last attack with authoritative server logs/state."""
        logs, self.packet_logs = self.packet_logs, []
        pending, self.pending_attack = self.pending_attack, None

        if pending:
            hit_line = next((line for line in logs if line.startswith("Ты бьёшь:")), None)
            if hit_line:
                outcome = "hit"
            elif any("В той стороне никого" in line for line in logs):
                outcome = "miss"
            elif any("Нет боеприпасов" in line for line in logs):
                outcome = "no_ammo"
            else:
                outcome = "no_server_result"

            target = None
            if pending.get("target_name"):
                target = next((e for e in state.get("entities", [])
                               if e.get("name") == pending["target_name"]
                               and int(e.get("x", -999)) == pending["target_x"]
                               and int(e.get("y", -999)) == pending["target_y"]), None)
            target_hp = target.get("hp") if target else None
            if hit_line and target is None:
                outcome = "hit_or_kill_target_left_view"
            elif target and target_hp is not None and target_hp < pending["target_hp"]:
                outcome = "hit"
            elif hit_line and target_hp == pending["target_hp"]:
                outcome = "hit_log_state_unchanged"

            me = state.get("me", {})
            print(
                "[combat] attack "
                f"target={pending.get('target_name') or '?'} "
                f"kind={pending.get('target_kind') or '?'} "
                f"distance={pending.get('distance', '?')} "
                f"weapon={pending.get('weapon') or '?'} "
                f"angle={pending.get('angle', '?'):.1f} "
                f"player_hp={pending.get('player_hp', '?')}->{me.get('hp', '?')} "
                f"target_hp={pending.get('target_hp', '?')}->{target_hp if target_hp is not None else '?'} "
                f"result={outcome}"
                + (f" server_log={hit_line}" if hit_line else ""),
                flush=True,
            )

        for line in logs:
            if "тебя:" in line:
                self.stats["incoming_hits"] += 1
                print(f"[combat] incoming {line}", flush=True)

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

    def _path_step(self, goal_cells):
        """Return the first step of a shortest path to any goal cell."""
        me = self.state.get("me", {})
        start = (int(me.get("x", 0)), int(me.get("y", 0)))
        cells, walkable = self._known_map()
        if start in goal_cells:
            return None
        blocked = {(int(e.get('x', -999)), int(e.get('y', -999)))
                   for e in self.state.get('entities', [])}
        blocked.update((int(p.get('x', -999)), int(p.get('y', -999)))
                       for p in self.state.get('players', []))
        todo = deque([start])
        parent = {start: None}
        found = None
        while todo:
            current = todo.popleft()
            if current in goal_cells:
                found = current
                break
            for dx, dy in DIRECTIONS:
                nxt = (current[0] + dx, current[1] + dy)
                if nxt in parent or nxt not in cells or nxt in blocked:
                    continue
                if not walkable.get(cells[nxt], False):
                    continue
                parent[nxt] = current
                todo.append(nxt)
        if found is None:
            return None
        while parent[found] != start:
            found = parent[found]
            if found is None:
                return None
        return (found[0] - start[0], found[1] - start[1])

    def _target_step(self, target):
        x, y = int(target["x"]), int(target["y"])
        goals = {(x + dx, y + dy) for dx, dy in DIRECTIONS}
        return self._path_step(goals)

    def _best_weapon(self, inventory):
        for weapon in WEAPON_PRIORITY:
            if inventory.get(weapon, 0) <= 0:
                continue
            if weapon == "bow" and inventory.get("arrow", 0) <= 0:
                continue
            if weapon == "crossbow" and inventory.get("bolt", 0) <= 0:
                continue
            return weapon
        return "sword" if inventory.get("sword", 0) else None

    def _nearest_hostile(self, me, entities):
        px, py = int(me["x"]), int(me["y"])
        targets = [e for e in entities
                   if e.get("att") == "hostile" and int(e.get("hp", 0)) > 0
                   and e.get("kind") not in ("chest", "livestock")]
        return min(targets, key=lambda e: self._distance(
            (px, py), (int(e["x"]), int(e["y"]))), default=None)

    def _resource_target(self, me):
        cells, _ = self._known_map()
        px, py = int(me["x"]), int(me["y"])
        inventory = self._inventory(me)
        candidates = []
        occupied = {(int(e.get('x', -999)), int(e.get('y', -999)))
                    for e in self.state.get('entities', [])}
        for (x, y), tile in cells.items():
            tool = TOOLS_FOR_TILE.get(tile)
            if tool and inventory.get(tool, 0) > 0 and (x, y) not in occupied:
                candidates.append((self._distance((px, py), (x, y)), x, y, tile, tool))
        if not candidates:
            return None
        _, x, y, tile, tool = min(candidates)
        return {"x": x, "y": y, "tile": tile, "tool": tool}

    def _frontier_step(self):
        cells, walkable = self._known_map()
        frontiers = set()
        level = self.state.get('level', {})
        width, height = int(level.get('w', 0)), int(level.get('h', 0))
        for (x, y), tile in cells.items():
            if not walkable.get(tile, False):
                continue
            if any(0 <= x + dx < width and 0 <= y + dy < height
                   and (x + dx, y + dy) not in cells
                   for dx, dy in DIRECTIONS):
                frontiers.add((x, y))

        me = self.state.get("me", {})
        start = (int(me.get("x", 0)), int(me.get("y", 0)))
        if start in frontiers:
            attempts = self.frontier_attempts.setdefault(start, set())
            blocked = {(int(e.get("x", -999)), int(e.get("y", -999)))
                       for e in self.state.get("entities", [])}
            unknown = [
                (dx, dy) for dx, dy in DIRECTIONS
                if 0 <= start[0] + dx < width
                and 0 <= start[1] + dy < height
                and (start[0] + dx, start[1] + dy) not in cells
                and (start[0] + dx, start[1] + dy) not in blocked
                and (dx, dy) not in attempts
            ]
            if unknown:
                dx, dy = self.rng.choice(unknown)
                attempts.add((dx, dy))
                return dx, dy
            frontiers.discard(start)
        return self._path_step(frontiers)

    def decide(self):
        packet = self.state
        if not packet:
            return None
        me = packet.get("me", {})
        inventory = self._inventory(me)
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        if packet.get("dead") or int(me.get("hp", 0)) <= 0:
            self.stats["deaths"] += 1
            return {"t": "respawn"}

        hp, maxhp = int(me.get("hp", 0)), max(1, int(me.get("maxhp", 1)))
        if hp <= max(5, int(maxhp * 0.45)):
            for item in ("vegetable_stew", "bread", "potion", "meat"):
                if inventory.get(item, 0) > 0:
                    return {"t": "use", "item": item}

        best_weapon = self._best_weapon(inventory)
        if best_weapon and me.get("weapon") != best_weapon:
            return {"t": "equip", "item": best_weapon}

        entities = packet.get("entities", [])
        hostile = self._nearest_hostile(me, entities)
        if hostile:
            dx, dy = int(hostile["x"]) - px, int(hostile["y"]) - py
            weapon = me.get("weapon") or "sword"
            reach = RANGED_REACH.get(weapon, MELEE_REACH.get(weapon, 1))
            distance = math.hypot(dx, dy)
            if distance <= reach + 0.5:
                return {"t": "attack", "angle": self._angle(dx, dy)}
            step = self._target_step(hostile)
            if step:
                return {"t": "move", "dx": step[0], "dy": step[1]}

        resource = self._resource_target(me)
        if resource:
            if me.get("tool") != resource["tool"]:
                return {"t": "equip", "item": resource["tool"]}
            dx, dy = resource["x"] - px, resource["y"] - py
            if max(abs(dx), abs(dy)) == 1:
                return {"t": "tool", "dx": dx, "dy": dy}
            step = self._target_step(resource)
            if step:
                return {"t": "move", "dx": step[0], "dy": step[1]}

        step = self._frontier_step()
        if step:
            return {"t": "move", "dx": step[0], "dy": step[1]}

        # The visible area may be exhausted or disconnected. Try a random
        # legal neighboring tile; server validation remains authoritative.
        cells, walkable = self._known_map()
        options = [(dx, dy) for dx, dy in DIRECTIONS
                   if walkable.get(cells.get((px + dx, py + dy), -1), False)]
        if options:
            dx, dy = self.rng.choice(options)
            return {"t": "move", "dx": dx, "dy": dy}
        return {"t": "wait"}

    def _report(self, force=False):
        now = time.monotonic()
        if not force and now - self.last_report < self.report_interval:
            return
        elapsed = max(0.001, now - self.started)
        fields = " ".join(f"{k}={v}" for k, v in sorted(self.stats.items()))
        me = (self.state or {}).get("me", {})
        print(
            f"[autoplay] {elapsed:.1f}s actions={self.actions} "
            f"pos=({me.get('x', '?')},{me.get('y', '?')}) "
            f"hp={me.get('hp', '?')}/{me.get('maxhp', '?')} "
            f"level={me.get('level', '?')} kills={me.get('kills', '?')} "
            f"inventory={json.dumps(self._inventory(me), ensure_ascii=False)} "
            f"{fields}",
            flush=True,
        )
        self.stats.clear()
        self.last_report = now

    def run(self):
        print(f"[autoplay] connected as {self.name}; autonomous mode started",
              flush=True)
        if not self._wait_for_state():
            print("[autoplay] did not receive initial state", flush=True)
            return 1
        try:
            while self.max_actions <= 0 or self.actions < self.max_actions:
                action = self.decide()
                if action is None:
                    if not self._wait_for_state():
                        break
                    continue
                if action.get("t") == "attack":
                    me = self.state.get("me", {})
                    target = self._nearest_hostile(me, self.state.get("entities", []))
                    px, py = int(me.get("x", 0)), int(me.get("y", 0))
                    if target:
                        dx = int(target["x"]) - px
                        dy = int(target["y"]) - py
                        target_name = target.get("name")
                        target_kind = target.get("kind")
                        target_x, target_y = int(target["x"]), int(target["y"])
                        target_hp = int(target.get("hp", 0))
                        distance = round(math.hypot(dx, dy), 2)
                    else:
                        target_name = target_kind = None
                        target_x = target_y = target_hp = 0
                        distance = None
                    self.pending_attack = {
                        "target_name": target_name, "target_kind": target_kind,
                        "target_x": target_x, "target_y": target_y,
                        "target_hp": target_hp, "distance": distance,
                        "weapon": me.get("weapon"), "angle": float(action.get("angle", 0)),
                        "player_hp": me.get("hp"),
                    }
                self.net.send(**action)
                self.actions += 1
                self.stats[action["t"]] += 1
                if self.action_delay:
                    time.sleep(self.action_delay)
                if not self._wait_for_state():
                    break
                self._report()
        except KeyboardInterrupt:
            print("\n[autoplay] stopped by user", flush=True)
        finally:
            self._report(force=True)
            try:
                self.net.sock.close()
            except OSError:
                pass
        return 0
