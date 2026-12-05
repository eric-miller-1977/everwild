"""Network adapter for the original game's renderer.

This module deliberately reuses game/render.py, game/theme.py and game/ui.py.
Only the visibility calculation differs: a multiplayer client must draw the
server-authoritative visible/remembered cells rather than recomputing fog locally.
"""
from __future__ import annotations

import curses
from types import SimpleNamespace

import render as game_render
from config import GRASS
from data import ITEMS
from inventory import Inventory
from logic import aim_preview, auto_aim_angle, is_ranged, reach_ring
from theme import Palette


class _LevelView(SimpleNamespace):
    """Small read-only-ish object exposing the attributes expected by render.py."""


class _PlayerView(SimpleNamespace):
    """Player snapshot shaped like the original game's Player object."""


def _inventory_from_wire(stacks):
    counts = {}
    for row in stacks or []:
        if isinstance(row, (list, tuple)) and len(row) == 2:
            item_id, amount = row
            if (isinstance(item_id, str) and item_id in ITEMS
                    and type(amount) is int):
                counts[item_id] = max(0, amount)
    return Inventory(counts)


def build_render_state(packet: dict, log_lines: list[str]):
    """Convert a server `state` packet to the shape expected by original UI."""
    level_data = packet['level']
    view_data = packet['view']
    me = packet['me']
    width = max(1, int(level_data['w']))
    height = max(1, int(level_data['h']))

    # Unsent cells are placeholders only. The visibility/seen sets below ensure
    # that unknown placeholders are never rendered or exposed to the player.
    grid = [[GRASS for _ in range(width)] for _ in range(height)]
    visible = set()
    seen = set()
    x0, y0 = int(view_data['x0']), int(view_data['y0'])
    for row_index, row in enumerate(view_data.get('rows', [])):
        wy = y0 + row_index
        if not (0 <= wy < height):
            continue
        for col_index, ch in enumerate(row):
            wx = x0 + col_index
            if not (0 <= wx < width) or ch == ' ':
                continue
            if 'a' <= ch <= 'z':
                tile_id = ord(ch) - ord('a')
                visible.add((wx, wy))
                seen.add((wx, wy))
            elif 'A' <= ch <= 'Z':
                tile_id = ord(ch) - ord('A')
                seen.add((wx, wy))
            else:
                continue
            grid[wy][wx] = tile_id

    inventory = _inventory_from_wire(me.get('inventory', []))
    quest = me.get('quest')
    player = _PlayerView(
        x=int(me['x']), y=int(me['y']),
        name=me.get('name', 'Игрок'),
        hp=int(me.get('hp', 0)), maxhp=int(me.get('maxhp', 1)),
        level=int(me.get('level', 1)), xp=int(me.get('xp', 0)),
        skill_points=int(me.get('skill_points', 0)),
        skills=dict(me.get('skills') or {}),
        gold=int(me.get('gold', 0)), kills=int(me.get('kills', 0)),
        weapon=int(me.get('weapon_bonus', 0)),
        armor=int(me.get('armor_bonus', 0)),
        equipped_weapon=me.get('weapon'), equipped_tool=me.get('tool'),
        selected_crop=me.get('crop', 'wheat'),
        watering_can_uses=int(me.get('water', 0)),
        inventory=inventory,
        potions=inventory.count('potion'), meat=inventory.count('meat'),
        quest=quest.get('id') if isinstance(quest, dict) else None,
        quest_progress=int(quest.get('progress', 0)) if isinstance(quest, dict) else 0,
        quests_done=set(me.get('quests_done') or []),
    )

    crops = {}
    for crop in packet.get('crops', []):
        x, y = int(crop['x']), int(crop['y'])
        if 0 <= x < width and 0 <= y < height:
            crops[(x, y)] = {
                'crop_id': crop.get('crop', 'wheat'),
                'growth': crop.get('growth', 0),
                'grow_ticks_override': crop.get('limit'),
            }

    entities = []
    for entity in packet.get('entities', []):
        entities.append(SimpleNamespace(
            x=int(entity['x']), y=int(entity['y']),
            char=entity.get('ch', '?'), name=entity.get('name', 'Существо'),
            hp=int(entity.get('hp', 0)), maxhp=int(entity.get('maxhp', 1)),
            kind=entity.get('kind', 'peaceful'),
            attitude=entity.get('att', 'neutral'),
            elder=bool(entity.get('elder', False)),
            caravan_active=bool(entity.get('caravan_active', False)),
            profession=entity.get('job'),
        ))

    # The original UI's place_name() checks the player's biome and village area.
    # Only the biome at the player's position is needed by that function.
    biome = int(level_data.get('biome', 0))
    biomes = [[biome for _ in range(width)] for _ in range(height)]
    villages = [tuple(int(v) for v in row)
                for row in level_data.get('villages', []) if len(row) == 6]

    rows = view_data.get('rows', [])
    view_width = max((len(row) for row in rows), default=0)
    view_height = len(rows)

    level = _LevelView(
        name=level_data.get('name', 'Мир'),
        depth=int(level_data.get('depth', 0)),
        is_dungeon=bool(level_data.get('dungeon', False)),
        w=width, h=height, grid=grid,
        view_radius=int(level_data.get('view_radius', 22)),
        biomes=biomes, villages=villages,
        crops=crops, entities=entities, seen=seen,
        structures=list(level_data.get('structures') or []),
        network_visible=visible,
        network_view_width=view_width,
        network_view_height=view_height,
    )

    day = packet.get('day') or {}
    state = {
        'player': player,
        'current': level,
        'world': level,
        'clock': int(packet.get('tick', 0)),
        'day_number': int(day.get('number', 1)),
        'day_tick': int(day.get('tick', 0)),
        'day_phase': day.get('phase', 'day'),
        'paused': False,
        'combat_turn': 0,
        'log': list(log_lines[-80:]),
        '_remote_players': packet.get('players', []),
    }
    return state


