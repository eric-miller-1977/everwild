#!/usr/bin/env python3
"""Graphical Pygame client for Everwild's v4 network protocol.

The client handles input and presentation; movement, combat, crafting, AI and
world state remain authoritative on the server.
"""
from __future__ import annotations

import argparse
from array import array
import json
import math
import queue
import secrets
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pygame

from pixel_assets import draw_chatter_bubble, entity_sprite_key, make_sprite
from storybook import draw_map as draw_storybook_map
from pixel_ui import ITEMS, PixelUI, quest_display_entries
from keymap import (
    HOTKEYS, MOVE_DIRECTIONS, direction_for_char, normalize_pygame_event,
)
from isometric import (
    ISO_TILE_HEIGHT, ISO_TILE_WIDTH, diamond_points, grid_to_screen,
    screen_angle_from_grid, visible_grid_bounds,
)

# Reuse shared combat geometry for local targeting previews; the server remains authoritative.
from game_support.data import TYPES
from game_support.logic import aim_preview as game_aim_preview
from game_support.logic import auto_aim_angle as game_auto_aim_angle
from game_support.logic import is_ranged as game_is_ranged
from game_support.logic import reach_ring as game_reach_ring

# Pygame 2 exposes both the legacy VIDEORESIZE event and SDL window events.
# For RESIZABLE windows, its display Surface is updated before these are handled.
DISPLAY_RESIZE_EVENTS = (
    pygame.VIDEORESIZE,
    pygame.WINDOWRESIZED,
    pygame.WINDOWSIZECHANGED,
)

PROTOCOL_VERSION = 4
TILE_SIZE = 28
MAX_VIEW_HALF_W = 48
MAX_VIEW_HALF_H = 40

HUD_FONT_SIZES = (28, 21, 17)
HUD_PAD = 10
HUD_CONTENT_X = 18
HUD_BLOCK_GAP = 6
HUD_LINE_GAP = 2
HUD_COL_GAP = 24
HUD_BAR_H = 14
HUD_LOG_LINES = 2
HUD_LOG_PAD = 6
HUD_LOG_GAP = 8
HUD_LOG_MIN_WIDTH = 260
HUD_LOG_MAX_WIDTH = 520
HUD_LOG_OUTER_MARGIN = 12
HUD_MIN_RIGHT_W = 220
HUD_TOP_MARGIN = 10
HUD_TOP_HEIGHT = 82
HUD_WORLD_GAP = 8
HUD_WORLD_HEIGHT = 82
HUD_MAP_TOP = 0
HUD_MAP_GAP = 0
HUD_BOTTOM_MARGIN = 10
HUD_BOTTOM_COMPACT_WIDTH = 760
HUD_BOTTOM_HEIGHT = 82
HUD_BOTTOM_COMPACT_HEIGHT = 82

# The server enforces a 120 ms movement cooldown; a slightly longer client
# repeat interval avoids sending commands that are guaranteed to be rejected.
MOVE_REPEAT_INTERVAL = 0.15
# Server attack cooldown is 0.45s; the small margin absorbs network jitter.
AUTO_ATTACK_INTERVAL = 0.50
WALK_ANIMATION_DURATION = 0.36
WALK_ANIMATION_FRAME_INTERVAL = 0.12
CHATTER_RADIUS = 9
MAX_PLAYER_NAME = 20
PLAYER_NAME_PREFIXES = (
    "Лесной Лис", "Тихий Ворон", "Медный Ёж", "Северный Барс",
    "Рыжий Сокол", "Смелый Волк", "Старый Следопыт", "Быстрый Енот",
    "Туманный Лис", "Зоркий Ястреб", "Лунный Кот", "Крепкий Дуб",
)
CAMERA_SMOOTHING = 12.0
CAMERA_SNAP_DISTANCE = TILE_SIZE * 3
MAP_BG = (35, 51, 40)
HUD_BG = (31, 43, 37)
TEXT = (246, 235, 207)
MUTED = (185, 178, 151)
ACCENT = (241, 190, 91)
TILE_NAMES = {
    0: "grass", 1: "tree", 2: "rock", 3: "cave", 4: "water",
    5: "house", 6: "door", 7: "road", 8: "floor",
    9: "stairs_down", 10: "stairs_up", 11: "dirt",
    12: "farmland", 13: "fence", 14: "fence_gate",
    15: "region_gate", 16: "snow", 17: "snow_tree", 18: "ice",
    19: "sand", 20: "dune", 21: "desert_rock", 22: "mud",
    23: "swamp_water", 24: "reeds", 25: "swamp_tree",
    26: "low_object", 27: "furniture",
    28: "city_wall", 29: "city_tower",
}



def fit_text(font, text, max_width):
    """Fit text to a pixel width, preserving the longest prefix and an ellipsis."""
    text = str(text)
    max_width = max(0, int(max_width))
    if max_width <= 0:
        return ""
    if font.size(text)[0] <= max_width:
        return text
    ellipsis = "…"
    if font.size(ellipsis)[0] > max_width:
        return ""
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if font.size(text[:mid] + ellipsis)[0] <= max_width:
            low = mid
        else:
            high = mid - 1
    return text[:low] + ellipsis


