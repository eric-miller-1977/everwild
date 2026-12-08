"""Regression tests for the corner HUD over a full-window map."""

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
    HUD_BOTTOM_COMPACT_WIDTH, HUD_BOTTOM_MARGIN, HUD_CONTROLS_GAP,
    HUD_CONTROLS_HEIGHT, HUD_LOG_LINES, HUD_LOG_MAX_WIDTH,
    HUD_LOG_MIN_WIDTH, HUD_LOG_OUTER_MARGIN, HUD_LOG_PAD,
    HUD_MAP_GAP, HUD_MAP_TOP, HUD_TOP_MARGIN, HUD_WORLD_GAP,
    HUD_WORLD_HEIGHT, TILE_SIZE, PixelGame, hud_log_panel_width,
    hud_panel_layout, hud_stack_layout, hud_vertical_metrics,
)

METRICS = (28, 21, 17)


@pytest.mark.parametrize("width,height", [
    (1280, 820), (1280, 430), (760, 720), (480, 720),
    (480, 430), (320, 240), (320, 140),
])
def test_journal_keeps_its_entries_without_reserving_map_space(width, height):
    _bands, journal_h, geo = hud_stack_layout(
        *METRICS, width, max_height=0, compact_vertical=True,
    )

    assert geo["log_lines"] == HUD_LOG_LINES
    assert journal_h == geo["log_panel_h"]
    assert geo["total_h"] == journal_h
    assert geo["over_budget"] is True
    assert hud_vertical_metrics(height, width) == (
        HUD_MAP_TOP, HUD_MAP_GAP, HUD_BOTTOM_MARGIN, False,
    )


def test_wide_layout_has_two_stacked_columns_and_a_lower_left_journal():
    width, height, journal_h = 1280, 820, 48
    panels = hud_panel_layout(width, height, journal_h)

    player = pygame.Rect(panels["player"])
    world = pygame.Rect(panels["world"])
    quest = pygame.Rect(panels["quest"])
    controls = pygame.Rect(panels["controls"])
    journal = pygame.Rect(panels["journal"])

    assert panels["mode"] == "wide"
    assert player.left == world.left == 12
    assert world.top == player.bottom + HUD_WORLD_GAP
    assert quest.top == player.top
    assert quest.left > player.right
    assert controls.left == quest.left
    assert controls.width == quest.width
    assert controls.top == quest.bottom + HUD_CONTROLS_GAP
    assert controls.height == HUD_CONTROLS_HEIGHT
    assert journal.left == 12
    assert journal.bottom == height - HUD_BOTTOM_MARGIN
    assert panels["map_top"] == 0


def test_narrow_layout_stacks_all_four_cards_without_hiding_them():
    width, height, journal_h = 480, 720, 48
    panels = hud_panel_layout(width, height, journal_h)

    player = pygame.Rect(panels["player"])
    world = pygame.Rect(panels["world"])
    quest = pygame.Rect(panels["quest"])
    controls = pygame.Rect(panels["controls"])
    journal = pygame.Rect(panels["journal"])

    assert panels["mode"] == "compact"
    assert player.left == world.left == quest.left == controls.left == 12
    assert player.bottom < world.top
    assert world.bottom < quest.top
    assert quest.bottom < controls.top
    assert controls.bottom < journal.top


def test_short_window_keeps_all_panels_visible_over_the_map():
    panels = hud_panel_layout(1280, 430, 48)
    assert panels["mode"] == "wide"
    assert panels["world"] is not None
    assert panels["quest"] is not None
    assert panels["controls"] is not None
    assert panels["journal"] is not None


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


def test_draw_places_the_separate_quest_and_controls_cards_over_the_map():
    width, height = 1280, 430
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
    game.draw_hud(surface, 0, state)

    _bands, journal_h, geo = game._hud_stack_layout(width)
    panels = hud_panel_layout(width, height, journal_h)
    player = pygame.Rect(panels["player"])
    world = pygame.Rect(panels["world"])
    quest = pygame.Rect(panels["quest"])
    controls = pygame.Rect(panels["controls"])
    journal = pygame.Rect(panels["journal"])

    def blits_inside(rect):
        return [
            item for item in surface.blits
            if rect.left <= item.left < rect.right
            and rect.top <= item.top < rect.bottom
        ]

    assert blits_inside(player)
    assert blits_inside(world)
    assert blits_inside(quest)
    assert blits_inside(controls)
    assert blits_inside(journal)
    assert world.top == player.bottom + HUD_WORLD_GAP
    assert controls.top == quest.bottom + HUD_CONTROLS_GAP
    assert journal.left == 12
    assert journal.bottom == height - HUD_BOTTOM_MARGIN
    assert geo["log_lines"] == HUD_LOG_LINES


@pytest.mark.parametrize("width", [320, 480, 760, 1280, 1920])
def test_log_text_is_anchored_to_the_lower_left_corner(width):
    height = 820
    game = make_game()
    surface = RecordingSurface((width, height))
    state = {
        "me": {"name": game.name, "hp": 20, "maxhp": 20},
        "day": {"number": 1, "phase": "day"},
    }
    game.draw_hud(surface, 0, state)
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


def test_map_viewport_is_not_reserved_for_hud_panels():
    for width, height in ((1280, 820), (1920, 1080), (480, 430)):
        assert hud_vertical_metrics(height, width) == (0, 0, HUD_BOTTOM_MARGIN, False)
