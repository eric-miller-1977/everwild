"""Regression tests for the corner-based HUD and compact event journal."""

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
    HUD_BOTTOM_COMPACT_WIDTH, HUD_BOTTOM_MARGIN, HUD_LOG_LINES,
    HUD_LOG_MAX_WIDTH, HUD_LOG_MIN_WIDTH, HUD_LOG_OUTER_MARGIN,
    HUD_LOG_PAD, HUD_MAP_GAP, HUD_MAP_TOP, HUD_NARROW_MAP_TOP,
    HUD_TOP_MARGIN, TILE_SIZE, PixelGame, hud_log_panel_width,
    hud_panel_layout, hud_stack_layout, hud_vertical_metrics,
)

METRICS = (28, 21, 17)


@pytest.mark.parametrize("width,height", [
    (1280, 820), (1280, 430), (760, 720), (480, 720),
    (480, 430), (320, 240), (320, 140),
])
def test_journal_respects_map_and_footer_budget(width, height):
    map_top, map_gap, bottom_margin, compact_vertical = (
        hud_vertical_metrics(height, width)
    )
    budget = height - map_top - map_gap - TILE_SIZE - bottom_margin
    _bands, journal_h, geo = hud_stack_layout(
        *METRICS, width, max_height=budget,
        compact_vertical=compact_vertical,
    )
    assert journal_h == geo["bottom_h"] == geo["log_panel_h"]
    assert geo["total_h"] == journal_h
    if not geo["over_budget"]:
        assert geo["total_h"] <= budget
        assert geo["log_lines"] <= HUD_LOG_LINES
    assert 0 < geo["bottom_w"] <= width


def test_wide_layout_uses_the_requested_three_corners():
    width, height = 1280, 820
    _bands, journal_h, _geo = hud_stack_layout(*METRICS, width)
    panels = hud_panel_layout(width, height, journal_h)

    player = pygame.Rect(panels["player"])
    world = pygame.Rect(panels["world"])
    quest = pygame.Rect(panels["quest"])
    journal = pygame.Rect(panels["journal"])

    assert panels["mode"] == "wide"
    assert player.left == world.left == 12
    assert world.top > player.bottom
    assert quest.left > world.right
    assert quest.width > player.width
    assert quest.right == width - 12
    assert quest.top == player.top
    assert journal.left == 12
    assert journal.bottom == height - HUD_BOTTOM_MARGIN
    assert journal.top > world.bottom
    assert panels["map_top"] == HUD_MAP_TOP


def test_narrow_layout_stacks_panels_without_overlapping():
    width, height = 480, 720
    panels = hud_panel_layout(width, height, 40)
    player = pygame.Rect(panels["player"])
    world = pygame.Rect(panels["world"])
    quest = pygame.Rect(panels["quest"])
    journal = pygame.Rect(panels["journal"])

    assert panels["mode"] == "compact"
    assert player.left == world.left == quest.left == 12
    assert player.bottom < world.top
    assert world.bottom < quest.top
    assert quest.bottom < journal.top
    assert panels["map_top"] == HUD_NARROW_MAP_TOP


def test_short_window_collapses_corner_panels_into_a_status_strip():
    panels = hud_panel_layout(1280, 430, 0)
    assert panels["mode"] == "tiny"
    assert panels["world"] is None
    assert panels["quest"] is None
    assert panels["journal"] is None
    assert panels["player"][1] == 6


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


def test_journal_degradation_is_monotonic():
    previous = None
    for budget in range(0, 100):
        _bands, journal_h, geo = hud_stack_layout(
            *METRICS, 1280, max_height=budget,
        )
        current = geo["log_lines"]
        assert journal_h == geo["log_panel_h"]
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


def test_draw_places_world_below_health_quest_upper_right_and_journal_lower_left():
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

    _bands, journal_h, geo = game._hud_stack_layout(
        width,
        max_height=height - HUD_MAP_TOP - HUD_MAP_GAP
        - TILE_SIZE - HUD_BOTTOM_MARGIN,
    )
    panels = hud_panel_layout(width, height, journal_h)
    player = pygame.Rect(panels["player"])
    world = pygame.Rect(panels["world"])
    quest = pygame.Rect(panels["quest"])
    journal = pygame.Rect(panels["journal"])

    top_blits = [
        rect for rect in surface.blits
        if rect.bottom <= panels["map_top"]
    ]
    journal_blits = [
        rect for rect in surface.blits
        if geo["log_lines"] and journal.top <= rect.top < journal.bottom
    ]
    quest_blits = [
        rect for rect in surface.blits
        if quest.top <= rect.top < quest.bottom
    ]

    assert top_blits
    assert journal_blits
    assert quest_blits
    assert player.left == world.left == 12
    assert world.top > player.bottom
    assert quest.right == width - 12
    assert quest.top == player.top
    assert journal.left == 12
    assert journal.bottom == height - HUD_BOTTOM_MARGIN
    assert min(rect.left for rect in journal_blits) >= journal.left + HUD_LOG_PAD
    assert max(rect.right for rect in journal_blits) <= journal.left + journal.width
    assert max(rect.right for rect in quest_blits) > width // 2


@pytest.mark.parametrize("width", [320, 480, 760, 1280, 1920])
def test_log_text_is_anchored_to_the_lower_left_corner(width):
    height = 820
    game = make_game()
    surface = RecordingSurface((width, height))
    state = {
        "me": {"name": game.name, "hp": 20, "maxhp": 20},
        "day": {"number": 1, "phase": "day"},
    }
    game.draw_hud(surface, HUD_MAP_TOP + 10 * TILE_SIZE, state)
    _bands, journal_h, geo = game._hud_stack_layout(width)
    journal_y = height - HUD_BOTTOM_MARGIN - journal_h
    journal_w = hud_log_panel_width(
        width, game.logs[-geo["log_lines"]:], game.tiny_font,
    )
    log_blits = [
        rect for rect in surface.blits
        if geo["log_lines"] and journal_y <= rect.top < height - HUD_BOTTOM_MARGIN
    ]
    if geo["log_lines"]:
        assert log_blits
        assert min(rect.left for rect in log_blits) >= HUD_LOG_OUTER_MARGIN + HUD_LOG_PAD
        assert max(rect.right for rect in log_blits) <= (
            HUD_LOG_OUTER_MARGIN + journal_w - HUD_LOG_PAD
        )
        assert journal_w <= HUD_LOG_MAX_WIDTH or width < HUD_LOG_MIN_WIDTH + 24


@pytest.mark.parametrize("width,height", [
    (1280, 720), (480, 720), (1280, 820),
])
def test_map_viewport_reserves_top_panels_and_lower_left_journal(width, height):
    map_top, map_gap, bottom_margin, compact_vertical = (
        hud_vertical_metrics(height, width)
    )
    budget = height - map_top - map_gap - TILE_SIZE - bottom_margin
    _bands, journal_h, geo = hud_stack_layout(
        *METRICS, width, max_height=budget,
        compact_vertical=compact_vertical,
    )
    rows = max(
        1,
        (
            height - geo["total_h"] - map_top
            - map_gap - bottom_margin
        ) // TILE_SIZE,
    )
    rows = min(81, rows)
    rows -= (rows + 1) % 2
    map_bottom = map_top + rows * TILE_SIZE
    journal_top = (
        height - bottom_margin - journal_h if geo["log_lines"]
        else height - bottom_margin
    )
    assert map_bottom + map_gap <= journal_top
