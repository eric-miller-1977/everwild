"""Responsive tests for the split top/bottom HUD and compact event feed."""

import os
import sys
from pathlib import Path

import pytest

CLIENT_DIR = Path(__file__).resolve().parents[1] / "client"
sys.path.insert(0, str(CLIENT_DIR))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

pygame = pytest.importorskip("pygame")

from pixel_client import (  # noqa: E402
    HUD_BOTTOM_COMPACT_HEIGHT, HUD_BOTTOM_HEIGHT, HUD_BOTTOM_MARGIN,
    HUD_LOG_GAP, HUD_LOG_LINES, HUD_LOG_MAX_WIDTH, HUD_LOG_MIN_WIDTH,
    HUD_LOG_OUTER_MARGIN, HUD_LOG_PAD, HUD_MAP_GAP, HUD_MAP_TOP,
    HUD_TOP_MARGIN, TILE_SIZE, PixelGame, hud_log_panel_width,
    hud_stack_layout, hud_vertical_metrics,
)

METRICS = (28, 21, 17)


@pytest.mark.parametrize("width,height", [
    (1280, 820), (1280, 430), (760, 720), (480, 320),
    (320, 240), (320, 140),
])
def test_stack_respects_map_and_bottom_panel_budget(width, height):
    map_top, map_gap, bottom_margin, compact_vertical = hud_vertical_metrics(height)
    budget = height - map_top - map_gap - TILE_SIZE - bottom_margin
    _bands, bottom_h, geo = hud_stack_layout(
        *METRICS, width, max_height=budget,
        compact_vertical=compact_vertical,
    )
    assert bottom_h == geo["bottom_h"]
    assert geo["total_h"] == bottom_h + geo["log_stack_h"]
    if not geo["over_budget"]:
        assert geo["total_h"] <= budget
        assert geo["log_lines"] <= HUD_LOG_LINES
    assert 0 < geo["bottom_w"] <= width


def test_bottom_panel_switches_to_compact_layout_on_narrow_windows():
    _bands, _height, wide = hud_stack_layout(*METRICS, 1280)
    _bands, _height, compact = hud_stack_layout(*METRICS, 480)
    assert wide["mode"] == "wide"
    assert wide["bottom_h"] == HUD_BOTTOM_HEIGHT
    assert compact["mode"] == "compact"
    assert compact["bottom_h"] == HUD_BOTTOM_COMPACT_HEIGHT


def test_event_feed_width_is_content_aware_and_never_full_screen():
    pygame.font.init()
    font = pygame.font.Font(None, 17)
    short_width = hud_log_panel_width(
        1920, ["Игрок вошёл.", "Собран урожай."], font,
    )
    long_width = hud_log_panel_width(
        1920, ["Очень длинное уведомление " * 30], font,
    )
    narrow_width = hud_log_panel_width(
        320, ["Очень длинное уведомление " * 30], font,
    )
    assert HUD_LOG_MIN_WIDTH <= short_width <= HUD_LOG_MAX_WIDTH
    assert HUD_LOG_MIN_WIDTH <= long_width <= HUD_LOG_MAX_WIDTH
    assert narrow_width == 320 - 2 * HUD_LOG_OUTER_MARGIN
    assert long_width < 1920 // 2


def test_event_feed_degradation_is_monotonic():
    previous = None
    for budget in range(0, 240):
        _bands, bottom_h, geo = hud_stack_layout(
            *METRICS, 1280, max_height=budget,
        )
        current = geo["log_lines"]
        assert bottom_h == HUD_BOTTOM_HEIGHT
        if previous is not None:
            assert previous <= current
        previous = current


class RecordingSurface(pygame.Surface):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.blits = []

    def blit(self, source, dest, *args, **kwargs):
        rect = source.get_rect()
        if isinstance(dest, tuple):
            rect.topleft = dest
        else:
            rect = dest
        self.blits.append(rect.copy())
        return super().blit(source, dest, *args, **kwargs)


def make_game():
    pygame.font.init()
    game = object.__new__(PixelGame)
    game.name = "Александр-Длинноименный"
    game.logs = [
        "Добро пожаловать в Everwild!",
        "qwe вошёл в игру.",
        "Наступил день. Деревни работают и торгуют, " * 6,
    ]
    game.ping_ms = 16
    game.font = pygame.font.Font(None, 28)
    game.small_font = pygame.font.Font(None, 21)
    game.tiny_font = pygame.font.Font(None, 17)
    game.bold_tiny_font = pygame.font.Font(None, 17)
    return game


