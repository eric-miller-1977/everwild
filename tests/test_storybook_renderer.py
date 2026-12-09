"""Tests for Everwild's experimental illustrated world renderer."""
from __future__ import annotations

import pygame

from pixel_client import PixelGame
from storybook import _house_components, make_sprite


def test_illustrated_sprite_cache_returns_rgba_surfaces():
    for kind in ("tree", "cottage", "rock", "actor", "animal", "campfire"):
        first = make_sprite(kind, 1, 0)
        second = make_sprite(kind, 1, 0)

        assert first is second
        assert isinstance(first, pygame.Surface)
        assert first.get_width() > 0
        assert first.get_height() > 0
        assert first.get_flags() & pygame.SRCALPHA


def test_house_perimeters_collapse_into_individual_buildings():
    tiles = {}
    for origin_x in (2, 9):
        for y in range(3, 6):
            for x in range(origin_x, origin_x + 5):
                if x in (origin_x, origin_x + 4) or y in (3, 5):
                    tiles[(x, y)] = 5
        tiles[(origin_x + 2, 5)] = 6

    components = _house_components(tiles)

    assert len(components) == 2
    assert sorted(len(component) for component in components) == [12, 12]


def test_storybook_renderer_draws_ground_house_props_and_actors():
    game = object.__new__(PixelGame)
    game.storybook = True
    game.seen = set()
    game._seen_tiles = {}
    game._seen_level_key = None
    game.viewport_tiles_w = 8
    game.viewport_tiles_h = 8
    game._camera_position = lambda *_args, **_kwargs: (0.0, 0.0)
    game._movement_frame = lambda *_args: 0
    game._entity_animation_key = lambda _entity, group, index: (group, index)
    game._draw_chatter_bubbles = lambda *_args: None
    game._draw_entity_health_bars = lambda *_args: None
    game._draw_world_overlays = lambda *_args: None
    game._draw_player_health_bar = lambda *_args: None
    game._draw_player_feedback = lambda *_args: None

    grid = [[0 for _ in range(8)] for _ in range(8)]
    for y in range(2, 5):
        for x in range(2, 7):
            if x in (2, 6) or y in (2, 4):
                grid[y][x] = 5
            else:
                grid[y][x] = 8
    grid[4][4] = 6
    grid[5][4] = 7
    grid[5][5] = 1
    grid[6][5] = 13
    rows = ["".join(chr(ord("a") + tile) for tile in row) for row in grid]

    state = {
        "level": {
            "name": "Тестовая поляна",
            "region_id": "heartlands",
            "w": 8,
            "h": 8,
            "structures": [{"x": 3, "y": 6, "type": "campfire"}],
            "furniture": [],
        },
        "view": {"x0": 0, "y0": 0, "rows": rows},
        "me": {"x": 4, "y": 6, "hp": 20, "max_hp": 20},
        "entities": [{"x": 6, "y": 6, "ch": "w", "hp": 4, "max_hp": 4}],
        "players": [],
        "crops": [{"x": 5, "y": 5, "growth": 2, "ready": True}],
        "day": {"phase": "day"},
    }
    surface = pygame.Surface((280, 280))

    bottom = game.draw_map(surface, state)

    assert bottom == 252
    assert surface.get_at((140, 140)).a == 255
    assert len(game._seen_tiles) == 64
