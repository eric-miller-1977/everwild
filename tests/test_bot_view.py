"""Tests for the optional curses spectator view."""
from collections import deque
from types import SimpleNamespace

import curses

from bot.cli import build_parser
from bot.view import BotViewer


class FakeScreen:
    def __init__(self, height=24, width=100, keys=None):
        self.height = height
        self.width = width
        self.keys = list(keys or [])
        self.writes = []
        self.frame = None
        self.refreshed = 0
        self.erased = 0

    def getmaxyx(self):
        return self.height, self.width

    def getch(self):
        return self.keys.pop(0) if self.keys else -1

    def erase(self):
        self.erased += 1
        self.writes.clear()

    def addnstr(self, y, x, text, count, attr=0):
        self.writes.append((y, x, text[:count], attr))

    def refresh(self):
        self.refreshed += 1

    def keypad(self, enabled):
        pass

    def timeout(self, milliseconds):
        pass


class FakeVisual:
    def __init__(self):
        self.frames = []

    def Palette(self):
        return "palette"

    def build_render_state(self, packet, log_lines):
        return {"packet": packet, "logs": list(log_lines)}

    def make_overlay(self, state):
        return {"overlay": True}

    def draw_network_frame(self, screen, state, palette, overlay):
        screen.frame = (state, palette, overlay)


def make_agent():
    return SimpleNamespace(
        name="Watcher",
        state={"t": "state", "me": {"x": 3, "y": 4}},
        welcome={"version": 1},
        behavior_state="normal",
        current_goal="explore:frontier",
        actions=42,
        recent_logs=deque(["found a tree", "attacked a wolf"], maxlen=40),
        stop_requested=False,
    )


def test_view_draws_the_original_network_frame_and_bot_status():
    screen = FakeScreen()
    visual = FakeVisual()
    viewer = BotViewer(visual=visual)
    viewer.screen = screen
    viewer.palette = visual.Palette()
    agent = make_agent()

    viewer.draw(agent)

    assert screen.frame[0]["packet"] is agent.state
    assert screen.frame[1] == "palette"
    assert screen.frame[2] == {"overlay": True}
    assert any("BOT Watcher" in text for _, _, text, _ in screen.writes)
    assert screen.refreshed == 1


def test_view_can_toggle_recent_server_messages_over_the_map():
    screen = FakeScreen(keys=[ord("l")])
    visual = FakeVisual()
    viewer = BotViewer(visual=visual)
    viewer.screen = screen
    viewer.palette = visual.Palette()
    agent = make_agent()

    viewer.draw(agent)

    assert viewer.show_log is True
    assert any("found a tree" in text for _, _, text, attr in screen.writes
               if attr == curses.A_REVERSE)
    assert any("attacked a wolf" in text for _, _, text, attr in screen.writes
               if attr == curses.A_REVERSE)


def test_view_q_key_requests_bot_shutdown():
    screen = FakeScreen(keys=[ord("q")])
    visual = FakeVisual()
    viewer = BotViewer(visual=visual)
    viewer.screen = screen
    viewer.palette = visual.Palette()
    agent = make_agent()

    viewer.draw(agent)

    assert agent.stop_requested is True


def test_view_shows_terminal_size_hint_in_small_windows():
    screen = FakeScreen(height=12, width=50)
    viewer = BotViewer(visual=FakeVisual())
    viewer.screen = screen
    agent = make_agent()

    viewer.draw(agent)

    assert any("60x18" in text for _, _, text, _ in screen.writes)


def test_cli_exposes_watch_and_custom_ui_directory_options():
    args = build_parser().parse_args(["--watch", "--ui-dir", "/tmp/client_ui"])

    assert args.watch is True
    assert args.ui_dir == "/tmp/client_ui"
