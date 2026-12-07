"""Responsive HUD layout and a separate event feed above the status panel."""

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
    HUD_BG, HUD_BLOCK_GAP, HUD_CONTENT_X, HUD_LOG_LINES, HUD_LOG_PAD, HUD_MAP_GAP,
    HUD_MAP_TOP, HUD_PAD, TILE_SIZE, PixelGame, fit_text, hud_layout,
    hud_stack_layout,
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
    columns = [["title", "controls", "controls2"]]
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


@pytest.mark.parametrize("height,location,controls,controls2", [
    (140, False, False, False),
    (160, True, False, False),
    (180, True, True, True),
    (240, True, True, True),
    (820, True, True, True),
])
def test_hud_degradation_matches_remaining_budget(height, location, controls, controls2):
    budget = budget_for(height)
    bands, content_h, geo = hud_layout(
        *METRICS[0], 320, max_height=budget,
    )
    assert content_h <= budget
    assert not geo["over_budget"]
    assert ("location" in bands) is location
    assert ("controls" in bands) is controls
    assert ("controls2" in bands) is controls2
    assert geo["log_lines"] == 0


@pytest.mark.parametrize("height,expected_lines", [
    (140, 0), (160, 0), (180, 0), (240, 3), (820, 3),
])
def test_event_feed_degrades_before_main_hud(height, expected_lines):
    budget = budget_for(height)
    bands, content_h, geo = hud_stack_layout(
        *METRICS[0], 320, max_height=budget,
    )
    assert geo["log_lines"] == expected_lines
    assert content_h + geo["log_stack_h"] <= budget
    assert not geo["over_budget"]


@pytest.mark.parametrize("sizes", METRICS)
def test_minimum_hud_fits_the_passed_budget(sizes):
    bands, content_h, geo = hud_layout(*sizes, 320, max_height=110)
    assert content_h <= 110
    assert not geo["over_budget"]
    assert {"title", "status_row", "bar", "quest"} <= bands.keys()


def test_below_floor_is_explicitly_flagged():
    bands, content_h, geo = hud_stack_layout(
        *METRICS[0], 320, max_height=budget_for(120),
    )
    assert geo["over_budget"]
    assert content_h + geo["log_stack_h"] > budget_for(120)
    assert "location" not in bands and "controls" not in bands
    assert geo["log_lines"] == 0


def test_event_feed_degradation_is_monotonic():
    previous = None
    for budget in range(70, 240):
        _bands, _height, geo = hud_stack_layout(
            *METRICS[0], 320, max_height=budget,
        )
        state = (geo["log_lines"], "location" in _bands,
                 "controls" in _bands, "controls2" in _bands)
        if previous is not None:
            # As budget grows, no already-visible block may disappear.
            assert previous[0] <= state[0]
            assert all(not a or b for a, b in zip(previous[1:], state[1:]))
        previous = state


def test_stack_reserve_matches_map_viewport():
    bands, content_h, geo = hud_stack_layout(*METRICS[0], 1280)
    reserve = content_h + geo["log_stack_h"] + HUD_MAP_TOP + HUD_MAP_GAP
    assert (720 - reserve) // TILE_SIZE >= 1
    assert (430 - reserve) // TILE_SIZE >= 1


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
def test_event_feed_and_hud_never_overlap_map_or_each_other(size):
    w, h = size
    game = make_game()
    budget = h - HUD_MAP_TOP - HUD_MAP_GAP - TILE_SIZE
    _bands, content_h, geo = game._hud_stack_layout(w, max_height=budget)
    rows = max(
        1,
        (
            h - content_h - geo["log_stack_h"]
            - HUD_MAP_TOP - HUD_MAP_GAP
        ) // TILE_SIZE,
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
    hud_y = min(
        map_bottom + HUD_MAP_GAP + geo["log_stack_h"],
        h - content_h,
    )
    log_y = hud_y - HUD_BLOCK_GAP - geo["log_panel_h"]
    assert hud_y >= map_bottom
    rects = surface.blits
    assert rects
    hud_rects = [r for r in rects if r.top >= hud_y]
    log_rects = [r for r in rects if geo["log_lines"] and r.top < hud_y]
    assert hud_rects and len(log_rects) == geo["log_lines"]
    for rect in hud_rects:
        assert rect.left >= HUD_PAD
        assert rect.right <= w - HUD_PAD
        assert rect.bottom <= h
    for rect in log_rects:
        assert rect.top >= log_y + HUD_LOG_PAD
        assert rect.bottom <= log_y + geo["log_panel_h"] - HUD_LOG_PAD
        assert rect.right <= w - HUD_PAD
    assert all(not a.colliderect(b) for a in hud_rects for b in log_rects)
    if geo["log_lines"]:
        # The feed is painted after the health HUD, so no later HUD drawing
        # can cover its text.
        assert rects[-geo["log_lines"]:] == log_rects
    assert surface.get_at((w // 2, h - 1))[:3] == HUD_BG


def test_below_floor_overlap_is_documented_behavior():
    w, h = 320, 120
    game = make_game()
    budget = h - HUD_MAP_TOP - HUD_MAP_GAP - TILE_SIZE
    _bands, content_h, geo = game._hud_stack_layout(w, max_height=budget)
    rows = max(
        1,
        (
            h - content_h - geo["log_stack_h"]
            - HUD_MAP_TOP - HUD_MAP_GAP
        ) // TILE_SIZE,
    )
    map_bottom = HUD_MAP_TOP + rows * TILE_SIZE
    surface = RecordingSurface((w, h))
    game.draw_hud(
        surface, map_bottom,
        {"me": {"name": game.name, "hp": 20, "maxhp": 20}},
    )
    hud_y = min(
        map_bottom + HUD_MAP_GAP + geo["log_stack_h"],
        max(0, h - content_h),
    )
    assert hud_y < map_bottom
    assert all(rect.bottom <= h for rect in surface.blits)