def hud_layout(title_ls, small_ls, tiny_ls, width, *,
               ping_w=0, log_lines=0, max_height=None, variant=None):
    """Return non-overlapping bands for the main HUD panel."""
    avail = max(0, width - 2 * HUD_CONTENT_X)
    bar_w_wide = min(260, max(96, avail // 3))
    wide = avail - bar_w_wide - HUD_COL_GAP >= HUD_MIN_RIGHT_W
    bar_w = bar_w_wide if wide else min(260, avail)
    right_x = HUD_CONTENT_X + bar_w + HUD_COL_GAP if wide else None
    right_w = avail - bar_w - HUD_COL_GAP if wide else avail

    def assemble(show_location, show_controls, show_controls2):
        bands = {}
        y = HUD_PAD
        bands["title"] = (y, title_ls)
        y += title_ls + HUD_BLOCK_GAP
        if wide:
            rows = 2 if show_location else 1
            row_h = max(
                HUD_BAR_H,
                rows * small_ls + (HUD_LINE_GAP if rows == 2 else 0),
            )
            bands["status_row"] = (y, row_h)
            bands["bar"] = (y + (row_h - HUD_BAR_H) // 2, HUD_BAR_H)
            bands["quest"] = (y, small_ls)
            if show_location:
                bands["location"] = (
                    y + small_ls + HUD_LINE_GAP, small_ls,
                )
            y += row_h + HUD_BLOCK_GAP
        else:
            bands["status_row"] = (y, HUD_BAR_H)
            bands["bar"] = (y, HUD_BAR_H)
            y += HUD_BAR_H + HUD_LINE_GAP
            bands["quest"] = (y, small_ls)
            y += small_ls
            if show_location:
                y += HUD_LINE_GAP
                bands["location"] = (y, small_ls)
                y += small_ls
            y += HUD_BLOCK_GAP
        if show_controls:
            bands["controls"] = (y, tiny_ls)
            y += tiny_ls
            if show_controls2:
                y += HUD_LINE_GAP
                bands["controls2"] = (y, tiny_ls)
                y += tiny_ls
        return bands, y + HUD_PAD

    ladder = [
        (True, True, True),
        (True, True, False),
        (True, False, False),
        (False, False, False),
    ]
    chosen = ladder[0] if variant is None else tuple(variant)
    if variant is None and max_height is not None:
        chosen = ladder[-1]
        for candidate in ladder:
            if assemble(*candidate)[1] <= max_height:
                chosen = candidate
                break

    bands, content_h = assemble(*chosen)
    geo = {
        "mode": "wide" if wide else "compact",
        "left_x": HUD_CONTENT_X,
        "right_x": right_x,
        "right_w": max(0, right_w),
        "bar_w": bar_w,
        "avail": avail,
        "log_lines": 0,
        "title_max": max(0, avail - ping_w - HUD_COL_GAP),
        "over_budget": max_height is not None and content_h > max_height,
    }
    return bands, content_h, geo


def hud_log_panel_width(screen_width, lines, font):
    """Return a compact, content-aware width for the recent event feed."""
    available = max(1, int(screen_width) - 2 * HUD_LOG_OUTER_MARGIN)
    content_width = max(
        (font.size(str(line))[0] for line in lines),
        default=0,
    )
    desired = max(
        HUD_LOG_MIN_WIDTH,
        min(HUD_LOG_MAX_WIDTH, content_width + 2 * HUD_LOG_PAD),
    )
    return min(available, desired)


def hud_vertical_metrics(height, width=None):
    """The map uses the complete window; HUD panels no longer reserve map bands."""
    return 0, 0, HUD_BOTTOM_MARGIN, False


def hud_stack_layout(title_ls, small_ls, tiny_ls, width, *,
                     ping_w=0, log_lines=HUD_LOG_LINES, max_height=None,
                     compact_vertical=False):
    """Return the always-visible lower-left event journal geometry."""
    count = max(0, int(log_lines))
    text_h = (
        count * tiny_ls + (count - 1) * HUD_LINE_GAP
        if count else 0
    )
    panel_h = text_h + 2 * HUD_LOG_PAD if count else 0
    over_budget = max_height is not None and panel_h > max_height
    geo = {
        "mode": "wide" if width >= HUD_BOTTOM_COMPACT_WIDTH else "compact",
        "compact_vertical": False,
        "bottom_h": panel_h,
        "bottom_w": max(1, int(width) - 2 * HUD_LOG_OUTER_MARGIN),
        "bottom_x": HUD_LOG_OUTER_MARGIN,
        "log_lines": count,
        "log_panel_h": panel_h,
        "log_stack_h": 0,
        "total_h": panel_h,
        "over_budget": over_budget,
    }
    return {}, panel_h, geo


def hud_panel_layout(width, height, journal_height=0):
    """Return two stacked HUD columns and the lower-left event journal."""
    width = max(1, int(width))
    height = max(1, int(height))
    journal = (
        HUD_LOG_OUTER_MARGIN,
        height - HUD_BOTTOM_MARGIN - max(0, int(journal_height)),
        min(max(1, width - 24), HUD_LOG_MAX_WIDTH),
        max(0, int(journal_height)),
    ) if journal_height else None

    if width >= HUD_BOTTOM_COMPACT_WIDTH:
        left_width = min(440, max(280, (width - 36) // 2))
        right_width = min(620, max(280, (width - 36) // 2))
        right_x = width - 12 - right_width
        return {
            "mode": "wide",
            "player": (12, HUD_TOP_MARGIN, left_width, HUD_TOP_HEIGHT),
            "world": (
                12, HUD_TOP_MARGIN + HUD_TOP_HEIGHT + HUD_WORLD_GAP,
                left_width, HUD_WORLD_HEIGHT,
            ),
            "quest": (right_x, HUD_TOP_MARGIN, right_width, HUD_BOTTOM_HEIGHT),
            "journal": journal,
            "map_top": 0,
        }

    card_width = max(1, width - 24)
    quest_y = HUD_TOP_MARGIN + HUD_TOP_HEIGHT + HUD_WORLD_GAP + HUD_WORLD_HEIGHT + HUD_WORLD_GAP
    return {
        "mode": "compact",
        "player": (12, HUD_TOP_MARGIN, card_width, HUD_TOP_HEIGHT),
        "world": (
            12, HUD_TOP_MARGIN + HUD_TOP_HEIGHT + HUD_WORLD_GAP,
            card_width, HUD_WORLD_HEIGHT,
        ),
        "quest": (12, quest_y, card_width, HUD_BOTTOM_COMPACT_HEIGHT),
        "journal": journal,
        "map_top": 0,
    }




class Network:
    """Thread-safe JSON-lines socket with a single reader thread."""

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
            with self.sock.makefile("r", encoding="utf-8") as stream:
                for line in stream:
                    try:
                        packet = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(packet, dict):
                        self.inbox.put(packet)
        except (OSError, UnicodeError, ValueError):
            pass
        finally:
            self.inbox.put({"t": "_closed"})

    def send(self, **message):
        payload = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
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
            try:
                self.sock.close()
            except OSError:
                pass


class PixelGame:
    def __init__(
        self, host: str, port: int, name: str, *, fullscreen: bool = False,
        isometric: bool = False, storybook: bool = False,
    ):
        self.name = name
        self.fullscreen = bool(fullscreen)
        self.isometric = bool(isometric)
        self.storybook = bool(storybook)
        self._iso_tile_cache = {}
        self._iso_camera = None
        self.window_size = (1280, 820)
        # Keep dimensions separately: Pygame's display Surface object may
        # survive a resize while its underlying SDL surface changes in place.
        self._last_display_size: tuple[int, int] | None = None
        self.net = Network(host, port, name)
        self.welcome = None
        self.state = None
        self.logs: list[str] = ["Добро пожаловать в Everwild!"]
        self.closed = False
        self.protocol_error = None
        self.pending_action = None
        self.held_move_keys: dict[int, tuple[int, int]] = {}
        self.next_move_at = 0.0
        self.aim_angle: float | None = None
        self.last_angle = 0.0
        self.auto_attack = None
        self.auto_attack_retry_at = 0.0
        self.chat: str | None = None
        self.request_seq = 0
        self.font = None
        self.small_font = None
        self.tiny_font = None
        self.bold_tiny_font = None
        self.sprites = {}
        # Visual-only movement history; server snapshots remain authoritative.
        self._movement_tracks = {}
        # Remember terrain explored on this level, including tiles that later
        # fall outside the server's current view window.
        self.seen: set[tuple[int, int]] = set()
        self._seen_tiles: dict[tuple[int, int], int] = {}
        self._seen_level_key: tuple[str, int, int, int] | None = None
        self._ping_sent_at = None
        self.ping_ms: int | None = None
        self.sound_enabled = True
        self._audio_ready = False
        self.sounds = {}
        self.facing_angle = 45.0
        self.action_animation = None
        self._held_sprite_cache = {}
        self.screen = None
        self._targeting_source = None
        self._targeting_cache = None
        self.ui = PixelUI(self)

    def send_action(self, message_type: str, **payload):
        """Send a server action using the server request/ack protocol."""
        self.request_seq += 1
        request_id = f"{self.name}:{self.request_seq}"
        self.net.send(t=message_type, req_id=request_id, **payload)
        return request_id

    @staticmethod
    def _sound_kind_for_log(value):
        """Classify important journal messages for short optional sound cues."""
        line = str(value).lower()
        if "[бой]" in line or "тебя: -" in line or "погибаешь" in line:
            return "combat"
        if "добыча" in line or "сундук" in line or "получено:" in line:
            return "loot"
        if "задание" in line or "новый уровень" in line or "квест" in line:
            return "quest"
        if any(word in line for word in (
            "урожай собран", "посадил", "срубаешь дерево", "киркой",
            "перекапываешь", "удобрил", "поливаешь", "продукция готова",
        )):
            return "work"
        return None

    @staticmethod
    def _log_color(value):
        """Map journal categories to the consistent semantic colors in the event journal."""
        line = str(value).lower()
        if line.startswith("!") or "[бой]" in line or "тебя: -" in line or "погибаешь" in line:
            return (235, 103, 89)
        if "новый уровень" in line or "победил" in line or "король" in line:
            return (112, 194, 213)
        if "добыча" in line or "сундук" in line or "ты крепнешь" in line:
            return (133, 200, 119)
        if "задание" in line or "квест" in line:
            return (112, 194, 213)
        if any(word in line for word in (
            "киркой", "срубаешь дерево", "перекапываешь", "посадил",
            "урожай собран", "созрела", "поливаешь", "удобрил",
            "накормлено", "продукция готова", "получено:",
        )):
            return (133, 200, 119)
        if "ты бьёшь" in line or "оглушён" in line:
            return (241, 190, 91)
        return TEXT

    @staticmethod
    def _log_bold(value):
        """Highlight work and production events in the event journal."""
        line = str(value).lower()
        return any(word in line for word in (
            "киркой", "срубаешь дерево", "перекапываешь", "посадил",
            "урожай собран", "созрела", "поливаешь", "удобрил",
            "накормлено", "продукция готова", "получено:",
        ))

    @staticmethod
    def _crop_sprite_key(crop):
        """Choose one of three crop silhouettes from authoritative growth data."""
        growth = max(0, int(crop.get("growth", 0)))
        limit = max(1, int(crop.get("limit", 1)))
        if crop.get("ready") or growth >= limit:
            return "crop_mature"
        if growth < limit // 2:
            return "crop_young"
        return "crop_growing"

    @staticmethod
    def _place_name(state):
        """Prefer the server's descriptive place name, with safe legacy fallbacks."""
        level = state.get("level", {})
        explicit = state.get("place_name") or level.get("place_name")
        if explicit:
            return str(explicit)
        name = str(level.get("name") or "Неизвестная местность")
        depth = int(level.get("depth", 0))
        if level.get("dungeon"):
            return f"{name} · глубина {depth}"
        biome_names = {0: "Поля", 1: "Лес", 2: "Горы"}
        biome_name = biome_names.get(level.get("biome"))
        return f"{biome_name} · {name}" if biome_name else name

    def add_log(self, value):
        line = str(value)
        self.logs.append(line)
        self.logs = self.logs[-80:]
        sound_kind = self._sound_kind_for_log(line)
        if sound_kind:
            self._play_sound(sound_kind)

    def _setup_audio(self):
        """Create small procedural sound cues; continue silently if audio is unavailable."""
        try:
            if pygame.mixer.get_init() is None:
                pygame.mixer.init(frequency=22050, size=-16, channels=1)
            mixer_info = pygame.mixer.get_init()
            if not mixer_info:
                return
            sample_rate = int(mixer_info[0])
            tones = {
                "combat": (150, 0.10),
                "loot": (740, 0.12),
                "quest": (560, 0.18),
                "work": (320, 0.07),
                "attack": (230, 0.08),
                "tool": (390, 0.09),
            }
            for name, (frequency, duration) in tones.items():
                count = max(1, int(sample_rate * duration))
                samples = array("h")
                for index in range(count):
                    progress = index / count
                    envelope = min(1.0, progress * 14.0) * (1.0 - progress) ** 1.6
                    sample = int(7500 * envelope * math.sin(
                        2.0 * math.pi * frequency * index / sample_rate
                    ))
                    samples.append(sample)
                self.sounds[name] = pygame.mixer.Sound(buffer=samples.tobytes())
            self._audio_ready = True
        except (pygame.error, OSError):
            self.sounds = {}
            self._audio_ready = False

    def _play_sound(self, name):
        if not getattr(self, "sound_enabled", False) or not getattr(self, "_audio_ready", False):
            return
        sound = getattr(self, "sounds", {}).get(name)
        if sound is not None:
            try:
                sound.play()
            except pygame.error:
                pass

    def _toggle_sound(self):
        self.sound_enabled = not getattr(self, "sound_enabled", True)
        return self.sound_enabled

    def _accept_pong(self, now=None):
        sent_at = getattr(self, "_ping_sent_at", None)
        if sent_at is None:
            return None
        now = time.monotonic() if now is None else float(now)
        self.ping_ms = max(0, round((now - sent_at) * 1000))
        self._ping_sent_at = None
        return self.ping_ms

    def pump(self):
        while True:
            try:
                packet = self.net.inbox.get_nowait()
            except queue.Empty:
                break
            kind = packet.get("t")
            if kind == "welcome":
                self.welcome = packet
                version = packet.get("version")
                if version != PROTOCOL_VERSION:
                    self.protocol_error = (
                        f"Несовместимая версия протокола: сервер v{version}, "
                        f"клиент поддерживает v{PROTOCOL_VERSION}."
                    )
                    self.add_log(self.protocol_error)
                    self.closed = True
                    self.net.close()
            elif kind == "state":
                self.state = packet
                attack = getattr(self, "auto_attack", None)
                if (attack is not None
                        and packet.get("ack") == attack.get("pending_req_id")):
                    attack["pending_req_id"] = None
            elif kind == "log":
                for line in packet.get("lines") or []:
                    self.add_log(line)
            elif kind == "pong":
                self._accept_pong()
            elif kind == "ack":
                attack = getattr(self, "auto_attack", None)
                if (attack is not None
                        and packet.get("req_id") == attack.get("pending_req_id")):
                    attack["pending_req_id"] = None
            elif kind == "result":
                on_message = getattr(self.ui, "on_message", None)
                if callable(on_message):
                    on_message(packet)
            elif kind in ("info", "error"):
                message = packet.get("text", "")
                suppress = (
                    self._handle_auto_attack_error(packet)
                    if kind == "error" else False
                )
                if message and not suppress:
                    display_message = (
                        f"! {message}"
                        if kind == "error" and not message.startswith("!")
                        else message
                    )
                    self.add_log(display_message)
                    if kind == "error":
                        self.ui.notify(display_message)
            elif kind == "chat":
                self.add_log(f'<{packet.get("from", "?")}> {packet.get("text", "")}')
            elif kind == "entity":
                self.ui.on_message(packet)
            elif kind in ("livestock", "village", "dialog", "dialog_end", "shop"):
                self.ui.on_message(packet)
            elif kind == "_closed":
                self.closed = True
        now = time.monotonic()
        if (getattr(self, "_ping_sent_at", None) is not None
                and now - self._ping_sent_at > 10.0):
            self._ping_sent_at = None
        if (getattr(self, "_ping_sent_at", None) is None
                and now - self.net.last_ping >= 5.0):
            self.net.send(t="ping")
            self.net.last_ping = now
            self._ping_sent_at = now
        self.ui.update_entity_index()

    @staticmethod
    def _map_data(state):
        """Decode visible and remembered tile glyphs from the current tile table."""
        level = state.get("level", {})
        view = state.get("view", {})
        x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
        cells = []
        encoded_tiles = {}
        for tile_id in TILE_NAMES:
            encoded_tiles[chr(ord("a") + tile_id)] = (tile_id, "visible")
            encoded_tiles[chr(ord("A") + tile_id)] = (tile_id, "remembered")
        for row_index, row in enumerate(view.get("rows", [])):
            wy = y0 + row_index
            for col_index, char in enumerate(row):
                if char == " ":
                    continue
                decoded = encoded_tiles.get(char)
                if decoded is None:
                    continue
                wx = x0 + col_index
                tile_id, status = decoded
                cells.append((wx, wy, tile_id, status))
        return level, cells

    @staticmethod
    def _entity_animation_key(entity, group, index):
        """Build a stable-enough visual key without requiring protocol changes."""
        identity = next(
            (entity.get(field) for field in ("id", "eid", "entity_id", "uid")
             if entity.get(field) is not None),
            None,
        )
        if identity is None:
            identity = (
                entity.get("name"), entity.get("job"),
                entity.get("ch"), index,
            )
        return group, identity

    def _movement_frame(self, key, x, y, now=None):
        """Return a two-frame walk cycle only shortly after a real tile change."""
        now = time.monotonic() if now is None else now
        tracks = getattr(self, "_movement_tracks", None)
        if tracks is None:
            tracks = self._movement_tracks = {}

        position = (int(x), int(y))
        track = tracks.get(key)
        if track is None:
            tracks[key] = {
                "position": position,
                "started_at": 0.0,
                "moving_until": 0.0,
            }
            return 0

        if track["position"] != position:
            track["position"] = position
            track["started_at"] = now
            track["moving_until"] = now + WALK_ANIMATION_DURATION

        if now >= track["moving_until"]:
            return 0
        elapsed = max(0.0, now - track["started_at"])
        return int(elapsed / WALK_ANIMATION_FRAME_INTERVAL) % 2

    def _sprite(self, key, frame=0, variant=0):
        cache_key = (key, int(frame) % 2, int(variant) % 4)
        if cache_key not in self.sprites:
            sprite = make_sprite(
                key, frame=cache_key[1], variant=cache_key[2],
            )
            self.sprites[cache_key] = pygame.transform.scale(
                sprite, (TILE_SIZE, TILE_SIZE)
            )
        return self.sprites[cache_key]

    def _camera_position(
        self, player_x, player_y, map_w, map_h, now=None,
        world_w=None, world_h=None,
    ):
        """Ease a world-pixel camera toward the player, clamped to level bounds."""
        now = time.monotonic() if now is None else float(now)
        target_x = (float(player_x) + 0.5) * TILE_SIZE - map_w / 2
        target_y = (float(player_y) + 0.5) * TILE_SIZE - map_h / 2

        # The camera's top-left corner cannot leave the world. If a level is
        # smaller than the viewport, center that level instead of exposing void.
        if world_w is not None:
            world_px = max(1, int(world_w)) * TILE_SIZE
            if world_px <= map_w:
                target_x = (world_px - map_w) / 2
            else:
                target_x = min(max(target_x, 0.0), world_px - map_w)
        if world_h is not None:
            world_px = max(1, int(world_h)) * TILE_SIZE
            if world_px <= map_h:
                target_y = (world_px - map_h) / 2
            else:
                target_y = min(max(target_y, 0.0), world_px - map_h)

        viewport_key = (map_w, map_h, world_w, world_h)
        camera = getattr(self, "_camera", None)

        if camera is None or camera["viewport"] != viewport_key:
            self._camera = {
                "x": target_x,
                "y": target_y,
                "last_update": now,
                "viewport": viewport_key,
            }
            return target_x, target_y

        elapsed = max(0.0, now - camera["last_update"])
        dx = target_x - camera["x"]
        dy = target_y - camera["y"]

        # Large discontinuities (e.g. respawn/teleport) should not pan across
        # the entire world. Normal one-cell steps ease smoothly.
        if math.hypot(dx, dy) >= CAMERA_SNAP_DISTANCE:
            camera["x"], camera["y"] = target_x, target_y
        elif elapsed:
            blend = 1.0 - math.exp(-CAMERA_SMOOTHING * elapsed)
            camera["x"] += dx * blend
            camera["y"] += dy * blend

        camera["last_update"] = now
        return camera["x"], camera["y"]

    def _cell_screen_pos(self, x, y, x0, y0, offset_x, offset_y):
        if getattr(self, "isometric", False):
            screen_x, screen_y = grid_to_screen(x, y)
            return (
                round(offset_x + screen_x - ISO_TILE_WIDTH / 2),
                round(offset_y + screen_y - ISO_TILE_HEIGHT / 2),
            )
        return (
            offset_x + (x - x0) * TILE_SIZE,
            offset_y + (y - y0) * TILE_SIZE,
        )

    def _isometric_camera_position(self, player_x, player_y, now=None):
        """Smooth camera in projected world coordinates without altering game state."""
        now = time.monotonic() if now is None else float(now)
        target_x, target_y = grid_to_screen(player_x, player_y)
        camera = getattr(self, "_iso_camera", None)
        viewport_key = (
            getattr(self, "screen", None).get_size()
            if getattr(self, "screen", None) is not None else None
        )
        if camera is None or camera["viewport"] != viewport_key:
            self._iso_camera = {
                "x": target_x, "y": target_y,
                "last_update": now, "viewport": viewport_key,
            }
            return target_x, target_y

        elapsed = max(0.0, now - camera["last_update"])
        dx, dy = target_x - camera["x"], target_y - camera["y"]
        if math.hypot(dx, dy) >= ISO_TILE_WIDTH * 3:
            camera["x"], camera["y"] = target_x, target_y
        elif elapsed:
            blend = 1.0 - math.exp(-CAMERA_SMOOTHING * elapsed)
            camera["x"] += dx * blend
            camera["y"] += dy * blend
        camera["last_update"] = now
        return camera["x"], camera["y"]

    def _iso_diamond_sprite(self, key, frame=0, variant=0):
        """Cache a top-down texture clipped to an isometric ground diamond."""
        cache = getattr(self, "_iso_tile_cache", None)
        if cache is None:
            cache = self._iso_tile_cache = {}
        cache_key = (str(key), int(frame) % 2, int(variant) % 4)
        sprite = cache.get(cache_key)
        if sprite is None:
            source = self._sprite(key, frame=frame, variant=variant)
            sprite = pygame.transform.scale(
                source, (ISO_TILE_WIDTH, ISO_TILE_HEIGHT),
            )
            mask = pygame.Surface(
                (ISO_TILE_WIDTH, ISO_TILE_HEIGHT), pygame.SRCALPHA,
            )
            pygame.draw.polygon(
                mask, (255, 255, 255, 255), diamond_points(0, 0),
            )
            sprite.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            cache[cache_key] = sprite
        return sprite

    def _draw_map_isometric(self, surface, state):
        """Render the same authoritative grid through a client-only iso projection."""
        level, cells = self._map_data(state)
        level_key = (
            str(level.get("region_id") or "heartlands"),
            str(level.get("name") or ""),
            int(level.get("depth", 0)),
            int(level.get("w", 0)),
            int(level.get("h", 0)),
        )
        if getattr(self, "_seen_level_key", None) != level_key:
            self.seen = set()
            self._seen_tiles = {}
            self._seen_level_key = level_key

        current_status = {}
        for wx, wy, tile_id, status in cells:
            position = (wx, wy)
            self.seen.add(position)
            self._seen_tiles[position] = tile_id
            current_status[position] = status

        view = state.get("view", {})
        me = state.get("me", {})
        player_x = int(me.get("x", 0))
        player_y = int(me.get("y", 0))
        x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
        view_w = max((len(row) for row in view.get("rows", [])), default=1)
        view_h = max(1, len(view.get("rows", [])))
        width, height = surface.get_size()
        camera_x, camera_y = self._isometric_camera_position(
            player_x, player_y,
        )
        offset_x = width / 2 - camera_x
        offset_y = height / 2 - camera_y
        viewport = pygame.Rect(0, 0, width, height)
        previous_clip = surface.get_clip()

        region_id = level.get("region_id", "heartlands")
        region_backgrounds = {
            "frostlands": (177, 202, 211),
            "desert": (184, 150, 94),
            "swamp": (39, 62, 53),
            "capital": (89, 94, 94),
        }
        surface.fill(region_backgrounds.get(region_id, MAP_BG))
        surface.set_clip(previous_clip.clip(viewport))

        min_x, max_x, min_y, max_y = visible_grid_bounds(
            player_x, player_y, width, height, padding=2,
        )
        world_w, world_h = level.get("w"), level.get("h")
        if world_w is not None:
            min_x, max_x = max(0, min_x), min(int(world_w), max_x)
        if world_h is not None:
            min_y, max_y = max(0, min_y), min(int(world_h), max_y)

        tile_ids = self._seen_tiles
        is_dungeon = bool(level.get("dungeon"))
        water_frame = int(time.monotonic() * 2) % 2
        region_ground = {
            "frostlands": "snow", "desert": "sand",
            "swamp": "mud", "quarry": "cave_floor",
        }.get(region_id, "grass")
        drawable_static = []
        remembered_cells = []

        def neighbor_mask(wx, wy, matching_ids):
            mask = 0
            for bit, dx, dy in (
                (1, 0, -1), (2, 1, 0), (4, 0, 1), (8, -1, 0),
            ):
                if tile_ids.get((wx + dx, wy + dy)) in matching_ids:
                    mask |= bit
            return mask

        def tile_layers(wx, wy, tile_id):
            """Return a flat ground texture and an optional upright tile sprite."""
            base = region_ground
            upright = None
            if tile_id == 0:
                tree_count = sum(
                    tile_ids.get((wx + dx, wy + dy)) == 1
                    for dx, dy in (
                        (-1, -1), (0, -1), (1, -1),
                        (-1, 0), (1, 0),
                        (-1, 1), (0, 1), (1, 1),
                    )
                )
                base = "forest_floor" if tree_count >= 3 else "grass"
            elif tile_id == 1:
                base, upright = "forest_floor", "tree"
            elif tile_id == 2:
                upright = (
                    f"dungeon_wall_{neighbor_mask(wx, wy, {2})}"
                    if is_dungeon
                    else f"mountain_rock_{neighbor_mask(wx, wy, {2})}"
                )
            elif tile_id == 3:
                base = "dungeon_floor" if is_dungeon else "cave_floor"
            elif tile_id == 5:
                upright = f"house_wall_{neighbor_mask(wx, wy, {5})}"
            elif tile_id == 6:
                if tile_ids.get((wx, wy - 1)) == 8:
                    side = "s"
                elif tile_ids.get((wx, wy + 1)) == 8:
                    side = "n"
                elif tile_ids.get((wx - 1, wy)) == 8:
                    side = "e"
                else:
                    side = "w"
                upright = f"house_door_{side}"
            elif tile_id == 7:
                mask = neighbor_mask(wx, wy, {6, 7})
                paths = {
                    "frostlands": "snow_path",
                    "desert": "sand_path",
                    "swamp": "mud_path",
                }
                base = (
                    paths.get(region_id, f"path_{mask}")
                    if region_id != "capital" else f"city_path_{mask}"
                )
            elif tile_id == 8:
                base = "city_floor" if region_id == "capital" else "floor"
            elif tile_id == 9:
                base = "stairs_down"
            elif tile_id == 10:
                base = "stairs_up"
            elif tile_id == 11:
                base = "dirt"
            elif tile_id == 12:
                base = "farmland"
            elif tile_id in (13, 14):
                mask = neighbor_mask(wx, wy, {13, 14})
                upright = (
                    f"fence_gate_{mask}" if tile_id == 14
                    else f"fence_{mask}"
                )
            elif tile_id == 15:
                upright = "region_gate"
            elif tile_id == 17:
                base, upright = "snow", "snow_tree"
            elif tile_id == 21:
                base, upright = "sand", "desert_rock"
            elif tile_id == 25:
                base, upright = "mud", "swamp_tree"
            elif tile_id in (28, 29):
                mask = neighbor_mask(wx, wy, {28, 29})
                upright = (
                    f"city_tower_{mask}" if tile_id == 29
                    else f"city_wall_{mask}"
                )
            elif tile_id == 27:
                base = "city_floor" if region_id == "capital" else region_ground
            elif tile_id == 4:
                base = "water"
            elif tile_id == 16:
                base = "snow"
            elif tile_id == 18:
                base = "ice"
            elif tile_id == 19:
                base = "sand"
            elif tile_id == 20:
                base = "dune"
            elif tile_id == 22:
                base = "mud"
            elif tile_id == 23:
                base = "swamp_water"
            elif tile_id == 24:
                base = "reeds"
            elif tile_id == 26:
                upright = "low_object"
            elif tile_id == 8 and region_id == "capital":
                base = "city_floor"
            return base, upright

        for wy in range(min_y, max_y):
            for wx in range(min_x, max_x):
                tile_id = tile_ids.get((wx, wy))
                if tile_id is None:
                    continue
                status = current_status.get((wx, wy), "remembered")
                base_key, upright_key = tile_layers(wx, wy, tile_id)
                left, top = self._cell_screen_pos(
                    wx, wy, x0, y0, offset_x, offset_y,
                )
                variant = (
                    (wx * 73856093) ^ (wy * 19349663)
                    ^ (tile_id * 83492791)
                ) & 3
                frame = water_frame if base_key == "water" else 0
                surface.blit(
                    self._iso_diamond_sprite(base_key, frame, variant),
                    (left, top),
                )
                if status == "remembered":
                    drawable_static.append((
                        wx + wy, 4, wx, wy, "memory", None, 0, 0,
                    ))
                if upright_key:
                    drawable_static.append((
                        wx + wy, 0, wx, wy, "sprite", upright_key, 0, variant,
                    ))

        for crop in state.get("crops", []):
            cx, cy = int(crop["x"]), int(crop["y"])
            drawable_static.append((
                cx + cy, 1, cx, cy, "sprite", self._crop_sprite_key(crop), 0, 0,
            ))
        for structure in level.get("structures", []):
            sx, sy = int(structure["x"]), int(structure["y"])
            kind = str(structure.get("type", "workbench"))
            frame = int(time.monotonic() * 4) % 2 if kind == "campfire" else 0
            drawable_static.append((
                sx + sy, 2, sx, sy, "sprite", kind, frame, 0,
            ))
        for furnishing in level.get("furniture", []):
            fx, fy = int(furnishing["x"]), int(furnishing["y"])
            kind = str(furnishing.get("type", "table"))
            frame = int(time.monotonic() * 4) % 2 if kind == "hearth" else 0
            drawable_static.append((
                fx + fy, 3, fx, fy, "sprite", kind, frame, 0,
            ))

        for index, entity in enumerate(state.get("entities", [])):
            ex, ey = int(entity["x"]), int(entity["y"])
            key = entity_sprite_key(entity)
            animation_key = self._entity_animation_key(entity, "entity", index)
            frame = self._movement_frame(animation_key, ex, ey)
            drawable_static.append((
                ex + ey, 5, ex, ey, "entity", key, frame, 0,
            ))
        for index, other in enumerate(state.get("players", [])):
            ox, oy = int(other["x"]), int(other["y"])
            drawable_static.append((
                ox + oy, 6, ox, oy, "player", other, index, 0,
            ))

        player_px = player_py = 0
        if (min_x <= player_x < max_x and min_y <= player_y < max_y):
            frame = self._movement_frame(("player", "local"), player_x, player_y)
            drawable_static.append((
                player_x + player_y, 7, player_x, player_y,
                "local_player", me, frame, 0,
            ))

        memory_shade = pygame.Surface(
            (ISO_TILE_WIDTH, ISO_TILE_HEIGHT), pygame.SRCALPHA,
        )
        pygame.draw.polygon(
            memory_shade, (8, 12, 20, 90), diamond_points(0, 0),
        )
        for _depth, _priority, wx, wy, kind, data, frame, variant in sorted(
            drawable_static, key=lambda item: item[:4],
        ):
            left, top = self._cell_screen_pos(
                wx, wy, x0, y0, offset_x, offset_y,
            )
            if kind == "memory":
                surface.blit(memory_shade, (left, top))
                continue

            px = left + (ISO_TILE_WIDTH - TILE_SIZE) // 2
            py = top + ISO_TILE_HEIGHT - TILE_SIZE
            if kind == "sprite":
                sprite = self._sprite(data, frame=frame, variant=variant)
                surface.blit(sprite, (px, py))
            elif kind == "entity":
                surface.blit(self._sprite(data, frame), (px, py))
            elif kind == "player":
                other = data
                sprite_key = (
                    "player_dead" if int(other.get("hp", 1)) <= 0 else "player"
                )
                surface.blit(self._sprite(sprite_key), (px, py))
                if sprite_key == "player":
                    self._draw_held_equipment(
                        surface, px, py, other.get("weapon") or other.get("tool"),
                        screen_angle_from_grid(
                            float(other.get("facing_angle", 45.0)),
                        ),
                    )
            elif kind == "local_player":
                player_px, player_py = px, py
                surface.blit(self._sprite("player", frame), (px, py))
                self._draw_player_health_bar(surface, px, py, me)

        phase = (state.get("day") or {}).get("phase", "day")
        if phase in ("dusk", "night", "dawn"):
            alpha = {"dusk": 28, "night": 72, "dawn": 42}[phase]
            shade = pygame.Surface((width, height), pygame.SRCALPHA)
            shade.fill((13, 20, 42, alpha))
            surface.blit(shade, (0, 0))

        self._draw_chatter_bubbles(
            surface, state, x0, y0, offset_x, offset_y, view_w, view_h,
        )
        self._draw_entity_health_bars(
            surface, state, x0, y0, offset_x, offset_y,
        )
        self._draw_world_overlays(
            surface, state, x0, y0, offset_x, offset_y, view_w, view_h,
        )
        if player_px or player_py:
            self._draw_player_feedback(surface, me, player_px, player_py)
        surface.set_clip(previous_clip)
        return height

    def draw_map(self, surface, state):
        if getattr(self, "storybook", False):
            return draw_storybook_map(self, surface, state)
        if getattr(self, "isometric", False):
            return self._draw_map_isometric(surface, state)
        level, cells = self._map_data(state)

        # Name/depth identify the current level; dimensions also guard against
        # a same-named replacement map being mistaken for the previous one.
        level_key = (
            str(level.get("region_id") or "heartlands"),
            str(level.get("name") or ""),
            int(level.get("depth", 0)),
            int(level.get("w", 0)),
            int(level.get("h", 0)),
        )
        if getattr(self, "_seen_level_key", None) != level_key:
            self.seen = set()
            self._seen_tiles = {}
            self._seen_level_key = level_key

        current_status = {}
        for wx, wy, tile_id, status in cells:
            position = (wx, wy)
            self.seen.add(position)
            self._seen_tiles[position] = tile_id
            current_status[position] = status

        view = state.get("view", {})
        me = state.get("me", {})
        player_x, player_y = int(me.get("x", 0)), int(me.get("y", 0))
        rows = view.get("rows", [])
        # Actual server data shrinks at level borders; use the requested
        # viewport dimensions for camera math, clipping and HUD placement.
        view_w = max((len(row) for row in rows), default=1)
        view_h = max(1, len(rows))
        viewport_w = max(view_w, getattr(self, "viewport_tiles_w", view_w))
        viewport_h = max(1, getattr(self, "viewport_tiles_h", view_h))
        x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
        map_w, map_h = viewport_w * TILE_SIZE, viewport_h * TILE_SIZE
        # Center the requested world viewport on the display, allowing it to
        # extend past every edge so the map remains visible behind the HUD.
        base_offset_x = (surface.get_width() - map_w) // 2
        base_offset_y = (surface.get_height() - map_h) // 2
        camera_x, camera_y = self._camera_position(
            player_x, player_y, map_w, map_h,
            world_w=level.get("w"), world_h=level.get("h"),
        )
        # Convert world-pixel camera coordinates into the same origin used by
        # every tile/entity/overlay renderer, keeping the whole scene aligned.
        offset_x = base_offset_x + x0 * TILE_SIZE - camera_x
        offset_y = base_offset_y + y0 * TILE_SIZE - camera_y
        viewport = pygame.Rect(base_offset_x, base_offset_y, map_w, map_h)
        previous_clip = surface.get_clip()

        region_id = level.get("region_id", "heartlands")
        region_backgrounds = {
            "frostlands": (177, 202, 211),
            "desert": (184, 150, 94),
            "swamp": (39, 62, 53),
            "capital": (89, 94, 94),
        }
        surface.fill(region_backgrounds.get(region_id, MAP_BG))
        surface.set_clip(previous_clip.clip(viewport))
        water_animation_frame = int(time.monotonic() * 2) % 2
        # Restrict iteration to this viewport instead of scanning the player's
        # entire explored map on every frame.
        first_x = max(0, math.floor(camera_x / TILE_SIZE))
        first_y = max(0, math.floor(camera_y / TILE_SIZE))
        last_x = math.ceil((camera_x + map_w) / TILE_SIZE)
        last_y = math.ceil((camera_y + map_h) / TILE_SIZE)
        if level.get("w") is not None:
            last_x = min(last_x, int(level["w"]))
        if level.get("h") is not None:
            last_y = min(last_y, int(level["h"]))

        cell_ids = self._seen_tiles
        render_cells = []
        for wy in range(first_y, max(first_y, last_y)):
            for wx in range(first_x, max(first_x, last_x)):
                tile_id = cell_ids.get((wx, wy))
                if tile_id is None:
                    continue
                render_cells.append((
                    wx, wy, tile_id,
                    current_status.get((wx, wy), "remembered"),
                ))

        def neighbor_mask(wx, wy, matching_ids):
            mask = 0
            for bit, dx, dy in (
                (1, 0, -1), (2, 1, 0), (4, 0, 1), (8, -1, 0),
            ):
                if cell_ids.get((wx + dx, wy + dy)) in matching_ids:
                    mask |= bit
            return mask

        is_dungeon = bool(level.get("dungeon"))
        remembered_cells = set()
        for wx, wy, tile_id, status in render_cells:
            px, py = self._cell_screen_pos(wx, wy, x0, y0, offset_x, offset_y)
            tile_key = TILE_NAMES.get(tile_id, "grass")

            # Rock and cave cells have different roles on the surface and
            # underground. Render connected cliffs/walls as continuous masses,
            # and render CAVE as a stone walkway/floor rather than a cave icon.
            if tile_id == 2:
                wall_mask = neighbor_mask(wx, wy, {2})
                tile_key = (
                    f"dungeon_wall_{wall_mask}" if is_dungeon
                    else f"mountain_rock_{wall_mask}"
                )
            elif tile_id == 3:
                tile_key = "dungeon_floor" if is_dungeon else "cave_floor"
            elif tile_id == 5:
                wall_mask = neighbor_mask(wx, wy, {5, 6})
                tile_key = (
                    f"city_house_wall_{wall_mask}"
                    if level.get("region_id") == "capital"
                    else f"house_wall_{wall_mask}"
                )
            elif tile_id in (28, 29):
                wall_mask = neighbor_mask(wx, wy, {28, 29})
                tile_key = (
                    f"city_wall_{wall_mask}"
                    if tile_id == 28 else f"city_tower_{wall_mask}"
                )
            elif tile_id == 15 and level.get("region_id") == "capital":
                tile_key = "city_gate"
            elif tile_id == 6:
                # The adjacent interior floor tells which side of the wall the
                # doorway opens onto. This keeps all four house orientations right.
                if cell_ids.get((wx, wy - 1)) == 8:
                    door_side = "s"
                elif cell_ids.get((wx, wy + 1)) == 8:
                    door_side = "n"
                elif cell_ids.get((wx - 1, wy)) == 8:
                    door_side = "e"
                elif cell_ids.get((wx + 1, wy)) == 8:
                    door_side = "w"
                else:
                    door_side = "s"
                tile_key = (
                    f"city_house_door_{door_side}"
                    if level.get("region_id") == "capital"
                    else f"house_door_{door_side}"
                )
            elif tile_id in (8, 27) and level.get("region_id") == "capital":
                tile_key = "city_floor"
            elif tile_id == 7:
                # Paths merge through their four cardinal neighbours. A road
                # touching a house entrance extends right up to its threshold.
                path_mask = neighbor_mask(wx, wy, {6, 7})
                region_id = level.get("region_id", "heartlands")
                region_paths = {
                    "frostlands": "snow_path",
                    "desert": "sand_path",
                    "swamp": "mud_path",
                }
                tile_key = (
                    f"city_path_{path_mask}" if region_id == "capital"
                    else region_paths.get(region_id, f"path_{path_mask}")
                )
            elif tile_id in (13, 14):
                fence_mask = neighbor_mask(wx, wy, {13, 14})
                tile_key = (
                    f"fence_gate_{fence_mask}" if tile_id == 14
                    else f"fence_{fence_mask}"
                )
            elif tile_id == 0:
                # Meadow turns into leaf litter where several trees surround it.
                tree_neighbours = sum(
                    cell_ids.get((wx + dx, wy + dy)) == 1
                    for dx, dy in (
                        (-1, -1), (0, -1), (1, -1),
                        (-1, 0),              (1, 0),
                        (-1, 1),  (0, 1),  (1, 1),
                    )
                )
                if tree_neighbours >= 3:
                    tile_key = "forest_floor"

            # Coordinate-seeded variation keeps adjacent tiles from repeating
            # the exact same texture. It remains stable between frames.
            variant = (
                (wx * 73856093) ^ (wy * 19349663) ^ (tile_id * 83492791)
            ) & 3
            tile_frame = water_animation_frame if tile_key == "water" else 0
            surface.blit(self._sprite(tile_key, tile_frame, variant), (px, py))
            if status == "remembered":
                remembered_cells.add((wx, wy))

        for crop in state.get("crops", []):
            cx, cy = int(crop["x"]), int(crop["y"])
            px, py = self._cell_screen_pos(cx, cy, x0, y0, offset_x, offset_y)
            key = self._crop_sprite_key(crop)
            surface.blit(self._sprite(key), (px, py))

        for structure in level.get("structures", []):
            sx, sy = int(structure["x"]), int(structure["y"])
            px, py = self._cell_screen_pos(sx, sy, x0, y0, offset_x, offset_y)
            structure_type = str(structure.get("type", "workbench"))
            structure_frame = (
                int(time.monotonic() * 4) % 2 if structure_type == "campfire" else 0
            )
            surface.blit(self._sprite(structure_type, structure_frame), (px, py))

        for furnishing in level.get("furniture", []):
            fx, fy = int(furnishing["x"]), int(furnishing["y"])
            px, py = self._cell_screen_pos(fx, fy, x0, y0, offset_x, offset_y)
            furniture_type = str(furnishing.get("type", "table"))
            frame = int(time.monotonic() * 4) % 2 if furniture_type == "hearth" else 0
            surface.blit(self._sprite(furniture_type, frame), (px, py))

        # Shade terrain, crops and structures together; live entities are only
        # supplied by the server for currently visible cells.
        if remembered_cells:
            memory_shade = pygame.Surface(
                (TILE_SIZE, TILE_SIZE), pygame.SRCALPHA,
            )
            memory_shade.fill((8, 12, 20, 90))
            for wx, wy in remembered_cells:
                px, py = self._cell_screen_pos(
                    wx, wy, x0, y0, offset_x, offset_y,
                )
                surface.blit(memory_shade, (px, py))

        for index, entity in enumerate(state.get("entities", [])):
            ex, ey = int(entity["x"]), int(entity["y"])
            px, py = self._cell_screen_pos(ex, ey, x0, y0, offset_x, offset_y)
            key = entity_sprite_key(entity)
            animation_key = self._entity_animation_key(entity, "entity", index)
            frame = self._movement_frame(animation_key, ex, ey)
            surface.blit(self._sprite(key, frame), (px, py))

        for index, other in enumerate(state.get("players", [])):
            ox, oy = int(other["x"]), int(other["y"])
            px, py = self._cell_screen_pos(ox, oy, x0, y0, offset_x, offset_y)
            if int(other.get("hp", 1)) <= 0:
                surface.blit(self._sprite("player_dead"), (px, py))
                continue
            animation_key = self._entity_animation_key(other, "player", index)
            frame = self._movement_frame(animation_key, ox, oy)
            surface.blit(self._sprite("player", frame), (px, py))
            self._draw_held_equipment(
                surface, px, py, other.get("weapon") or other.get("tool"),
                float(other.get("facing_angle", 45.0)),
            )

        if x0 <= player_x < x0 + view_w and y0 <= player_y < y0 + view_h:
            px, py = self._cell_screen_pos(player_x, player_y, x0, y0, offset_x, offset_y)
            frame = self._movement_frame(("player", "local"), player_x, player_y)
            surface.blit(self._sprite("player", frame), (px, py))
            self._draw_player_health_bar(surface, px, py, me)

        phase = (state.get("day") or {}).get("phase", "day")
        if phase in ("dusk", "night", "dawn"):
            alpha = {"dusk": 28, "night": 72, "dawn": 42}[phase]
            shade = pygame.Surface((map_w, map_h), pygame.SRCALPHA)
            shade.fill((13, 20, 42, alpha))
            surface.blit(shade, viewport.topleft)

        # Street chatter sits above the day/night tint so it stays readable.
        self._draw_chatter_bubbles(
            surface, state, x0, y0, offset_x, offset_y, view_w, view_h,
        )

        # Keep gameplay overlays crisp at night, as the original renderer does.
        self._draw_entity_health_bars(
            surface, state, x0, y0, offset_x, offset_y,
        )
        self._draw_world_overlays(
            surface, state, x0, y0, offset_x, offset_y, view_w, view_h,
        )
        if x0 <= player_x < x0 + view_w and y0 <= player_y < y0 + view_h:
            player_px, player_py = self._cell_screen_pos(
                player_x, player_y, x0, y0, offset_x, offset_y,
            )
            self._draw_player_feedback(
                surface, me, player_px, player_py,
            )
        surface.set_clip(previous_clip)
        return base_offset_y + map_h

    def _draw_chatter_bubbles(
        self, surface, state, x0, y0, offset_x, offset_y, view_w, view_h,
    ):
        """Show short ambient lines from nearby world entities."""
        font = getattr(self, "tiny_font", None)
        if font is None:
            return
        clip = surface.get_clip()
        me = state.get("me", {})
        player_x = int(me.get("x", 0))
        player_y = int(me.get("y", 0))
        for entity in state.get("entities", []):
            text = entity.get("chatter")
            if not text:
                continue
            ex, ey = int(entity.get("x", 0)), int(entity.get("y", 0))
            if not (x0 <= ex < x0 + view_w and y0 <= ey < y0 + view_h):
                continue
            # Only voices close to the player: a crowded square would
            # otherwise turn into a wall of overlapping bubbles.
            if max(abs(ex - player_x), abs(ey - player_y)) > CHATTER_RADIUS:
                continue
            px, py = self._cell_screen_pos(
                ex, ey, x0, y0, offset_x, offset_y,
            )
            bubble_x = px + (
                ISO_TILE_WIDTH // 2 if getattr(self, "isometric", False)
                else TILE_SIZE // 2
            )
            bubble_y = py - (
                TILE_SIZE // 2 if getattr(self, "isometric", False) else 2
            )
            draw_chatter_bubble(
                surface, font, text, bubble_x, bubble_y, clip,
            )

    @staticmethod
    def _entity_target_id(entity):
        """Return the stable target key sent by the server, with a test fallback."""
        if entity.get("id") is not None:
            return str(entity["id"])
        return (
            f"{entity.get('kind', '')}:{entity.get('ch', '?')}:"
            f"{entity.get('name', '')}:{int(entity.get('x', 0))}:"
            f"{int(entity.get('y', 0))}"
        )

    def _build_targeting_state(self, state=None):
        """Adapt and cache a network snapshot for the original targeting API."""
        if state is None:
            state = self.state or {}
        if getattr(self, "_targeting_source", None) is state:
            return self._targeting_cache

        level_data = state.get("level", {})
        width = max(1, int(level_data.get("w", 1)))
        height = max(1, int(level_data.get("h", 1)))
        grid = [[0 for _ in range(width)] for _ in range(height)]

        _level, cells = self._map_data(state)
        for x, y, tile_id, _status in cells:
            if 0 <= x < width and 0 <= y < height:
                grid[y][x] = tile_id
        # The viewport's memory cache also contains previously explored
        # cells outside the latest network slice. Keep them in local geometry
        # previews instead of silently treating them as default grass.
        for (x, y), tile_id in getattr(self, "_seen_tiles", {}).items():
            if 0 <= x < width and 0 <= y < height:
                grid[y][x] = tile_id

        me = state.get("me", {})
        player = SimpleNamespace(
            x=int(me.get("x", 0)),
            y=int(me.get("y", 0)),
            equipped_weapon=me.get("weapon"),
        )
        entities = [
            SimpleNamespace(
                x=int(entity.get("x", 0)),
                y=int(entity.get("y", 0)),
                char=str(entity.get("ch", "?")),
                kind=entity.get("kind", "peaceful"),
                attitude=entity.get("att", "neutral"),
                owner=entity.get("owner"),
                hp=int(entity.get("hp", 1)),
                target_id=self._entity_target_id(entity),
            )
            for entity in state.get("entities", [])
            if int(entity.get("hp", 1)) > 0
        ]
        visible = {
            (x, y) for x, y, _tile, status in cells if status == "visible"
        }
        level = SimpleNamespace(
            grid=grid, entities=entities, visible=visible,
        )
        self._targeting_cache = {"player": player, "current": level}
        self._targeting_source = state
        return self._targeting_cache

    def _aim_preview(self, state=None):
        """Return the original client's affected cells, target and weapon mode."""
        if self.aim_angle is None:
            return set(), None, False
        targeting_state = self._build_targeting_state(state)
        cells, target = game_aim_preview(targeting_state, self.aim_angle)
        return set(cells), target, game_is_ranged(targeting_state["player"])

    @staticmethod
    def _should_draw_entity_hp(entity, target=None):
        """Mirror SHOW_ENEMY_HP, also showing the currently selected target."""
        if entity.get("kind") == "chest":
            return False
        hp = max(0, int(entity.get("hp", 0)))
        maxhp = max(1, int(entity.get("maxhp", 1)))
        boss = bool(TYPES.get(str(entity.get("ch", "")), {}).get("boss", False))
        selected = (
            target is not None
            and int(entity.get("x", -1)) == int(target.x)
            and int(entity.get("y", -1)) == int(target.y)
        )
        return boss or hp < maxhp or selected

    @staticmethod
    def _draw_player_health_bar(surface, px, py, me):
        """Draw a compact HP bar at the top edge of the local player tile."""
        hp = max(0, int(me.get("hp", 0)))
        maxhp = max(1, int(me.get("maxhp", 1)))
        ratio = min(1.0, hp / maxhp)
        width, height = TILE_SIZE - 8, 4
        bar = pygame.Rect(px + 4, py + 1, width, height)
        pygame.draw.rect(surface, (18, 23, 24), bar)
        inner = bar.inflate(-2, -2)
        fill = inner.copy()
        fill.width = round(inner.width * ratio)
        color = (
            (204, 75, 66) if ratio <= 0.30
            else (220, 166, 70) if ratio <= 0.60
            else (112, 190, 95)
        )
        if fill.width > 0:
            pygame.draw.rect(surface, color, fill)
        pygame.draw.rect(surface, (235, 221, 183), bar, 1)

    def _draw_entity_health_bars(
        self, surface, state, x0, y0, offset_x, offset_y,
    ):
        entities = state.get("entities", [])
        if not entities:
            return

        target = None
        attack = getattr(self, "auto_attack", None)
        if attack is not None:
            locked = next((
                entity for entity in entities
                if self._entity_target_id(entity) == attack.get("target_id")
            ), None)
            if locked is not None:
                target = SimpleNamespace(
                    x=int(locked.get("x", -1)), y=int(locked.get("y", -1)),
                )
        elif self.aim_angle is not None:
            _cells, target, _ranged = self._aim_preview(state)

        occupied = {
            (int(entity.get("x", -1)), int(entity.get("y", -1)))
            for entity in entities
        }
        player = state.get("me", {})
        player_pos = (int(player.get("x", -1)), int(player.get("y", -1)))
        visible = self._build_targeting_state(state)["current"].visible

        for entity in entities:
            if not self._should_draw_entity_hp(entity, target):
                continue
            ex, ey = int(entity.get("x", -1)), int(entity.get("y", -1))
            screen_y = ey - y0
            above = (ex, ey - 1)

            # Match the original renderer's collision/visibility rules for bars.
            if not getattr(self, "isometric", False):
                if screen_y <= 0 or above in occupied or above == player_pos:
                    continue
                if above not in visible:
                    continue
            elif above in occupied or above == player_pos:
                continue

            hp = max(0, int(entity.get("hp", 0)))
            maxhp = max(1, int(entity.get("maxhp", 1)))
            ratio = min(1.0, hp / maxhp)
            if ratio <= 0.30:
                fill_color = (211, 70, 68)
            elif ratio <= 0.60:
                fill_color = (226, 166, 73)
            else:
                fill_color = (91, 190, 104)

            bar_width, bar_height = TILE_SIZE - 6, 5
            if getattr(self, "isometric", False):
                tile_x, tile_y = self._cell_screen_pos(
                    ex, ey, x0, y0, offset_x, offset_y,
                )
                bar_x = tile_x + (ISO_TILE_WIDTH - bar_width) // 2
                bar_y = tile_y - 7
            else:
                tile_x = offset_x + (ex - x0) * TILE_SIZE
                tile_y = offset_y + (screen_y - 1) * TILE_SIZE
                bar_x = tile_x + (TILE_SIZE - bar_width) // 2
                bar_y = tile_y + (TILE_SIZE - bar_height) // 2
            bar = pygame.Rect(bar_x, bar_y, bar_width, bar_height)
            pygame.draw.rect(surface, (20, 24, 29), bar, border_radius=1)
            inner = bar.inflate(-2, -2)
            pygame.draw.rect(surface, (65, 66, 67), inner)
            if ratio > 0:
                fill = inner.copy()
                fill.width = max(1, round(inner.width * ratio))
                pygame.draw.rect(surface, fill_color, fill)
            pygame.draw.rect(surface, (12, 15, 19), bar, 1, border_radius=1)

    def _draw_world_overlays(
        self, surface, state, x0, y0, offset_x, offset_y,
        view_w, view_h,
    ):
        me = state.get("me", {})
        px, py = int(me.get("x", 0)), int(me.get("y", 0))
        targeting_state = self._build_targeting_state(state)
        player = targeting_state["player"]
        # Keep the weapon radius hidden during ordinary movement/combat.
        # It is useful only while the player is manually aiming with Shift+F.
        if self.aim_angle is not None:
            for tx, ty in game_reach_ring(targeting_state):
                if not (x0 <= tx < x0 + view_w and y0 <= ty < y0 + view_h):
                    continue
                cell_x, cell_y = self._cell_screen_pos(
                    tx, ty, x0, y0, offset_x, offset_y,
                )
                if getattr(self, "isometric", False):
                    pygame.draw.polygon(
                        surface, (106, 156, 205),
                        diamond_points(cell_x, cell_y), 1,
                    )
                else:
                    rect = pygame.Rect(
                        cell_x + 3, cell_y + 3, TILE_SIZE - 6, TILE_SIZE - 6,
                    )
                    pygame.draw.rect(
                        surface, (106, 156, 205), rect, 1, border_radius=4,
                    )

        if self.aim_angle is not None:
            aim_cells, target = game_aim_preview(
                targeting_state, self.aim_angle,
            )
            ranged = game_is_ranged(player)
            # The original preview highlights the actual affected cells:
            # a ray that ends at its first hit for ranged weapons, or the
            # melee sector for close combat. No full-range line is drawn.
            shade = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            if ranged:
                for tx, ty in aim_cells:
                    if not (x0 <= tx < x0 + view_w and y0 <= ty < y0 + view_h):
                        continue
                    cell_x, cell_y = self._cell_screen_pos(
                        tx, ty, x0, y0, offset_x, offset_y,
                    )
                    center = (
                        cell_x + (
                            ISO_TILE_WIDTH // 2 if getattr(self, "isometric", False)
                            else TILE_SIZE // 2
                        ),
                        cell_y + (
                            ISO_TILE_HEIGHT // 2 if getattr(self, "isometric", False)
                            else TILE_SIZE // 2
                        ),
                    )
                    pygame.draw.circle(surface, (255, 213, 103), center, 3)
                    pygame.draw.circle(surface, (70, 48, 24), center, 4, 1)
            else:
                shade.fill((232, 190, 104, 48))
                for tx, ty in aim_cells:
                    if not (x0 <= tx < x0 + view_w and y0 <= ty < y0 + view_h):
                        continue
                    cell_x, cell_y = self._cell_screen_pos(
                        tx, ty, x0, y0, offset_x, offset_y,
                    )
                    if getattr(self, "isometric", False):
                        iso_shade = pygame.Surface(
                            (ISO_TILE_WIDTH, ISO_TILE_HEIGHT), pygame.SRCALPHA,
                        )
                        pygame.draw.polygon(
                            iso_shade, (232, 190, 104, 48), diamond_points(0, 0),
                        )
                        surface.blit(iso_shade, (cell_x, cell_y))
                        pygame.draw.polygon(
                            surface, (232, 190, 104),
                            diamond_points(cell_x, cell_y), 1,
                        )
                    else:
                        surface.blit(shade, (cell_x, cell_y))
                        pygame.draw.rect(
                            surface, (232, 190, 104),
                            (cell_x + 2, cell_y + 2, TILE_SIZE - 4, TILE_SIZE - 4),
                            1, border_radius=3,
                        )

            if target is not None:
                if x0 <= target.x < x0 + view_w and y0 <= target.y < y0 + view_h:
                    target_x, target_y = self._cell_screen_pos(
                        target.x, target.y, x0, y0, offset_x, offset_y,
                    )
                    if getattr(self, "isometric", False):
                        pygame.draw.polygon(
                            surface, (255, 104, 82),
                            diamond_points(target_x, target_y), 2,
                        )
                        target_center = (
                            target_x + ISO_TILE_WIDTH // 2,
                            target_y + ISO_TILE_HEIGHT // 2,
                        )
                    else:
                        target_rect = pygame.Rect(
                            target_x + 2, target_y + 2,
                            TILE_SIZE - 4, TILE_SIZE - 4,
                        )
                        pygame.draw.rect(
                            surface, (255, 104, 82), target_rect, 2,
                            border_radius=4,
                        )
                        target_center = target_rect.center
                    pygame.draw.circle(
                        surface, (255, 220, 170), target_center, 5, 1,
                    )

        if self.pending_action:
            for dx, dy in MOVE_DIRECTIONS.values():
                tx, ty = px + dx, py + dy
                if x0 <= tx < x0 + view_w and y0 <= ty < y0 + view_h:
                    cell_x, cell_y = self._cell_screen_pos(
                        tx, ty, x0, y0, offset_x, offset_y,
                    )
                    if getattr(self, "isometric", False):
                        pygame.draw.polygon(
                            surface, ACCENT, diamond_points(cell_x, cell_y), 2,
                        )
                    else:
                        rect = pygame.Rect(
                            cell_x + 2, cell_y + 2, TILE_SIZE - 4, TILE_SIZE - 4,
                        )
                        pygame.draw.rect(surface, ACCENT, rect, 2, border_radius=4)

    def _hud_line_sizes(self):
        """Use actual font metrics, with stable defaults before font setup."""
        sizes = []
        for name, fallback in zip(
            ("font", "small_font", "tiny_font"), HUD_FONT_SIZES,
        ):
            font = getattr(self, name, None)
            sizes.append(font.get_linesize() if font is not None else fallback)
        return tuple(sizes)

    def _hud_stack_layout(
        self, width, max_height=None, ping_w=0, compact_vertical=False,
    ):
        """Return the coordinated event-feed and HUD layout."""
        return hud_stack_layout(
            *self._hud_line_sizes(), width, ping_w=ping_w,
            max_height=max_height, compact_vertical=compact_vertical,
        )

    def _hud_content_height(self, width, max_height=None):
        """Return the selected main HUD panel height for a width and budget."""
        return self._hud_stack_layout(width, max_height=max_height)[1]

    @staticmethod
    def _draw_hud_card(surface, rect):
        """Draw one restrained, framed HUD card."""
        pygame.draw.rect(surface, (22, 32, 27), rect, border_radius=8)
        pygame.draw.rect(surface, (77, 94, 70), rect, 1, border_radius=8)
        pygame.draw.line(
            surface, (169, 132, 75),
            (rect.left + 10, rect.top + 1),
            (rect.right - 11, rect.top + 1), 2,
        )

    @staticmethod
    def _draw_hud_bar(surface, rect, value, maximum, color):
        pygame.draw.rect(surface, (12, 19, 16), rect, border_radius=4)
        ratio = max(0.0, min(1.0, float(value) / max(1, maximum)))
        fill = rect.copy()
        fill.width = round(rect.width * ratio)
        if fill.width:
            pygame.draw.rect(surface, color, fill, border_radius=4)
        pygame.draw.rect(surface, (93, 105, 78), rect, 1, border_radius=4)

    def draw_hud(self, surface, map_bottom, state):
        h, w = surface.get_height(), surface.get_width()
        _title_ls, _small_ls, tiny_ls = self._hud_line_sizes()
        _bands, journal_h, geo = self._hud_stack_layout(w)
        panels = hud_panel_layout(w, h, journal_h)

        me = state.get("me", {})
        hp = max(0, int(me.get("hp", 0)))
        maxhp = max(1, int(me.get("maxhp", 1)))
        level = int(me.get("level", 1))
        xp = max(0, int(me.get("xp", 0)))
        xp_next = max(1, int(me.get("xp_next", 20)))
        gold = int(me.get("gold", 0))
        day = state.get("day") or {}
        phase_names = {
            "day": "День", "dusk": "Сумерки",
            "night": "Ночь", "dawn": "Рассвет",
        }
        phase = phase_names.get(day.get("phase", "day"), day.get("phase", "day"))
        day_text = f"День {day.get('number', 1)} · {phase}"
        ping = getattr(self, "ping_ms", None)
        ping_text = "PING —" if ping is None else f"PING {ping} мс"

        quest_entries = quest_display_entries(me)
        quest_lines = [
            (
                f"{'Сюжет' if entry['progress'] is None else 'Задание'}: "
                f"{entry['text']}"
                + (
                    f" · {entry['progress']}/{entry['target']}"
                    if entry["progress"] is not None else ""
                )
            )
            for entry in quest_entries
        ] or ["Нет активного задания"]
        # Upper-left: player identity, health and progression.
        player_rect = pygame.Rect(panels["player"])
        self._draw_hud_card(surface, player_rect)
        name = fit_text(
            self.font, me.get("name", self.name),
            max(20, player_rect.width - 132),
        )
        surface.blit(
            self.font.render(name, True, TEXT),
            (player_rect.x + 12, player_rect.y + 4),
        )
        level_label = self.small_font.render(f"УР. {level}", True, ACCENT)
        surface.blit(
            level_label,
            level_label.get_rect(
                topright=(player_rect.right - 12, player_rect.y + 10),
            ),
        )
        hp_label = self.small_font.render(f"HP {hp}/{maxhp}", True, TEXT)
        hp_label_rect = hp_label.get_rect(
            topleft=(player_rect.x + 12, player_rect.y + 38),
        )
        surface.blit(hp_label, hp_label_rect)
        hp_bar = pygame.Rect(
            hp_label_rect.right + 9, player_rect.y + 44,
            max(24, player_rect.right - 12 - hp_label_rect.right - 9),
            10,
        )
        self._draw_hud_bar(surface, hp_bar, hp, maxhp, (174, 70, 62))
        xp_label = self.tiny_font.render(
            f"ОПЫТ {xp}/{xp_next}", True, MUTED,
        )
        xp_label_rect = xp_label.get_rect(
            topleft=(player_rect.x + 12, player_rect.y + 61),
        )
        surface.blit(xp_label, xp_label_rect)
        xp_bar = pygame.Rect(
            xp_label_rect.right + 9, player_rect.y + 67,
            max(20, player_rect.right - 12 - xp_label_rect.right - 9),
            5,
        )
        self._draw_hud_bar(surface, xp_bar, xp, xp_next, (179, 145, 76))

        # Second left card: time, gold, location and network latency.
        world_rect = pygame.Rect(panels["world"])
        self._draw_hud_card(surface, world_rect)
        gold_label = self.small_font.render(
            f"Золото {gold}", True, ACCENT,
        )
        day_label = self.small_font.render(day_text, True, TEXT)
        surface.blit(day_label, (world_rect.x + 12, world_rect.y + 13))
        surface.blit(
            gold_label,
            gold_label.get_rect(
                topright=(world_rect.right - 12, world_rect.y + 13),
            ),
        )
        location_text = f"Локация: {self._place_name(state)}"
        ping_surface = self.tiny_font.render(ping_text, True, ACCENT)
        location = fit_text(
            self.tiny_font, location_text,
            max(40, world_rect.width - ping_surface.get_width() - 38),
        )
        surface.blit(
            self.tiny_font.render(location, True, MUTED),
            (world_rect.x + 12, world_rect.y + 49),
        )
        surface.blit(
            ping_surface,
            ping_surface.get_rect(
                topright=(world_rect.right - 12, world_rect.y + 49),
            ),
        )

        # Upper-right is deliberately two separate cards, matching the left column.
        quest_rect = pygame.Rect(panels["quest"])
        self._draw_hud_card(surface, quest_rect)
        surface.blit(
            self.tiny_font.render("ЗАДАНИЕ", True, ACCENT),
            (quest_rect.x + 12, quest_rect.y + 7),
        )
        for line_index, quest_line in enumerate(quest_lines[:2]):
            quest_surface = self.small_font.render(
                fit_text(self.small_font, quest_line, quest_rect.width - 24),
                True, TEXT,
            )
            surface.blit(
                quest_surface,
                (
                    quest_rect.x + 12,
                    quest_rect.y + 31
                    + line_index * self.small_font.get_linesize(),
                ),
            )

        # The event journal remains fixed to the lower-left edge, over the map.
        if geo["log_lines"]:
            recent_logs = self.logs[-geo["log_lines"]:]
            log_w = hud_log_panel_width(w, recent_logs, self.tiny_font)
            log_x = HUD_LOG_OUTER_MARGIN
            log_y = h - HUD_BOTTOM_MARGIN - geo["log_panel_h"]
            log_rect = pygame.Rect(
                log_x, log_y, log_w, geo["log_panel_h"],
            )
            pygame.draw.rect(
                surface, (18, 25, 23), log_rect, border_radius=7,
            )
            pygame.draw.rect(
                surface, (110, 132, 86), log_rect, 1, border_radius=7,
            )
            pygame.draw.line(
                surface, (190, 151, 84),
                (log_rect.left + 9, log_rect.top + 1),
                (log_rect.right - 10, log_rect.top + 1), 2,
            )
            text_width = max(1, log_w - 2 * HUD_LOG_PAD)
            for i, line in enumerate(recent_logs):
                bold_font = getattr(self, "bold_tiny_font", None)
                log_font = (
                    bold_font if self._log_bold(line) and bold_font
                    else self.tiny_font
                )
                rendered = log_font.render(
                    fit_text(log_font, line, text_width), True,
                    self._log_color(line),
                )
                surface.blit(
                    rendered,
                    (log_rect.x + HUD_LOG_PAD,
                     log_rect.y + HUD_LOG_PAD + i * (tiny_ls + HUD_LINE_GAP)),
                )



    def _direction(self, event):
        char = getattr(event, "unicode", "") or ""
        direction = direction_for_char(char)
        if direction is not None:
            return direction
        return direction_for_char(
            pygame.key.name(event.key),
        )

    def _aim_rotation_step(self):
        weapon = ITEMS.get((self.state or {}).get("me", {}).get("weapon"), {})
        return 15 if weapon.get("ammo") else 45

    def _nearest_target_angle(self):
        """Return the nearest attackable hostile's angle, or None if no target exists."""
        targeting_state = self._build_targeting_state(self.state or {})
        # None is intentional: F must not enter targeting mode by reusing the
        # previous angle when no hostile is in weapon reach or line of sight.
        angle = game_auto_aim_angle(targeting_state, default=None)
        if angle is None:
            return None
        if not game_is_ranged(targeting_state["player"]):
            angle = round(angle / 45.0) * 45.0 % 360
        return angle

    def _send_attack_angle(self, angle, *, tracked=False, target_id=None):
        """Send one attack and play the matching local animation."""
        angle = float(angle) % 360
        self.last_angle = angle
        me = (self.state or {}).get("me", {})
        weapon_id = me.get("weapon")
        weapon = ITEMS.get(weapon_id, {})
        animation = "shoot" if weapon.get("ammo") else "melee"
        self._start_action_animation(angle, animation, item_id=weapon_id)
        payload = {"angle": round(angle, 2)}
        if tracked:
            if target_id is not None:
                payload["target_id"] = target_id
            return self.send_action("attack", **payload)
        self.net.send(t="attack", **payload)
        return None

    def _fire(self):
        if self.aim_angle is None:
            return
        self._send_attack_angle(self.aim_angle)
        self.aim_angle = None

    def _start_auto_attack(self, now=None):
        """Lock the hostile actually selected by the server-compatible hit preview."""
        now = time.monotonic() if now is None else float(now)
        angle = self._nearest_target_angle()
        if angle is None:
            return False
        targeting_state = self._build_targeting_state(self.state or {})
        target = game_aim_preview(targeting_state, angle)[1]
        if (target is None or getattr(target, "attitude", "neutral") != "hostile"
                or getattr(target, "kind", None) == "livestock"
                or getattr(target, "owner", None) == "player"):
            return False

        target_id = getattr(target, "target_id", None)
        if target_id is None:
            return False
        me = (self.state or {}).get("me", {})
        self.auto_attack = {
            "target_id": target_id,
            "weapon_id": me.get("weapon"),
            "pending_req_id": None,
            "next_attack_at": now + AUTO_ATTACK_INTERVAL,
        }
        self.auto_attack["pending_req_id"] = self._send_attack_angle(
            angle, tracked=True, target_id=target_id,
        )
        return True

    def _locked_target_angle(self, target_id):
        """Aim only at the locked entity; never substitute another enemy."""
        state = self.state or {}
        me = state.get("me", {})
        raw_target = next((
            entity for entity in state.get("entities", [])
            if self._entity_target_id(entity) == target_id
        ), None)
        if raw_target is None or int(raw_target.get("hp", 0)) <= 0:
            return None
        if (raw_target.get("att") != "hostile"
                or raw_target.get("kind") == "livestock"
                or raw_target.get("owner") == "player"):
            return None

        dx = int(raw_target.get("x", 0)) - int(me.get("x", 0))
        dy = int(raw_target.get("y", 0)) - int(me.get("y", 0))
        if not (dx or dy):
            return None
        angle = math.degrees(math.atan2(dy, dx)) % 360
        targeting_state = self._build_targeting_state(state)
        if not game_is_ranged(targeting_state["player"]):
            angle = round(angle / 45.0) * 45.0 % 360

        # The preview mirrors server hit resolution. Stop rather than hit a
        # different creature if the target moved behind a blocker or another foe.
        hit_target = game_aim_preview(targeting_state, angle)[1]
        if hit_target is None or getattr(hit_target, "target_id", None) != target_id:
            return None
        return angle

    def _handle_auto_attack_error(self, packet):
        """Handle a correlated server rejection without creating cooldown spam."""
        attack = getattr(self, "auto_attack", None)
        if (attack is None
                or packet.get("req_id") != attack.get("pending_req_id")):
            return False
        attack["pending_req_id"] = None
        if packet.get("code") == "cooldown":
            try:
                retry_after = max(0.0, float(packet.get("retry_after", 0.0)))
            except (TypeError, ValueError):
                retry_after = 0.0
            attack["next_attack_at"] = time.monotonic() + retry_after + 0.05
            return True
        self.auto_attack = None
        # Avoid retrying a server-rejected target on every render frame.
        self.auto_attack_retry_at = time.monotonic() + AUTO_ATTACK_INTERVAL
        return False

    def update_auto_attack(self, now=None):
        """Automatically attack the nearest reachable hostile while combat is allowed."""
        now = time.monotonic() if now is None else float(now)
        state = self.state or {}
        me = state.get("me", {})

        # Automatic combat pauses for interfaces and explicit manual aiming.
        if (self.closed or getattr(self.ui, "modal", None)
                or self.chat is not None or self.aim_angle is not None
                or self.pending_action is not None):
            self.auto_attack = None
            return
        if not me or int(me.get("hp", 1)) <= 0:
            self.auto_attack = None
            return

        attack = getattr(self, "auto_attack", None)
        if attack is not None and me.get("weapon") != attack.get("weapon_id"):
            self.auto_attack = None
            attack = None

        # No keypress is required: acquire a target as soon as a hostile is
        # visible, in weapon reach and reachable by the weapon's attack path.
        if attack is None:
            if now < getattr(self, "auto_attack_retry_at", 0.0):
                return
            self._start_auto_attack(now=now)
            return

        angle = self._locked_target_angle(attack["target_id"])
        if angle is None:
            # The current target died, moved out of reach, or became blocked.
            # Immediately look for another eligible hostile instead of stopping
            # automatic combat entirely.
            self.auto_attack = None
            self._start_auto_attack(now=now)
            return
        if attack.get("pending_req_id") is not None or now < attack["next_attack_at"]:
            return

        attack["pending_req_id"] = self._send_attack_angle(
            angle, tracked=True, target_id=attack["target_id"],
        )
        attack["next_attack_at"] = now + AUTO_ATTACK_INTERVAL

    def cancel_auto_attack(self):
        self.auto_attack = None

    def _start_action_animation(self, angle, kind, *, item_id=None, now=None):
        """Start a brief visual-only swing, shot or tool-use animation."""
        now = time.monotonic() if now is None else float(now)
        duration = {"shoot": 0.22, "melee": 0.34, "tool": 0.32}.get(kind, 0.30)
        self.facing_angle = float(angle) % 360
        self.action_animation = {
            "kind": kind,
            "item_id": item_id,
            "angle": self.facing_angle,
            "started_at": now,
            "duration": duration,
        }
        self._play_sound("tool" if kind == "tool" else "attack")

    def _draw_held_equipment(self, surface, px, py, item_id, angle=45.0):
        """Draw the equipped 16x16 item sprite rotated toward the facing direction."""
        if not item_id:
            return
        direction = int(round(float(angle) / 15.0)) % 24
        cache = getattr(self, "_held_sprite_cache", None)
        if cache is None:
            cache = self._held_sprite_cache = {}
        key = (str(item_id), direction)
        sprite = cache.get(key)
        if sprite is None:
            base = self._sprite(f"held_{item_id}")
            sprite = pygame.transform.rotate(base, -(direction * 15))
            cache[key] = sprite
        radians = math.radians(direction * 15)
        center = (
            px + TILE_SIZE // 2 + round(math.cos(radians) * 5),
            py + TILE_SIZE // 2 + round(math.sin(radians) * 5),
        )
        surface.blit(sprite, sprite.get_rect(center=center))

    def _draw_player_feedback(self, surface, me, px, py, now=None):
        """Draw the current loadout plus an expiring local action effect."""
        now = time.monotonic() if now is None else float(now)
        animation = getattr(self, "action_animation", None)
        progress = 0.0
        if animation is not None:
            duration = max(0.001, float(animation.get("duration", 0.30)))
            elapsed = max(0.0, now - float(animation.get("started_at", now)))
            if elapsed >= duration:
                self.action_animation = None
                animation = None
            else:
                progress = elapsed / duration

        item_id = me.get("weapon") or me.get("tool")
        if animation and animation.get("kind") == "tool":
            item_id = me.get("tool") or item_id
        angle = animation.get("angle") if animation else getattr(self, "facing_angle", 45.0)
        if getattr(self, "isometric", False):
            angle = screen_angle_from_grid(angle)
        self._draw_held_equipment(surface, px, py, item_id, angle)

        if animation is None:
            return
        center = (px + TILE_SIZE // 2, py + TILE_SIZE // 2)
        radians = math.radians(float(animation.get("angle", angle)))
        dx, dy = math.cos(radians), math.sin(radians)
        if animation.get("kind") == "shoot":
            muzzle = (round(center[0] + dx * 11), round(center[1] + dy * 11))
            trail = 7 + round(5 * progress)
            end = (round(muzzle[0] + dx * trail), round(muzzle[1] + dy * trail))
            pygame.draw.line(surface, (244, 169, 74), muzzle, end, 3)
            pygame.draw.line(surface, (255, 232, 155), muzzle, end, 1)
            pygame.draw.circle(surface, (255, 241, 184), muzzle, max(1, 3 - round(progress * 2)))
            pygame.draw.circle(surface, (239, 126, 52), muzzle, 4, 1)
            return

        # A short, bright arc sweeps across the facing direction. Tool swings
        # use a cooler steel glint while swords and axes use a warm blade flash.
        sweep = -52 + 104 * min(1.0, progress * 1.35)
        color = (204, 190, 151) if animation.get("kind") == "tool" else (247, 210, 126)
        highlight = (243, 230, 190) if animation.get("kind") == "tool" else (255, 239, 184)
        for spread in (-13, 0, 13):
            theta = math.radians(float(animation.get("angle", angle)) + sweep + spread)
            vx, vy = math.cos(theta), math.sin(theta)
            start = (round(center[0] + vx * 8), round(center[1] + vy * 8))
            end = (round(center[0] + vx * 21), round(center[1] + vy * 21))
            pygame.draw.line(surface, color, start, end, 3 if spread == 0 else 2)
            if spread == 0:
                inner = (round(center[0] + vx * 10), round(center[1] + vy * 10))
                pygame.draw.line(surface, highlight, inner, end, 1)

    def _open_chat(self):
        self.chat = ""
        try:
            pygame.key.start_text_input()
        except pygame.error:
            pass

    def _close_chat(self):
        self.chat = None
        try:
            pygame.key.stop_text_input()
        except pygame.error:
            pass

    def _held_move_direction(self):
        """Return the most recently pressed movement direction, if any."""
        if not self.held_move_keys:
            return None
        last_key = next(reversed(self.held_move_keys))
        return self.held_move_keys[last_key]

    def _send_move(self, direction):
        dx, dy = direction
        self.net.send(t="move", dx=dx, dy=dy)

    def _start_held_movement(self, key, direction):
        """Move immediately, then repeat while this physical key stays down."""
        if key in self.held_move_keys:
            # Ignore OS-generated repeated KEYDOWN events for an already-held key.
            return

        previous_direction = self._held_move_direction()
        self.facing_angle = math.degrees(math.atan2(direction[1], direction[0])) % 360
        self.held_move_keys[key] = direction
        if direction != previous_direction:
            self._send_move(direction)
        self.next_move_at = time.monotonic() + MOVE_REPEAT_INTERVAL

    def handle_key_up(self, event):
        """Stop repeating the physical key that started the movement."""
        # Keep the original SDL key symbol here: KEYUP must match the exact
        # identity stored by KEYDOWN, even when the active layout is Cyrillic.
        key = event.key
        previous_direction = self._held_move_direction()
        self.held_move_keys.pop(key, None)
        current_direction = self._held_move_direction()
        if current_direction is None:
            self.next_move_at = 0.0
        elif current_direction != previous_direction:
            self.next_move_at = time.monotonic() + MOVE_REPEAT_INTERVAL

    def clear_held_movement(self):
        self.held_move_keys.clear()
        self.next_move_at = 0.0

    def update_held_movement(self, now=None):
        """Send fixed-rate movement repeats without depending on OS key repeat."""
        if (self.ui.modal or self.chat is not None or self.aim_angle is not None
                or self.pending_action is not None or self.closed):
            self.clear_held_movement()
            return
        direction = self._held_move_direction()
        if direction is None:
            return
        now = time.monotonic() if now is None else now
        if now >= self.next_move_at:
            self._send_move(direction)
            self.next_move_at = now + MOVE_REPEAT_INTERVAL

    def handle_key(self, event):
        if self.ui.modal:
            self.ui.handle_key(event)
            return
        if self.chat is not None:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.chat.strip():
                    self.net.send(t="chat", text=self.chat[:200])
                self._close_chat()
            elif event.key == pygame.K_ESCAPE:
                self._close_chat()
            elif event.key == pygame.K_BACKSPACE:
                self.chat = self.chat[:-1]
            return

        if event.key == pygame.K_ESCAPE and getattr(self.ui, "side_panel", None):
            self.ui.side_panel = None
            return

        key, char = normalize_pygame_event(event)
        lower = char.lower()
        direction = self._direction(event)

        if self.aim_angle is not None:
            if key in (pygame.K_ESCAPE, pygame.K_x) or lower == "x":
                self.aim_angle = None
            elif lower == "h":
                step = self._aim_rotation_step()
                self.aim_angle = (self.aim_angle - step) % 360
            elif lower == "l":
                step = self._aim_rotation_step()
                self.aim_angle = (self.aim_angle + step) % 360
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE, pygame.K_f) or lower == "f":
                self._fire()
            return

        if self.pending_action:
            if key == pygame.K_ESCAPE:
                self.pending_action = None
                return
            if direction:
                action, self.pending_action = self.pending_action, None
                dx, dy = direction
                self.net.send(t=action, dx=dx, dy=dy)
                if action == "tool":
                    me = (self.state or {}).get("me", {})
                    angle = math.degrees(math.atan2(dy, dx)) % 360
                    self._start_action_animation(
                        angle, "tool", item_id=me.get("tool"),
                    )
                return
            # Former diagonal keys are intentionally inert while targeting.
            # This keeps B/N from opening skills or switching the pending action.
            if lower in ("y", "u", "b", "n"):
                return
            # Other keys retain their normal shortcuts while the requested
            # direction remains pending.

        if direction:
            self._start_held_movement(event.key, direction)
        elif key == pygame.K_PERIOD or char == ".":
            self.net.send(t="wait")
        elif lower == HOTKEYS["interact"].lower():
            self.ui.open_interaction()
        elif lower == HOTKEYS["respawn"].lower():
            self.net.send(t="respawn")
        elif lower == HOTKEYS["inventory"].lower():
            self.ui.open_activity_menu()
        elif ((key == pygame.K_f or lower in ("f", "а"))
              and getattr(event, "mod", 0) & pygame.KMOD_SHIFT):
            self.cancel_auto_attack()
            self.aim_angle = self._nearest_target_angle()
            if self.aim_angle is None:
                self.aim_angle = float(getattr(self, "last_angle", 0.0)) % 360
        elif lower == HOTKEYS["journal"].lower():
            self.ui.open_journal()
        elif lower == HOTKEYS["tool"].lower():
            self.pending_action = "tool"
        elif lower == HOTKEYS["farm"].lower():
            self.pending_action = "farm"
        elif lower == HOTKEYS["fertilize"].lower():
            self.pending_action = "fertilize"
        elif key == pygame.K_TAB:
            self.ui.toggle_side_panel()
        elif key == pygame.K_1:
            self.ui.toggle_side_panel("stats")
        elif key == pygame.K_2:
            self.ui.toggle_side_panel("quests")
        elif key in (pygame.K_ESCAPE, pygame.K_SPACE):
            self.ui.open_pause()
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._open_chat()

    def toggle_fullscreen(self):
        """Switch display mode while preserving the last user-sized window."""
        if self.screen is not None and not self.fullscreen:
            self.window_size = self.screen.get_size()
        self.fullscreen = not self.fullscreen
        if self.screen is not None:
            self._set_display_mode(
                None if self.fullscreen else self.window_size,
            )
            self.resize_viewport(*self.screen.get_size())
        return self.fullscreen

    def resize_viewport(self, width: int, height: int):
        """Request an odd tile viewport large enough to cover the full display."""
        if getattr(self, "isometric", False):
            # The inverse diamond projection expands a rectangular display into
            # a square grid-space window: x/y each need W/(2*tile_w)+H/(2*tile_h).
            required_half = math.ceil(
                max(1, width) / (2 * ISO_TILE_WIDTH)
                + max(1, height) / (2 * ISO_TILE_HEIGHT)
            )
            half_w = min(MAX_VIEW_HALF_W, max(5, required_half))
            half_h = min(MAX_VIEW_HALF_H, max(5, required_half))
            visible_w = half_w * 2 + 1
            visible_h = half_h * 2 + 1
        else:
            def covering_tiles(pixels, max_half):
                max_tiles = max_half * 2 + 1
                count = min(
                    max_tiles,
                    max(11, math.ceil(max(1, pixels) / TILE_SIZE)),
                )
                if count % 2 == 0:
                    count = count + 1 if count < max_tiles else count - 1
                return count

            visible_w = covering_tiles(width, MAX_VIEW_HALF_W)
            visible_h = covering_tiles(height, MAX_VIEW_HALF_H)
            half_w = (visible_w - 1) // 2
            half_h = (visible_h - 1) // 2

        self.viewport_tiles_w = visible_w
        self.viewport_tiles_h = visible_h
        self.net.send(t="resize", half_w=half_w, half_h=half_h)


    def _set_display_mode(self, window_size=None):
        """Create the display in fullscreen by default, preserving windowed mode on request."""
        if self.fullscreen:
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            size = window_size or getattr(self, "window_size", (1280, 820))
            self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self.window_size = self.screen.get_size()
        self._last_display_size = self.screen.get_size()
        return self.screen

    def _sync_display_size(self):
        """Adopt the Surface resized by Pygame or the window manager.

        Pygame 2 updates its display Surface for a resizable window. Calling
        set_mode() again from a resize event destroys and recreates the window,
        which can feed another resize notification back into a tiling WM.
        """
        surface = pygame.display.get_surface()
        if surface is None:
            return False

        # Do not read the previous dimensions from self.screen: Pygame can
        # update the existing display Surface in place, making that read return
        # the *new* dimensions and hiding the resize from this comparison.
        previous_size = getattr(self, "_last_display_size", None)
        size = surface.get_size()
        self.screen = surface
        self._last_display_size = size

        if not self.fullscreen:
            self.window_size = size

        if size == previous_size:
            return False

        self.resize_viewport(*size)
        return True

    def draw(self):
        if not self.state or not self.welcome:
            self.screen.fill(MAP_BG)
            message = self.font.render("Подключение к игровому серверу…", True, TEXT)
            self.screen.blit(message, (30, 30))
            for i, line in enumerate(self.logs[-6:]):
                self.screen.blit(self.small_font.render(line, True, MUTED),
                                 (30, 76 + i * 24))
        else:
            map_bottom = self.draw_map(self.screen, self.state)
            self.draw_hud(self.screen, map_bottom, self.state)
        if self.chat is not None:
            h = self.screen.get_height()
            pygame.draw.rect(self.screen, HUD_BG, (0, h - 40, self.screen.get_width(), 40))
            prompt = self.font.render("> " + self.chat + "▏", True, TEXT)
            self.screen.blit(prompt, (16, h - 34))
        if self.pending_action:
            hint = f"Выбери направление для {self.pending_action.upper()} · HJKL · Esc отмена"
            rendered = self.small_font.render(hint, True, ACCENT)
            self.screen.blit(rendered, (18, 8))
        if self.aim_angle is not None:
            hint = "Прицел · H/L повернуть · Enter/F выстрелить · Esc отмена"
            rendered = self.small_font.render(hint, True, ACCENT)
            self.screen.blit(rendered, (18, 8))
        self.ui.draw(self.screen)

    def initialize(self, *, screen=None):
        """Prepare fonts, audio and gameplay on an existing or new display."""
        self.font = pygame.font.Font(None, HUD_FONT_SIZES[0])
        self.small_font = pygame.font.Font(None, HUD_FONT_SIZES[1])
        self.tiny_font = pygame.font.Font(None, HUD_FONT_SIZES[2])
        self.bold_tiny_font = pygame.font.Font(None, HUD_FONT_SIZES[2])
        self.bold_tiny_font.set_bold(True)
        self._setup_audio()

        if screen is None:
            self._set_display_mode()
        else:
            current = pygame.display.get_surface()
            self.screen = current if current is not None else screen
            self._last_display_size = self.screen.get_size()
            if not self.fullscreen:
                self.window_size = self._last_display_size

        pygame.mouse.set_visible(False)
        pygame.event.set_blocked((
            pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN,
            pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL,
        ))
        pygame.display.set_caption(
            "Everwild — Изометрический прототип"
            if getattr(self, "isometric", False) else "Everwild — Pixel Client"
        )
        self.resize_viewport(*self.screen.get_size())

    def handle_event(self, event):
        """Dispatch one event while the main application loop is in game mode."""
        if event.type == pygame.QUIT:
            self.closed = True
        elif event.type in DISPLAY_RESIZE_EVENTS:
            self._sync_display_size()
        elif event.type == pygame.TEXTINPUT and self.chat is not None:
            remaining = max(0, 200 - len(self.chat))
            self.chat += event.text[:remaining]
        elif event.type == pygame.KEYDOWN:
            self.handle_key(event)
        elif event.type == pygame.KEYUP:
            self.handle_key_up(event)
        elif event.type == pygame.WINDOWFOCUSLOST:
            self.clear_held_movement()
            self.cancel_auto_attack()

    def update(self):
        """Advance client-side input repetition and visual combat behavior."""
        self.update_held_movement()
        self.update_auto_attack()

    def run(self):
        """Run the game directly, creating a display only when none is supplied."""
        pygame.init()
        try:
            self.initialize()
            clock = pygame.time.Clock()
            while not self.closed:
                self.pump()
                if self.closed:
                    break
                for event in pygame.event.get():
                    self.handle_event(event)
                if self.closed:
                    break
                self.update()
                self.draw()
                pygame.display.flip()
                clock.tick(60)
        finally:
            self.net.close()
            pygame.quit()


def generate_random_player_name() -> str:
    """Create a readable, unlikely-to-collide nickname within the server limit."""
    prefix = secrets.choice(PLAYER_NAME_PREFIXES)
    suffix = secrets.randbelow(9000) + 1000
    return f"{prefix}-{suffix}"[:MAX_PLAYER_NAME]


def resolve_player_name(value: str | None) -> str:
    """Normalize a user nickname or generate one when the field is left blank."""
    name = "".join(
        character for character in str(value or "").strip()
        if character.isprintable()
    )[:MAX_PLAYER_NAME]
    return name or generate_random_player_name()


class MainMenu:
    """Keyboard-driven start screen shown before any server connection is opened."""

    OPTIONS = ("Начать игру", "Выход")

    def __init__(self, host: str, port: int, *, name: str | None = None,
                 fullscreen: bool = False, isometric: bool = False,
                 storybook: bool = False):
        self.host = str(host)
        self.port = int(port)
        self.name = "".join(
            character for character in str(name or "")
            if character.isprintable()
        )[:MAX_PLAYER_NAME]
        self.fullscreen = bool(fullscreen)
        self.isometric = bool(isometric)
        self.storybook = bool(storybook)
        self.selected = 0
        self.screen = None
        self.title_font = None
        self.body_font = None
        self.small_font = None

    def initialize(self):
        """Create the application's display once and prepare the menu fonts."""
        flags = pygame.FULLSCREEN if self.fullscreen else pygame.RESIZABLE
        self.screen = pygame.display.set_mode(
            (0, 0) if self.fullscreen else (1280, 820), flags,
        )
        pygame.display.set_caption("Everwild")
        pygame.mouse.set_visible(False)
        self.title_font = pygame.font.Font(None, 56)
        self.body_font = pygame.font.Font(None, 28)
        self.small_font = pygame.font.Font(None, 19)
        return self.screen

    def handle_event(self, event):
        """Handle nickname entry and keyboard navigation in the start menu."""
        if event.type == pygame.QUIT:
            return "exit"
        if event.type == pygame.TEXTINPUT:
            addition = "".join(
                character for character in event.text
                if character.isprintable()
            )
            self.name = (self.name + addition)[:MAX_PLAYER_NAME]
            return None
        if event.type != pygame.KEYDOWN:
            return None

        key, _char = normalize_pygame_event(event)
        if key == pygame.K_ESCAPE:
            return "exit"
        if key == pygame.K_UP:
            self.selected = (self.selected - 1) % len(self.OPTIONS)
        elif key == pygame.K_DOWN:
            self.selected = (self.selected + 1) % len(self.OPTIONS)
        elif key == pygame.K_BACKSPACE:
            self.name = self.name[:-1]
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            return "start" if self.selected == 0 else "exit"
        return None

    def _draw_frame(self, surface):
        """Draw the shared forest background and parchment panel."""
        width, height = surface.get_size()
        surface.fill((25, 37, 32))

        pygame.draw.rect(surface, (30, 48, 39), (0, int(height * 0.72), width, height))
        for index, x in enumerate(range(-28, width + 50, 92)):
            base_y = height - 8
            tree_h = 74 + (index % 3) * 18
            tree_w = 42 + (index % 2) * 12
            pygame.draw.polygon(
                surface, (20, 43, 34),
                [(x, base_y), (x + tree_w // 2, base_y - tree_h),
                 (x + tree_w, base_y)],
            )
            pygame.draw.rect(
                surface, (20, 43, 34),
                (x + tree_w // 2 - 4, base_y - 10, 8, 14),
            )

        panel_width = max(1, min(640, width - 32))
        panel_height = max(1, min(580, height - 32))
        panel = pygame.Rect(
            (width - panel_width) // 2,
            (height - panel_height) // 2,
            panel_width, panel_height,
        )
        pygame.draw.rect(surface, (13, 23, 19), panel.move(6, 7), border_radius=18)
        pygame.draw.rect(surface, (57, 49, 37), panel, border_radius=16)
        pygame.draw.rect(surface, (177, 138, 79), panel, 3, border_radius=16)
        inner = panel.inflate(-12, -12)
        if inner.width > 0 and inner.height > 0:
            pygame.draw.rect(surface, (103, 81, 52), inner, 1, border_radius=12)
        return panel

    def _sync_display_surface(self):
        """Use the display Surface already resized by Pygame 2."""
        surface = pygame.display.get_surface()
        if surface is not None:
            self.screen = surface

    def draw(self, surface):
        """Draw the start menu."""
        width, height = surface.get_size()
        panel = self._draw_frame(surface)
        center_x = panel.centerx
        title = self.title_font.render("EVERWILD", True, (244, 204, 125))
        surface.blit(title, title.get_rect(center=(center_x, panel.y + int(panel.height * 0.12))))
        subtitle = self.body_font.render(
            "Путешествие начинается здесь", True, (202, 190, 160),
        )
        surface.blit(
            subtitle,
            subtitle.get_rect(center=(center_x, panel.y + int(panel.height * 0.24))),
        )

        label_y = panel.y + int(panel.height * 0.28)
        label = self.body_font.render("Имя персонажа", True, (243, 226, 192))
        surface.blit(label, (panel.x + 42, label_y))

        field = pygame.Rect(
            panel.x + 36, panel.y + int(panel.height * 0.36),
            max(1, panel.width - 72), 42,
        )
        pygame.draw.rect(surface, (29, 35, 29), field, border_radius=7)
        pygame.draw.rect(surface, (193, 153, 91), field, 2, border_radius=7)
        visible_name = self.name or "Оставь пустым — имя будет случайным"
        name_color = (247, 235, 206) if self.name else (152, 147, 126)
        visible_name = fit_text(self.body_font, visible_name, max(0, field.width - 28))
        name_surface = self.body_font.render(visible_name, True, name_color)
        surface.blit(name_surface, (field.x + 12, field.y + 10))
        caret_x = field.x + 12 + name_surface.get_width() + 2
        if caret_x < field.right - 10:
            pygame.draw.line(
                surface, (247, 235, 206),
                (caret_x, field.y + 9), (caret_x, field.bottom - 9), 2,
            )

        hint = self.small_font.render(
            "Поле необязательно · максимум 20 символов", True, (185, 174, 145),
        )
        surface.blit(
            hint,
            hint.get_rect(center=(center_x, panel.y + int(panel.height * 0.50))),
        )

        button_width = max(1, min(360, panel.width - 72))
        button_height = max(30, min(44, panel.height // 10))
        button_gap = max(5, panel.height // 80)
        button_x = center_x - button_width // 2
        first_button_y = panel.y + int(panel.height * 0.535)
        for index, option in enumerate(self.OPTIONS):
            button_y = first_button_y + index * (button_height + button_gap)
            button = pygame.Rect(button_x, button_y, button_width, button_height)
            selected = index == self.selected
            color = (119, 84, 43) if selected else (77, 65, 48)
            pygame.draw.rect(surface, (33, 29, 23), button.move(0, 3), border_radius=8)
            pygame.draw.rect(surface, color, button, border_radius=8)
            pygame.draw.rect(
                surface, (226, 177, 91) if selected else (133, 104, 66),
                button, 2 if selected else 1, border_radius=8,
            )
            option_surface = self.body_font.render(option, True, (255, 240, 204))
            surface.blit(option_surface, option_surface.get_rect(center=button.center))

        server_label = fit_text(
            self.small_font, f"Сервер: {self.host}:{self.port}",
            max(0, panel.width - 32),
        )
        server_text = self.small_font.render(
            server_label, True, (174, 165, 140),
        )
        surface.blit(
            server_text,
            server_text.get_rect(center=(center_x, panel.bottom - 32)),
        )
        controls_label = fit_text(
            self.small_font, "↑/↓ — выбор   Enter — подтвердить   Esc — выход",
            max(0, panel.width - 32),
        )
        controls = self.small_font.render(
            controls_label, True, (174, 165, 140),
        )
        surface.blit(
            controls,
            controls.get_rect(center=(center_x, min(height - 8, panel.bottom - 9))),
        )




def run_client(host: str, port: int, *, name: str | None = None,
               fullscreen: bool = False, isometric: bool = False,
               storybook: bool = False):
    """Run the start menu and game in one window and one shared event loop."""
    pygame.init()
    menu = MainMenu(
        host, port, name=name, fullscreen=fullscreen, isometric=isometric,
        storybook=storybook,
    )
    game = None
    running = True
    try:
        menu.initialize()
        clock = pygame.time.Clock()
        pygame.key.start_text_input()

        while running and (game is None or not game.closed):
            events = pygame.event.get()

            if game is None:
                for event in events:
                    if event.type in DISPLAY_RESIZE_EVENTS:
                        menu._sync_display_surface()
                    action = menu.handle_event(event)
                    if action == "start":
                        pygame.key.stop_text_input()
                        game_options = {"fullscreen": fullscreen}
                        if isometric:
                            game_options["isometric"] = True
                        if storybook:
                            game_options["storybook"] = True
                        game = PixelGame(
                            host, port, resolve_player_name(menu.name),
                            **game_options,
                        )
                        display = pygame.display.get_surface()
                        game.initialize(
                            screen=display if display is not None else menu.screen,
                        )
                        break
                    if action == "exit":
                        running = False
                        break

                if game is None:
                    if running:
                        menu.draw(menu.screen)
                else:
                    # The event that starts the game belongs to the menu.
                    # Continue rendering the game in this same application frame.
                    game.pump()
                    if not game.closed:
                        game.update()
                        game.draw()
            else:
                game.pump()
                if game.closed:
                    break
                for event in events:
                    game.handle_event(event)
                if not game.closed:
                    game.update()
                    game.draw()

            if running and (game is None or not game.closed):
                pygame.display.flip()
                clock.tick(60)
    finally:
        try:
            pygame.key.stop_text_input()
        except pygame.error:
            pass
        if game is not None:
            game.net.close()
        pygame.quit()

def build_argument_parser():
    """Build CLI options; windowed mode is the safe default for tiling WMs."""
    parser = argparse.ArgumentParser(description="Everwild Pygame pixel client")
    parser.add_argument("host", nargs="?", default="127.0.0.1")
    parser.add_argument("port", nargs="?", type=int, default=7777)
    parser.add_argument(
        "--name", default=None,
        help="Заранее заполнить имя в главном меню; можно оставить пустым",
    )
    projection = parser.add_mutually_exclusive_group()
    projection.add_argument(
        "--isometric", action="store_true",
        help="Включить экспериментальную изометрическую проекцию карты",
    )
    projection.add_argument(
        "--storybook", action="store_true",
        help="Включить экспериментальный рисованный стиль мира",
    )
    display_mode = parser.add_mutually_exclusive_group()
    display_mode.add_argument(
        "--windowed", dest="fullscreen", action="store_false",
        help="Запустить в оконном режиме (режим по умолчанию)",
    )
    display_mode.add_argument(
        "--fullscreen", dest="fullscreen", action="store_true",
        help="Запустить главное меню и игру на весь экран",
    )
    parser.set_defaults(fullscreen=False)
    return parser


def main(argv=None):
    args = build_argument_parser().parse_args(argv)

    # The menu does not open a network session. Selecting "Начать игру"
    # switches the UI state inside the same window and event loop.
    try:
        run_client(
            args.host, args.port, name=args.name,
            fullscreen=args.fullscreen, isometric=args.isometric,
            storybook=args.storybook,
        )
    except OSError as exc:
        sys.exit(f"Не удалось подключиться к {args.host}:{args.port}: {exc}")


if __name__ == "__main__":
    main()
