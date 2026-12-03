"""Deliberately simple, seeded action selection for black-box testing."""
from __future__ import annotations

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
