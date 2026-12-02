"""Optional curses spectator view for the standalone bot.

The normal bot remains headless and has no UI dependency. Watch mode reuses
the network renderer and self-contained client_ui package; it never imports
server gameplay modules or runs the interactive client loop.
"""
from __future__ import annotations

import curses
import importlib
import os
import sys
from pathlib import Path


_REQUIRED_UI_FILES = (
    "config.py", "render.py", "theme.py", "ui.py", "screens.py",
    "entities.py", "data.py", "logic.py",
)


def load_visual_runtime(ui_dir=None):
    """Load the same network renderer used by the interactive client."""
    root = Path(__file__).resolve().parents[1]
    client_dir = root / "client"
    candidates = []
    if ui_dir:
        candidates.append(Path(ui_dir).expanduser())
    if os.environ.get("CLIENT_UI_DIR"):
        candidates.append(Path(os.environ["CLIENT_UI_DIR"]).expanduser())
    candidates.append(client_dir / "client_ui")

    selected = next((
        path.resolve() for path in candidates
        if all((path / filename).is_file() for filename in _REQUIRED_UI_FILES)
    ), None)
    if selected is None:
        raise FileNotFoundError(
            "Could not find the client_ui renderer package. Expected it at "
            f"{client_dir / 'client_ui'} or pass --ui-dir PATH."
        )
    if not (client_dir / "network_render.py").is_file():
        raise FileNotFoundError(
            f"Network renderer is missing: {client_dir / 'network_render.py'}"
        )

    # network_render.py lives beside client.py; the original visual modules
    # live in client_ui/. The UI directory goes first for imports such as
    # config, render, theme, and data.
    for path in (str(client_dir), str(selected)):
        if path in sys.path:
            sys.path.remove(path)
        sys.path.insert(0, path)
    importlib.invalidate_caches()

    config = importlib.import_module("config")
    config.setup_locale()
    return importlib.import_module("network_render")


class BotViewer:
    """Render bot state with the game's own map, entities, clock, and HUD."""

    def __init__(self, ui_dir=None, visual=None):
        self.visual = visual if visual is not None else load_visual_runtime(ui_dir)
        self.screen = None
        self.palette = None
        self.show_log = False

    def run(self, agent):
        """Run the agent inside curses so drawing stays on the main thread."""
        return curses.wrapper(self._run, agent)

    def _run(self, screen, agent):
        self.screen = screen
        screen.keypad(True)
        screen.timeout(0)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.palette = self.visual.Palette()
        agent.viewer = self
        try:
            agent._refresh_viewer()
            return agent.run()
        finally:
            agent.viewer = None
            self.screen = None

    def _put(self, y, x, value, attr=0):
        if self.screen is None:
            return
        height, width = self.screen.getmaxyx()
        if y < 0 or y >= height or x < 0 or x >= width:
            return
        try:
            self.screen.addnstr(y, x, str(value), max(0, width - x - 1), attr)
        except (curses.error, UnicodeError):
            pass

    def _handle_key(self, agent):
        try:
            key = self.screen.getch()
        except curses.error:
            return
        if key in (ord("q"), ord("Q")):
            agent.stop_requested = True
        elif key in (ord("l"), ord("L")):
            self.show_log = not self.show_log

    def draw(self, agent):
        if self.screen is None:
            return
        self._handle_key(agent)
        height, width = self.screen.getmaxyx()
        self.screen.erase()

        if height < 18 or width < 60:
            self._put(0, 0, "Increase terminal size to at least 60x18.")
            self.screen.refresh()
            return

        if not agent.state or not agent.welcome:
            self._put(1, 2, f"Connecting bot {agent.name} to the game server...")
            self._put(3, 2, "q - stop bot")
            for index, line in enumerate(list(agent.recent_logs)[-4:], 5):
                self._put(index, 2, line)
            self.screen.refresh()
            return

        render_state = self.visual.build_render_state(
            agent.state, list(agent.recent_logs),
        )
        overlay = self.visual.make_overlay(render_state)
        self.visual.draw_network_frame(
            self.screen, render_state, self.palette, overlay,
        )

        # Keep the world's clock (top-right) visible while using the free
        # space on the left for compact bot status.
        goal = agent.current_goal or "-"
        status = (
            f"BOT {agent.name} | {agent.behavior_state} | "
            f"{goal} | actions {agent.actions} | q stop / l log"
        )
        self._put(0, 0, status[:max(1, width - 34)], curses.A_BOLD)

        if self.show_log:
            lines = list(agent.recent_logs)[-min(6, height - 3):]
            start_y = max(1, height - len(lines) - 2)
            for offset, line in enumerate(lines):
                self._put(start_y + offset, 0, f" {line}", curses.A_REVERSE)

        self.screen.refresh()
