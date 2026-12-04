"""Deliberately simple, seeded action selection for black-box testing."""
from __future__ import annotations

import math
import random
from typing import Any


_DIRECTIONS = (
    (-1, -1), (0, -1), (1, -1),
    (-1, 0),           (1, 0),
    (-1, 1),  (0, 1),  (1, 1),
)


def _integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class RandomAgent:
    """A constrained random walker; this is a test driver, not a gameplay AI."""

    def __init__(self, seed: int) -> None:
        self.random = random.Random(seed)
        self.dialogue: dict[str, Any] | None = None

    def choose_action(
        self,
        state: dict[str, Any],
        welcome: dict[str, Any],
    ) -> dict[str, Any]:
        me = state.get("me") or {}
        hp = me.get("hp", 0)
        maxhp = me.get("maxhp", 1)

        if state.get("dead") or (_integer(hp) and hp <= 0):
            return {"t": "respawn"}

        if self.dialogue is not None:
            choices = [
                choice.get("id")
                for choice in self.dialogue.get("choices", [])
                if isinstance(choice, dict) and isinstance(choice.get("id"), str)
            ]
            if choices:
                return {"t": "dialogue", "choice": self.random.choice(choices)}
            return {"t": "dialogue", "choice": "__close__"}

        inventory = me.get("inventory", [])
        items = {
            row[0]: row[1]
            for row in inventory
            if isinstance(row, (tuple, list))
            and len(row) == 2
            and isinstance(row[0], str)
            and _integer(row[1])
        }
        if (
            _integer(hp)
            and _integer(maxhp)
            and maxhp > 0
            and hp * 2 <= maxhp
            and items.get("potion", 0) > 0
        ):
            return {"t": "use", "item": "potion"}

        move_options = self._move_options(state, welcome)
        near = self._adjacent_entities(state)
        attack_options = [
            {"t": "attack", "dx": entity["x"] - me["x"], "dy": entity["y"] - me["y"]}
            for entity in near
            if entity.get("kind") == "enemy"
            or entity.get("att") == "hostile"
            or entity.get("angry") is True
        ]
        interact_options = [
            {"t": "interact", "index": index}
            for index, _entity in enumerate(near)
        ]

        stair_action = self._stair_action(state, welcome)
        if stair_action is not None:
            interact_options.append(stair_action)

        pool: list[tuple[dict[str, Any], int]] = []
        if move_options:
            pool.append((self.random.choice(move_options), 6))
        if attack_options:
            pool.append((self.random.choice(attack_options), 4))
        if interact_options:
            pool.append((self.random.choice(interact_options), 2))
        pool.append(({"t": "wait"}, 1))

        actions, weights = zip(*pool)
        return self.random.choices(actions, weights=weights, k=1)[0]

    def _move_options(
        self,
        state: dict[str, Any],
        welcome: dict[str, Any],
    ) -> list[dict[str, int | str]]:
        me = state.get("me") or {}
        level = state.get("level") or {}
        view = state.get("view") or {}
        x, y = me.get("x"), me.get("y")
        width, height = level.get("w"), level.get("h")
        x0, y0 = view.get("x0"), view.get("y0")
        rows = view.get("rows")
        if not all(_integer(v) for v in (x, y, width, height, x0, y0)):
            return []
        if not isinstance(rows, list):
            return []

        walkable = {
            tile.get("id")
            for tile in welcome.get("tiles", [])
            if isinstance(tile, dict) and tile.get("walkable") is True
        }
        occupied = {
            (entity.get("x"), entity.get("y"))
            for entity in state.get("entities", [])
            if isinstance(entity, dict)
        }
        occupied.update({
            (player.get("x"), player.get("y"))
            for player in state.get("players", [])
            if isinstance(player, dict)
        })

        options: list[dict[str, int | str]] = []
        for dx, dy in _DIRECTIONS:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            if (nx, ny) in occupied:
                continue

            row_index = ny - y0
            column_index = nx - x0
            if not (0 <= row_index < len(rows)):
                continue
            row = rows[row_index]
            if not isinstance(row, str) or not (0 <= column_index < len(row)):
                continue

            char = row[column_index]
            # Uppercase tiles are remembered, not currently visible. Avoid stale terrain.
            if not ("a" <= char <= "z"):
                continue
            tile_id = ord(char) - ord("a")
            if tile_id in walkable:
                options.append({"t": "move", "dx": dx, "dy": dy})
        return options

    @staticmethod
    def _adjacent_entities(state: dict[str, Any]) -> list[dict[str, Any]]:
        me = state.get("me") or {}
        x, y = me.get("x"), me.get("y")
        if not (_integer(x) and _integer(y)):
            return []
        nearby = [
            entity
            for entity in state.get("entities", [])
            if isinstance(entity, dict)
            and _integer(entity.get("x"))
            and _integer(entity.get("y"))
            and max(abs(entity["x"] - x), abs(entity["y"] - y)) <= 1
        ]
        nearby.sort(key=lambda entity: (
            max(abs(entity["x"] - x), abs(entity["y"] - y)),
            entity["y"],
            entity["x"],
            str(entity.get("name", "")),
        ))
        return nearby

    @staticmethod
    def _stair_action(
        state: dict[str, Any],
        welcome: dict[str, Any],
    ) -> dict[str, str] | None:
        me = state.get("me") or {}
        view = state.get("view") or {}
        x, y = me.get("x"), me.get("y")
        x0, y0 = view.get("x0"), view.get("y0")
        rows = view.get("rows")
        if not all(_integer(v) for v in (x, y, x0, y0)) or not isinstance(rows, list):
            return None
        row_index, column_index = y - y0, x - x0
        if not (0 <= row_index < len(rows)):
            return None
        row = rows[row_index]
        if not isinstance(row, str) or not (0 <= column_index < len(row)):
            return None
        char = row[column_index]
        if not ("a" <= char <= "z"):
            return None
        tile_id = ord(char) - ord("a")
        glyphs = {
            tile.get("id"): tile.get("glyph")
            for tile in welcome.get("tiles", [])
            if isinstance(tile, dict)
        }
        if glyphs.get(tile_id) in ("<", ">"):
            return {"t": "interact"}
        return None



