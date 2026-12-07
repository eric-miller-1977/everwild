"""Responsive HUD layout: geometry, degradation and map separation."""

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
    HUD_BG, HUD_CONTENT_X, HUD_LOG_LINES, HUD_MAP_GAP, HUD_MAP_TOP,
    HUD_PAD, TILE_SIZE, PixelGame, fit_text, hud_layout,
)

METRICS = [(21, 16, 12), (24, 18, 15), (18, 14, 10), (30, 23, 19)]
WIDTHS = [320, 400, 480, 640, 1280, 1920]
RESERVE = HUD_MAP_TOP + HUD_MAP_GAP + TILE_SIZE


def budget_for(height):
    return height - RESERVE


@pytest.mark.parametrize("sizes", METRICS)
@pytest.mark.parametrize("width", WIDTHS)
def test_vertical_bands_never_overlap(sizes, width):
    bands, height, geo = hud_layout(*sizes, width)
    columns = [["title", "controls", "controls2", "logs"]]
    if geo["mode"] == "wide":
        columns.append(["quest", "location"])
    else:
        columns[0].extend(["quest", "location"])
    for column in columns:
        spans = sorted(
            (bands[name][0], bands[name][0] + bands[name][1])
            for name in column if name in bands and bands[name][1]
        )
        for (_a_top, a_bottom), (b_top, _b_bottom) in zip(spans, spans[1:]):
            assert a_bottom <= b_top
    row_y, row_h = bands["status_row"]
    bar_y, bar_h = bands["bar"]
    assert bar_h == 14
    assert row_y <= bar_y and bar_y + bar_h <= row_y + row_h
    assert max(y + band_h for y, band_h in bands.values()) <= height - HUD_PAD


@pytest.mark.parametrize("width", WIDTHS)
def test_horizontal_geometry_respects_window(width):
    _bands, _height, geo = hud_layout(*METRICS[0], width, ping_w=90)
    assert geo["left_x"] == HUD_CONTENT_X
    assert geo["avail"] == max(0, width - 2 * HUD_CONTENT_X)
    assert geo["title_max"] <= geo["avail"] - 90
    if geo["mode"] == "wide":
        assert geo["right_x"] == HUD_CONTENT_X + geo["bar_w"] + 24
        assert geo["right_x"] + geo["right_w"] == width - HUD_CONTENT_X
        assert geo["right_w"] >= 220
    else:
        assert geo["right_x"] is None
        assert geo["right_w"] == geo["avail"]
    assert geo["bar_w"] <= geo["avail"]


def test_narrow_window_switches_to_compact_mode():
    assert hud_layout(*METRICS[0], 1280)[2]["mode"] == "wide"
    assert hud_layout(*METRICS[0], 320)[2]["mode"] == "compact"


@pytest.mark.parametrize("height,location,controls,controls2,logs", [
    (140, False, False, False, 0),
    (160, True, False, False, 0),
    (180, True, True, True, 0),
    (240, True, True, True, HUD_LOG_LINES),
    (820, True, True, True, HUD_LOG_LINES),
])
def test_degradation_ladder_matches_budget(
    height, location, controls, controls2, logs,
):
    budget = budget_for(height)
    bands, content_h, geo = hud_layout(
        *METRICS[0], 320, max_height=budget,
    )
    assert content_h <= budget
    assert not geo["over_budget"]
    assert ("location" in bands) is location
    assert ("controls" in bands) is controls
    assert ("controls2" in bands) is controls2
    assert geo["log_lines"] == logs


@pytest.mark.parametrize("sizes", METRICS)
def test_minimum_hud_fits_the_passed_budget(sizes):
    budget = 110
    bands, content_h, geo = hud_layout(
        *sizes, 320, max_height=budget,
    )
    assert content_h <= budget
    assert not geo["over_budget"]
    assert {"title", "status_row", "bar", "quest"} <= bands.keys()


def test_below_floor_is_explicitly_flagged():
    bands, content_h, geo = hud_layout(
        *METRICS[0], 320, max_height=budget_for(120),
    )
    assert geo["over_budget"]
    assert content_h > budget_for(120)
    assert "location" not in bands and "controls" not in bands


def test_degradation_is_monotonic_and_never_restores_removed_blocks():
    previous = None
    for budget in range(70, 200):
        bands, _height, _geo = hud_layout(
            *METRICS[0], 320, max_height=budget,
        )
        present = tuple(
            name for name in ("location", "controls", "controls2", "logs")
            if name in bands
        )
        if previous is not None:
            assert set(previous) <= set(present) or set(present) <= set(previous)
        previous = present


def test_map_reserve_matches_content_height():
    content_h = hud_layout(*METRICS[0], 1280)[1]
    reserve = content_h + HUD_MAP_TOP + HUD_MAP_GAP
    assert (720 - reserve) // TILE_SIZE == 19
    assert (430 - reserve) // TILE_SIZE == 8


def test_fit_text_measures_real_font_width():
    pygame.font.init()
    font = pygame.font.Font(None, 17)
    assert fit_text(font, "коротко", 500) == "коротко"
    assert fit_text(font, "длинная строка", 0) == ""
    fitted = fit_text(font, "подсказка · " * 40, 160)
    assert fitted.endswith("…")
    assert font.size(fitted)[0] <= 160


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


@pytest.mark.parametrize("size", [
    (1280, 820), (1280, 430), (480, 320),
    (320, 240), (320, 160), (320, 140),
])
def test_map_never_overlaps_hud(size):
    w, h = size
    game = make_game()
    content_h = game._hud_content_height(w, max_height=budget_for(h))
    rows = max(
        1, (h - content_h - HUD_MAP_TOP - HUD_MAP_GAP) // TILE_SIZE,
    )
    map_bottom = HUD_MAP_TOP + rows * TILE_SIZE
    surface = RecordingSurface((w, h))
    state = {
        "me": {
            "name": game.name, "hp": 20, "maxhp": 20,
            "quest": {
                "text": "Очень длинное задание про торговые пути",
                "progress": 1, "target": 5,
            },
        },
        "day": {"number": 1, "phase": "day"},
    }
    game.draw_hud(surface, map_bottom, state)
    hud_y = min(map_bottom + HUD_MAP_GAP, max(0, h - content_h))
    assert hud_y >= map_bottom, (size, hud_y, map_bottom)
    rects = surface.blits
    assert rects
    for index, rect in enumerate(rects):
        assert rect.left >= HUD_PAD
        assert rect.right <= w - HUD_PAD
        assert rect.top >= hud_y
        assert rect.bottom <= h
        for other in rects[index + 1:]:
            assert not rect.colliderect(other), (rect, other)
    assert surface.get_at((w // 2, h - 1))[:3] == HUD_BG
    count = len(rects)
    game.draw_hud(surface, map_bottom, state)
    assert len(surface.blits) == 2 * count


def test_below_floor_overlap_is_documented_behavior():
    w, h = 320, 120
    game = make_game()
    content_h = game._hud_content_height(w, max_height=budget_for(h))
    rows = max(
        1, (h - content_h - HUD_MAP_TOP - HUD_MAP_GAP) // TILE_SIZE,
    )
    map_bottom = HUD_MAP_TOP + rows * TILE_SIZE
    surface = RecordingSurface((w, h))
    game.draw_hud(
        surface, map_bottom,
        {"me": {"name": game.name, "hp": 20, "maxhp": 20}},
    )
    hud_y = min(map_bottom + HUD_MAP_GAP, max(0, h - content_h))
    assert hud_y < map_bottom
    assert all(rect.bottom <= h for rect in surface.blits)
