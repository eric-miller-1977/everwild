"""Pure coordinate helpers for the optional isometric client renderer."""
from __future__ import annotations

import math


ISO_TILE_WIDTH = 40
ISO_TILE_HEIGHT = 20
ISO_HALF_WIDTH = ISO_TILE_WIDTH // 2
ISO_HALF_HEIGHT = ISO_TILE_HEIGHT // 2


def grid_to_screen(x: float, y: float) -> tuple[float, float]:
    """Project grid coordinates onto a 2:1 isometric diamond grid."""
    return (
        (float(x) - float(y)) * ISO_HALF_WIDTH,
        (float(x) + float(y)) * ISO_HALF_HEIGHT,
    )


def screen_to_grid(screen_x: float, screen_y: float) -> tuple[float, float]:
    """Invert the isometric projection for screen-space deltas."""
    horizontal = float(screen_x) / ISO_HALF_WIDTH
    vertical = float(screen_y) / ISO_HALF_HEIGHT
    return (
        (horizontal + vertical) / 2.0,
        (vertical - horizontal) / 2.0,
    )


def screen_angle_from_grid(angle_degrees: float) -> float:
    """Convert a grid-space facing angle into its displayed screen angle."""
    angle = math.radians(float(angle_degrees))
    grid_x, grid_y = math.cos(angle), math.sin(angle)
    screen_x = ISO_HALF_WIDTH * (grid_x - grid_y)
    screen_y = ISO_HALF_HEIGHT * (grid_x + grid_y)
    return math.degrees(math.atan2(screen_y, screen_x)) % 360.0


def visible_grid_bounds(
    center_x: float,
    center_y: float,
    screen_width: int,
    screen_height: int,
    *,
    padding: int = 2,
) -> tuple[int, int, int, int]:
    """Return an exclusive grid-space bounding box for a screen rectangle."""
    corners = (
        (-screen_width / 2, -screen_height / 2),
        (screen_width / 2, -screen_height / 2),
        (-screen_width / 2, screen_height / 2),
        (screen_width / 2, screen_height / 2),
    )
    points = [
        (
            float(center_x) + screen_to_grid(sx, sy)[0],
            float(center_y) + screen_to_grid(sx, sy)[1],
        )
        for sx, sy in corners
    ]
    min_x = math.floor(min(point[0] for point in points)) - padding
    max_x = math.ceil(max(point[0] for point in points)) + padding + 1
    min_y = math.floor(min(point[1] for point in points)) - padding
    max_y = math.ceil(max(point[1] for point in points)) + padding + 1
    return min_x, max_x, min_y, max_y


def diamond_points(left: int, top: int) -> tuple[tuple[int, int], ...]:
    """Return the four screen-space corners of a diamond tile."""
    return (
        (left + ISO_HALF_WIDTH, top),
        (left + ISO_TILE_WIDTH, top + ISO_HALF_HEIGHT),
        (left + ISO_HALF_WIDTH, top + ISO_TILE_HEIGHT),
        (left, top + ISO_HALF_HEIGHT),
    )