class CombatAgent(RandomAgent):
    """Target-driven combat tester using only the normal client-visible state."""

    _WEAPON_REACH = {
        "sword": 1,
        "spear": 2,
        "axe": 1,
        "hammer": 1,
        "bow": 5,
        "crossbow": 6,
        "stone_weapon": 4,
        "king_blade": 1,
    }

    def choose_action(
        self,
        state: dict[str, Any],
        welcome: dict[str, Any],
    ) -> dict[str, Any]:
        me = state.get("me") or {}
        hp = me.get("hp", 0)
        maxhp = me.get("maxhp", 1)

        if state.get("dead") or (_integer(hp) and hp <= 0):
            return {"t": "respawn"}

        if self.dialogue is not None:
            return {"t": "dialogue", "choice": "__close__"}

        inventory = me.get("inventory", [])
        items = {
            row[0]: row[1]
            for row in inventory
            if isinstance(row, (tuple, list))
            and len(row) == 2
            and isinstance(row[0], str)
            and _integer(row[1])
        }
        if (
            _integer(hp)
            and _integer(maxhp)
            and maxhp > 0
            and hp * 2 <= maxhp
            and items.get("potion", 0) > 0
        ):
            return {"t": "use", "item": "potion"}

        x, y = me.get("x"), me.get("y")
        if not (_integer(x) and _integer(y)):
            return {"t": "wait"}

        reach = self._WEAPON_REACH.get(me.get("weapon"), 1)
        hostiles = [
            entity
            for entity in state.get("entities", [])
            if isinstance(entity, dict)
            and self._is_hostile(entity)
            and _integer(entity.get("x"))
            and _integer(entity.get("y"))
            and entity.get("hp", 0) > 0
        ]
        hostiles.sort(key=lambda entity: (
            max(abs(entity["x"] - x), abs(entity["y"] - y)),
            abs(entity["x"] - x) + abs(entity["y"] - y),
            entity["y"],
            entity["x"],
            str(entity.get("name", "")),
        ))

        for target in hostiles:
            dx, dy = target["x"] - x, target["y"] - y
            distance = math.hypot(dx, dy)
            angle = math.degrees(math.atan2(dy, dx)) % 360
            if (
                distance <= reach + 0.5
                and self._line_of_sight(state, welcome, x, y, target["x"], target["y"])
                and self._is_first_target_in_lane(
                    state, target, x, y, angle, reach
                )
            ):
                return {"t": "attack", "angle": round(angle, 3)}

            step = self._path_step(state, welcome, target, reach)
            if step is not None:
                return {"t": "move", "dx": step[0], "dy": step[1]}

        options = self._move_options(state, welcome)
        if hostiles and options:
            target = hostiles[0]
            current_distance = max(
                abs(target["x"] - x),
                abs(target["y"] - y),
            )
            ranked = [
                (
                    max(
                        abs(target["x"] - (x + action["dx"])),
                        abs(target["y"] - (y + action["dy"])),
                    ),
                    action,
                )
                for action in options
            ]
            best_distance = min(distance for distance, _action in ranked)
            if best_distance < current_distance:
                best = [action for distance, action in ranked if distance == best_distance]
                return self.random.choice(best)

        if options:
            return self._frontier_move(state, options)
        return {"t": "wait"}

    @staticmethod
    def _is_hostile(entity: dict[str, Any]) -> bool:
        return (
            entity.get("kind") == "enemy"
            or entity.get("att") == "hostile"
            or entity.get("angry") is True
        )

    @staticmethod
    def _tile_id_at(
        state: dict[str, Any],
        x: int,
        y: int,
    ) -> int | None:
        view = state.get("view") or {}
        x0, y0 = view.get("x0"), view.get("y0")
        rows = view.get("rows")
        if not (_integer(x0) and _integer(y0) and isinstance(rows, list)):
            return None
        row_index, column_index = y - y0, x - x0
        if not (0 <= row_index < len(rows)):
            return None
        row = rows[row_index]
        if not isinstance(row, str) or not (0 <= column_index < len(row)):
            return None
        char = row[column_index]
        if not isinstance(char, str) or len(char) != 1 or not char.isalpha():
            return None
        lowered = char.lower()
        if not ("a" <= lowered <= "z"):
            return None
        return ord(lowered) - ord("a")

    @classmethod
    def _line_of_sight(
        cls,
        state: dict[str, Any],
        welcome: dict[str, Any],
        x0: int,
        y0: int,
        x1: int,
        y1: int,
    ) -> bool:
        opaque = {
            tile.get("id")
            for tile in welcome.get("tiles", [])
            if isinstance(tile, dict) and tile.get("opaque") is True
        }
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        error = dx - dy
        x, y = x0, y0
        while True:
            if (x, y) == (x1, y1):
                return True
            if (x, y) != (x0, y0):
                tile_id = cls._tile_id_at(state, x, y)
                # A visible entity normally implies clear sight. If an old or
                # partial snapshot lacks an intermediate tile, do not invent a wall.
                if tile_id is not None and tile_id in opaque:
                    return False
            twice = 2 * error
            if twice > -dy:
                error -= dy
                x += sx
            if twice < dx:
                error += dx
                y += sy

    @classmethod
    def _is_first_target_in_lane(
        cls,
        state: dict[str, Any],
        target: dict[str, Any],
        x: int,
        y: int,
        angle: float,
        reach: int,
    ) -> bool:
        """Avoid swinging through a closer visible entity in the same melee arc."""
        target_distance = max(abs(target["x"] - x), abs(target["y"] - y))
        for entity in state.get("entities", []):
            if not isinstance(entity, dict) or entity is target:
                continue
            ex, ey = entity.get("x"), entity.get("y")
            if not (_integer(ex) and _integer(ey)):
                continue
            if entity.get("kind") == "chest":
                continue
            if entity.get("kind") == "livestock" or entity.get("owner") == "player":
                continue
            dx, dy = ex - x, ey - y
            if math.hypot(dx, dy) > reach + 0.5:
                continue
            other_angle = math.degrees(math.atan2(dy, dx)) % 360
            delta = abs((other_angle - angle + 180) % 360 - 180)
            other_distance = max(abs(dx), abs(dy))
            if delta <= 45 and other_distance < target_distance:
                return False
        return True

    @classmethod
    def _path_step(
        cls,
        state: dict[str, Any],
        welcome: dict[str, Any],
        target: dict[str, Any],
        reach: int,
    ) -> tuple[int, int] | None:
        me = state.get("me") or {}
        start = (me.get("x"), me.get("y"))
        if not all(_integer(value) for value in start):
            return None

        view = state.get("view") or {}
        x0, y0 = view.get("x0"), view.get("y0")
        rows = view.get("rows")
        if not (_integer(x0) and _integer(y0) and isinstance(rows, list)):
            return None

        walkable = {
            tile.get("id")
            for tile in welcome.get("tiles", [])
            if isinstance(tile, dict) and tile.get("walkable") is True
        }
        occupied = {
            (entity.get("x"), entity.get("y"))
            for entity in state.get("entities", [])
            if isinstance(entity, dict)
            and _integer(entity.get("x"))
            and _integer(entity.get("y"))
        }
        occupied.update({
            (player.get("x"), player.get("y"))
            for player in state.get("players", [])
            if isinstance(player, dict)
            and _integer(player.get("x"))
            and _integer(player.get("y"))
        })

        goals: set[tuple[int, int]] = set()
        target_x, target_y = target["x"], target["y"]
        for row_index, row in enumerate(rows):
            if not isinstance(row, str):
                continue
            for column_index, char in enumerate(row):
                if not isinstance(char, str) or len(char) != 1 or not char.isalpha():
                    continue
                lowered = char.lower()
                if not ("a" <= lowered <= "z"):
                    continue
                tile_id = ord(lowered) - ord("a")
                if tile_id not in walkable:
                    continue
                gx, gy = x0 + column_index, y0 + row_index
                if (gx, gy) in occupied:
                    continue
                if math.hypot(target_x - gx, target_y - gy) > reach + 0.5:
                    continue
                if cls._line_of_sight(state, welcome, gx, gy, target_x, target_y):
                    goals.add((gx, gy))

        if not goals or start not in goals and start in occupied:
            return None
        if start in goals:
            return None

        directions = (
            (-1, -1), (0, -1), (1, -1),
            (-1, 0),           (1, 0),
            (-1, 1),  (0, 1),  (1, 1),
        )
        parents: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        queue = [start]
        found: tuple[int, int] | None = None
        for current in queue:
            for dx, dy in directions:
                nxt = (current[0] + dx, current[1] + dy)
                if nxt in parents or nxt in occupied:
                    continue
                tile_id = cls._tile_id_at(state, *nxt)
                if tile_id not in walkable:
                    continue
                parents[nxt] = current
                if nxt in goals:
                    found = nxt
                    break
                queue.append(nxt)
            if found is not None:
                break

        if found is None:
            return None
        cursor = found
        while parents[cursor] != start:
            parent = parents[cursor]
            if parent is None:
                return None
            cursor = parent
        return cursor[0] - start[0], cursor[1] - start[1]

    def _frontier_move(
        self,
        state: dict[str, Any],
        options: list[dict[str, Any]],
    ) -> dict[str, Any]:
        view = state.get("view") or {}
        x0, y0 = view.get("x0"), view.get("y0")
        rows = view.get("rows")
        me = state.get("me") or {}
        if not (
            _integer(x0)
            and _integer(y0)
            and isinstance(rows, list)
            and _integer(me.get("x"))
            and _integer(me.get("y"))
        ):
            return self.random.choice(options)

        scores: list[tuple[int, dict[str, Any]]] = []
        for action in options:
            nx = me["x"] + action["dx"]
            ny = me["y"] + action["dy"]
            unknown = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    row_index = ny + dy - y0
                    column_index = nx + dx - x0
                    if not (0 <= row_index < len(rows)):
                        continue
                    row = rows[row_index]
                    if isinstance(row, str) and 0 <= column_index < len(row):
                        unknown += row[column_index] == " "
            scores.append((unknown, action))

        best_score = max(score for score, _action in scores)
        best = [action for score, action in scores if score == best_score]
        return self.random.choice(best)