def draw_network_frame(
    scr, state: dict, palette: Palette, overlay=None, *, refresh=True,
):
    """Draw with the original renderer, using visibility supplied by the server."""
    if overlay is None:
        overlay = game_render.Overlay()
    maxy, maxx = scr.getmaxyx()
    level, player = state['current'], state['player']

    # Keep the shared map rendering, using the compact HUD layout from render.py.
    tick = state.get('clock', 0)
    visible = level.network_visible
    vw = min(
        (maxx - 1) // game_render.CELL_W,
        level.w,
        getattr(level, 'network_view_width', level.w),
    )
    # Reserve three rows for the event journal and one for the HUD.
    vh = min(
        max(1, maxy - 6), level.h,
        getattr(level, 'network_view_height', level.h),
    )
    camx = max(0, min(player.x - vw // 2, level.w - vw))
    camy = max(0, min(player.y - vh // 2, level.h - vh))

    scr.erase()
    tint = (game_render.phase_tint(state.get('day_phase', 'day'))
            if not level.is_dungeon else 'bright')
    ambient_attr = curses.A_DIM if tint in ('dim', 'dark') else 0
    game_render._draw_map(scr, level, player, visible, camx, camy, vw, vh,
                          palette, overlay, tint, y_offset=1, tick=tick)
    game_render._draw_entities(scr, level, player, visible, camx, camy,
                               vw, vh, palette, overlay, ambient_attr,
                               y_offset=1)

    # The original single-player renderer had no remote players. Draw them with
    # its player glyph so the added multiplayer layer remains visually coherent.
    for other in state.get('_remote_players', []):
        ox, oy = int(other.get('x', -1)), int(other.get('y', -1))
        if camx <= ox < camx + vw and camy <= oy < camy + vh and (ox, oy) in visible:
            glyph = game_render.EMOJI_DEAD if int(other.get('hp', 1)) <= 0 else game_render.EMOJI_PLAYER
            attr = palette.player_attr(int(other.get('hp', 1)) <= 0)
            game_render.put(scr, oy - camy + 1, (ox - camx) * game_render.CELL_W,
                            glyph, attr | curses.A_DIM)

    if game_render.EMOJI_ENTITIES:
        player_glyph = (game_render.EMOJI_DEAD if player.hp <= 0
                        else game_render.EMOJI_PLAYER)
    else:
        player_glyph = game_render.wide('@')
    game_render.put(scr, player.y - camy + 1, (player.x - camx) * game_render.CELL_W,
                    player_glyph, palette.player_attr(player.hp <= 0))

    game_render._draw_time(scr, state, palette)
    # Keep recent combat, reward, chat and error messages visible above the HUD.
    log_lines = state.get('log', [])[-3:]
    for index, line in enumerate(log_lines):
        game_render.put(scr, max(1, maxy - 5 + index), 0, str(line), curses.A_DIM)
    game_render._draw_hud(scr, state, palette)
    if refresh:
        scr.refresh()


def make_overlay(state: dict, *, aim_angle=None, show_range=True,
                 tool_mode=False, farm_mode=False, fertilize_mode=False):
    """Build the same targeting/tool overlays as the original single-player UI."""
    player = state['player']
    if player.hp <= 0:
        aim_angle = None
        tool_mode = farm_mode = fertilize_mode = False
    aiming = aim_angle is not None
    overlay = game_render.Overlay(
        aim_angle=aim_angle,
        aim_ranged=aiming and is_ranged(player),
        tool_mode=tool_mode, farm_mode=farm_mode,
        fertilize_mode=fertilize_mode,
    )
    if aiming:
        overlay.aim_cells, overlay.aim_target = aim_preview(state, aim_angle)
    # Network sessions do not expose the single-player combat mode. The
    # explicit show_range toggle is authoritative for the client overlay.
    if show_range and player.hp > 0 and (not aiming or is_ranged(player)):
        overlay.ring = reach_ring(state)
    return overlay
