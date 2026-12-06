#!/usr/bin/env python3
"""Experimental Pygame client for Everwild's v3 network protocol.

This is an optional graphical client. The existing curses client remains the
default and continues to use the same authoritative server and game rules.
"""
from __future__ import annotations

import argparse
import json
import queue
import socket
import sys
import threading
import time

import pygame

from pixel_assets import make_sprite, TILE_COLORS

PROTOCOL_VERSION = 3
TILE_SIZE = 28
MAP_BG = (20, 25, 31)
HUD_BG = (27, 31, 39)
TEXT = (235, 231, 215)
MUTED = (157, 166, 174)
TILE_NAMES = {
    0: "grass", 1: "tree", 2: "rock", 3: "cave", 4: "water",
    5: "house", 6: "door", 7: "road", 8: "floor",
    9: "stairs_down", 10: "stairs_up", 11: "dirt",
    12: "farmland", 13: "fence", 14: "fence_gate",
}


class Network:
    """Small JSON-lines transport, independent from the curses UI."""

    def __init__(self, host: str, port: int, name: str):
        self.sock = socket.create_connection((host, port), timeout=10)
        self.sock.settimeout(None)
        self.inbox: queue.Queue[dict] = queue.Queue()
        self.lock = threading.Lock()
        self.closed = False
        self.last_ping = time.monotonic()
        threading.Thread(target=self._reader, daemon=True).start()
        self.send(t="hello", name=name, half_w=20, half_h=12)

    def _reader(self):
        try:
            stream = self.sock.makefile("r", encoding="utf-8")
            for line in stream:
                try:
                    self.inbox.put(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except (OSError, UnicodeError):
            pass
        finally:
            self.inbox.put({"t": "_closed"})

    def send(self, **message):
        payload = (json.dumps(message, ensure_ascii=False) + "\n").encode()
        try:
            with self.lock:
                if not self.closed:
                    self.sock.sendall(payload)
        except OSError:
            self.inbox.put({"t": "_closed"})

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()


class PixelGame:
    def __init__(self, host: str, port: int, name: str):
        self.name = name
        self.net = Network(host, port, name)
        self.welcome = None
        self.state = None
        self.logs: list[str] = []
        self.closed = False
        self.pending_action = None
        self.font = None
        self.small_font = None
        self.sprites = {}
        self.screen = None

    def pump(self):
        while True:
            try:
                packet = self.net.inbox.get_nowait()
            except queue.Empty:
                break
            kind = packet.get("t")
            if kind == "welcome":
                self.welcome = packet
                if packet.get("version") != PROTOCOL_VERSION:
                    self.logs.append(
                        f"Protocol mismatch: server v{packet.get('version')}, "
                        f"client v{PROTOCOL_VERSION}"
                    )
                    self.closed = True
            elif kind == "state":
                self.state = packet
            elif kind in ("log", "info", "error", "result"):
                lines = packet.get("lines") or [packet.get("text", "")]
                self.logs.extend(str(line) for line in lines if line)
            elif kind == "chat":
                self.logs.append(f"<{packet.get('from', '?')}> {packet.get('text', '')}")
            elif kind == "_closed":
                self.closed = True
        if time.monotonic() - self.net.last_ping >= 30:
            self.net.send(t="ping")
            self.net.last_ping = time.monotonic()
        self.logs = self.logs[-5:]

    @staticmethod
    def _map_data(state):
        level = state.get("level", {})
        view = state.get("view", {})
        x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
        cells = []
        for row_index, row in enumerate(view.get("rows", [])):
            for col_index, char in enumerate(row):
                if char == " ":
                    continue
                visible = char.islower()
                tile_id = ord(char.lower()) - ord("a")
                if 0 <= tile_id <= 14:
                    cells.append((x0 + col_index, y0 + row_index,
                                  tile_id, visible))
        return level, cells

    def _sprite(self, key):
        if key not in self.sprites:
            self.sprites[key] = pygame.transform.scale(
                make_sprite(key), (TILE_SIZE, TILE_SIZE)
            )
        return self.sprites[key]

    def draw_map(self, surface, state):
        level, cells = self._map_data(state)
        view = state.get("view", {})
        me = state.get("me", {})
        player_x, player_y = int(me.get("x", 0)), int(me.get("y", 0))
        rows = view.get("rows", [])
        view_w = max((len(row) for row in rows), default=1)
        view_h = max(1, len(rows))
        x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
        map_w = view_w * TILE_SIZE
        map_h = view_h * TILE_SIZE
        offset_x = max(0, (surface.get_width() - map_w) // 2)
        offset_y = 12

        surface.fill(MAP_BG)
        for wx, wy, tile_id, visible in cells:
            px = offset_x + (wx - x0) * TILE_SIZE
            py = offset_y + (wy - y0) * TILE_SIZE
            sprite_key = TILE_NAMES.get(tile_id, "grass")
            surface.blit(self._sprite(sprite_key), (px, py))
            if not visible:
                shade = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
                shade.fill((8, 12, 20, 145))
                surface.blit(shade, (px, py))

        for crop in state.get("crops", []):
            cx, cy = int(crop["x"]), int(crop["y"])
            px = offset_x + (cx - x0) * TILE_SIZE
            py = offset_y + (cy - y0) * TILE_SIZE
            crop_key = "crop_mature" if crop.get("ready") else "crop_growing"
            surface.blit(self._sprite(crop_key), (px, py))

        for structure in level.get("structures", []):
            sx, sy = int(structure["x"]), int(structure["y"])
            px = offset_x + (sx - x0) * TILE_SIZE
            py = offset_y + (sy - y0) * TILE_SIZE
            surface.blit(self._sprite(str(structure.get("type", "workbench"))), (px, py))

        for entity in state.get("entities", []):
            ex, ey = int(entity["x"]), int(entity["y"])
            px = offset_x + (ex - x0) * TILE_SIZE
            py = offset_y + (ey - y0) * TILE_SIZE
            key = "elder" if entity.get("elder") else f"entity_{entity.get('ch', '?')}"
            surface.blit(self._sprite(key), (px, py))

        for other in state.get("players", []):
            ox, oy = int(other["x"]), int(other["y"])
            px = offset_x + (ox - x0) * TILE_SIZE
            py = offset_y + (oy - y0) * TILE_SIZE
            surface.blit(self._sprite("player"), (px, py))

        if x0 <= player_x < x0 + view_w and y0 <= player_y < y0 + view_h:
            px = offset_x + (player_x - x0) * TILE_SIZE
            py = offset_y + (player_y - y0) * TILE_SIZE
            surface.blit(self._sprite("player"), (px, py))

        return offset_y + map_h

    def draw_hud(self, surface, map_bottom, state):
        h = surface.get_height()
        pygame.draw.rect(surface, HUD_BG, (0, map_bottom + 10, surface.get_width(), h - map_bottom))
        me = state.get("me", {})
        hp, maxhp = int(me.get("hp", 0)), max(1, int(me.get("maxhp", 1)))
        title = f"{me.get('name', self.name)}   HP {hp}/{maxhp}   Lv {me.get('level', 1)}   Gold {me.get('gold', 0)}"
        surface.blit(self.font.render(title, True, TEXT), (18, map_bottom + 18))
        controls = "WASD/Arrows: move   Shift+direction: attack   T: interact   G: tool   Z: farm   P: potion   R: respawn   Q: quit"
        surface.blit(self.small_font.render(controls, True, MUTED), (18, map_bottom + 48))
        for i, line in enumerate(self.logs[-2:]):
            surface.blit(self.small_font.render(line[:150], True, TEXT),
                         (18, map_bottom + 68 + i * 18))

    def handle_key(self, key, mods):
        directions = {
            pygame.K_UP: (0, -1), pygame.K_w: (0, -1),
            pygame.K_DOWN: (0, 1), pygame.K_s: (0, 1),
            pygame.K_LEFT: (-1, 0), pygame.K_a: (-1, 0),
            pygame.K_RIGHT: (1, 0), pygame.K_d: (1, 0),
            pygame.K_HOME: (-1, -1), pygame.K_PAGEUP: (1, -1),
            pygame.K_END: (-1, 1), pygame.K_PAGEDOWN: (1, 1),
        }
        if key in directions:
            dx, dy = directions[key]
            if self.pending_action:
                self.net.send(t=self.pending_action, dx=dx, dy=dy)
                self.pending_action = None
            elif mods & pygame.KMOD_SHIFT:
                self.net.send(t="attack", dx=dx, dy=dy)
            else:
                self.net.send(t="move", dx=dx, dy=dy)
        elif key == pygame.K_PERIOD:
            self.net.send(t="wait")
        elif key == pygame.K_t:
            self.net.send(t="interact", index=0)
        elif key == pygame.K_g:
            self.pending_action = "tool"
        elif key == pygame.K_z:
            self.pending_action = "farm"
        elif key == pygame.K_n:
            self.pending_action = "fertilize"
        elif key == pygame.K_p:
            self.net.send(t="use", item="potion")
        elif key == pygame.K_e:
            self.net.send(t="use", item="meat")
        elif key == pygame.K_r:
            self.net.send(t="respawn")
        elif key == pygame.K_ESCAPE:
            self.pending_action = None

    def run(self):
        pygame.init()
        self.font = pygame.font.Font(None, 28)
        self.small_font = pygame.font.Font(None, 20)
        self.screen = pygame.display.set_mode((1280, 820), pygame.RESIZABLE)
        pygame.display.set_caption("Everwild — Pixel Client (experimental)")
        clock = pygame.time.Clock()
        try:
            while not self.closed:
                self.pump()
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.closed = True
                    elif event.type == pygame.VIDEORESIZE:
                        self.screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_q:
                            self.closed = True
                        else:
                            self.handle_key(event.key, event.mod)
                if self.state:
                    bottom = self.draw_map(self.screen, self.state)
                    self.draw_hud(self.screen, bottom, self.state)
                else:
                    self.screen.fill(MAP_BG)
                    message = "Connecting to Everwild server..."
                    self.screen.blit(self.font.render(message, True, TEXT), (30, 30))
                    for i, line in enumerate(self.logs[-5:]):
                        self.screen.blit(self.small_font.render(line, True, MUTED), (30, 70 + i * 22))
                if self.pending_action:
                    hint = f"Choose direction for {self.pending_action.upper()} (Esc to cancel)"
                    self.screen.blit(self.small_font.render(hint, True, (255, 220, 120)), (18, 8))
                pygame.display.flip()
                clock.tick(30)
        finally:
            self.net.close()
            pygame.quit()


def main():
    parser = argparse.ArgumentParser(description="Experimental Pygame client for Everwild")
    parser.add_argument("host", nargs="?", default="127.0.0.1")
    parser.add_argument("port", nargs="?", type=int, default=7777)
    parser.add_argument("--name", default=None)
    args = parser.parse_args()
    name = args.name or input("Имя персонажа: ").strip()
    if not name:
        parser.error("Имя не может быть пустым")
    try:
        PixelGame(args.host, args.port, name).run()
    except OSError as exc:
        sys.exit(f"Не удалось подключиться к {args.host}:{args.port}: {exc}")


if __name__ == "__main__":
    main()