def test_draw_splits_character_world_and_bottom_panels():
    width, height = 1280, 820
    game = make_game()
    surface = RecordingSurface((width, height))
    state = {
        "me": {
            "name": game.name, "hp": 72, "maxhp": 100,
            "level": 8, "xp": 17, "xp_next": 40, "gold": 125,
            "quest": {
                "text": "Проложить торговый путь к северу",
                "progress": 2, "target": 5,
            },
        },
        "day": {"number": 12, "phase": "dusk"},
    }
    game.draw_hud(surface, HUD_MAP_TOP + 15 * TILE_SIZE, state)

    _bands, bottom_h, geo = game._hud_stack_layout(
        width,
        max_height=height - HUD_MAP_TOP - HUD_MAP_GAP
        - TILE_SIZE - HUD_BOTTOM_MARGIN,
    )
    bottom_y = height - HUD_BOTTOM_MARGIN - bottom_h
    log_y = bottom_y - HUD_LOG_GAP - geo["log_panel_h"]
    top_blits = [rect for rect in surface.blits if rect.bottom <= HUD_MAP_TOP]
    log_blits = [
        rect for rect in surface.blits
        if geo["log_lines"] and log_y <= rect.top < bottom_y
    ]
    bottom_blits = [rect for rect in surface.blits if rect.top >= bottom_y]

    assert top_blits
    assert log_blits
    assert bottom_blits
    assert max(rect.right for rect in log_blits) - min(
        rect.left for rect in log_blits
    ) <= HUD_LOG_MAX_WIDTH
    assert all(rect.top >= HUD_TOP_MARGIN for rect in top_blits)
    assert all(rect.bottom <= height for rect in bottom_blits)


@pytest.mark.parametrize("width", [320, 480, 760, 1280, 1920])
def test_log_text_stays_inside_the_centered_compact_column(width):
    height = 820
    game = make_game()
    surface = RecordingSurface((width, height))
    state = {
        "me": {"name": game.name, "hp": 20, "maxhp": 20},
        "day": {"number": 1, "phase": "day"},
    }
    game.draw_hud(surface, HUD_MAP_TOP + 10 * TILE_SIZE, state)
    _bands, bottom_h, geo = game._hud_stack_layout(width)
    bottom_y = height - HUD_BOTTOM_MARGIN - bottom_h
    log_y = bottom_y - HUD_LOG_GAP - geo["log_panel_h"]
    log_blits = [
        rect for rect in surface.blits
        if log_y <= rect.top < bottom_y
    ]
    if geo["log_lines"]:
        panel_w = hud_log_panel_width(
            width, game.logs[-geo["log_lines"]:], game.tiny_font,
        )
        left = (width - panel_w) // 2 + HUD_LOG_PAD
        right = (width + panel_w) // 2 - HUD_LOG_PAD
        assert log_blits
        assert min(rect.left for rect in log_blits) >= left
        assert max(rect.right for rect in log_blits) <= right
        assert panel_w <= HUD_LOG_MAX_WIDTH or width < HUD_LOG_MIN_WIDTH + 24


def test_map_viewport_reserves_upper_and_lower_hud_bands():
    width, height = 1280, 720
    budget = (
        height - HUD_MAP_TOP - HUD_MAP_GAP
        - TILE_SIZE - HUD_BOTTOM_MARGIN
    )
    _bands, _content_h, geo = hud_stack_layout(*METRICS, width, max_height=budget)
    rows = max(
        1,
        (
            height - geo["total_h"] - HUD_MAP_TOP
            - HUD_MAP_GAP - HUD_BOTTOM_MARGIN
        ) // TILE_SIZE,
    )
    map_bottom = HUD_MAP_TOP + rows * TILE_SIZE
    bottom_y = height - HUD_BOTTOM_MARGIN - geo["bottom_h"]
    log_top = (
        bottom_y - HUD_LOG_GAP - geo["log_panel_h"]
        if geo["log_lines"] else bottom_y
    )
    assert map_bottom + HUD_MAP_GAP <= log_top
