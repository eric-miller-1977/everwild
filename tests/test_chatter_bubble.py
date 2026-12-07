"""Tests for the client-side ambient chatter bubble."""
from pathlib import Path
import sys

import pygame

CLIENT_DIR = Path(__file__).resolve().parents[1] / "client"
if str(CLIENT_DIR) not in sys.path:
    sys.path.insert(0, str(CLIENT_DIR))

from pixel_assets import (  # noqa: E402
    CHATTER_MAX_CHARS, _CHATTER_BG, _CHATTER_TEXT, draw_chatter_bubble,
)


def _surface(width=200, height=120):
    return pygame.Surface((width, height), pygame.SRCALPHA)


def _font():
    if not pygame.font.get_init():
        pygame.font.init()
    return pygame.font.Font(None, 14)


def _has_text_pixels(surface):
    return any(
        tuple(surface.get_at((x, y)))[:3] == _CHATTER_TEXT
        for y in range(surface.get_height())
        for x in range(surface.get_width())
    )


def test_bubble_needs_text_and_font():
    surface = _surface()
    assert draw_chatter_bubble(surface, _font(), "", 40, 40) is None
    assert draw_chatter_bubble(surface, _font(), "   ", 40, 40) is None
    assert draw_chatter_bubble(surface, None, "Привет", 40, 40) is None


def test_bubble_draws_above_the_anchor():
    surface = _surface()
    rect = draw_chatter_bubble(surface, _font(), "Свежий хлеб!", 100, 100)
    assert rect is not None
    assert rect.bottom == 100
    assert rect.centerx == 100
    assert rect.height > 0 and rect.width > 0
    colors = {
        tuple(surface.get_at((x, y)))[:3]
        for y in range(rect.top, rect.bottom)
        for x in range(rect.left, rect.right)
    }
    assert _CHATTER_BG in colors or _CHATTER_TEXT in colors


def test_long_line_is_truncated_instead_of_overflowing():
    surface = _surface()
    long_text = "Очень длинная реплика горожанина на весь экран"
    assert len(long_text) > CHATTER_MAX_CHARS
    rect = draw_chatter_bubble(surface, _font(), long_text, 100, 100)
    short_rect = draw_chatter_bubble(
        _surface(), _font(), "Коротко", 100, 100,
    )
    assert rect is not None and short_rect is not None
    # The truncated line keeps the bubble narrow enough for the map.
    assert rect.width < long_text.__len__() * 10
    assert rect.width < _surface().get_width()


def test_bubble_stays_inside_the_viewport_clip():
    surface = _surface(width=120, height=80)
    clip = pygame.Rect(0, 0, 120, 80)
    rect = draw_chatter_bubble(
        surface, _font(), "Подходи, не стесняйся!", 4, 10, clip,
    )
    assert rect is not None
    assert rect.left >= clip.left
    assert rect.right <= clip.right
    assert rect.top >= clip.top


def test_bubble_renders_text_pixels():
    surface = _surface()
    draw_chatter_bubble(surface, _font(), "Ещё кружку!", 100, 100)
    assert _has_text_pixels(surface)
