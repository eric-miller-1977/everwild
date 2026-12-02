"""Отрисовка карты, существ и строки состояния (curses)."""
import math
import curses

from config import (DOOR, FARMLAND, FENCE_GATE, GRASS, STAIRS_DOWN,
                    STAIRS_UP, TREE, WATER)
from data import CROPS, ITEMS, QUESTS, TYPES
from mechanics import compute_visible
from theme import (GLYPH_CLASSIC, GLYPH_PIXEL, LIGHT_FAR, LIGHT_MEMORY,
                   LIGHT_MID, LIGHT_NEAR, MID_FRAC, MID_FRAC_DUNGEON,
                   NEAR_FRAC, NEAR_FRAC_DUNGEON, Palette)
from ui import draw_corner_panels, put
from village_sim import clock_text, phase_label, phase_tint

CELL_W = 2
EMOJI_TILES = False
EMOJI_ENTITIES = True
SHOW_ENEMY_HP = True
WATER_ANIM = True
GRASS_TEXTURE = True
RING_GLYPH = '•'
RING_KEEP_GLYPH = (DOOR, STAIRS_DOWN, STAIRS_UP, FENCE_GATE)
WIDE_EMOJI = {TREE: '🌲', DOOR: '🚪', STAIRS_DOWN: '⏬', STAIRS_UP: '⏫'}
EMOJI_ENTITY = {
    'r': '🐀', 'g': '👺', 'b': '🦹', 'w': '🐺', 'v': '🧑',
    'f': '👨', 'c': '🐄', 'o': '🐑', 'h': '🐔', 'G': '👹', 'C': '📦',
    'k': '🐇', 'd': '🦌', 'e': '🦊', 'p': '🐗', 'z': '🐻', 's': '🐍',
}
EMOJI_ELDER = '🧙'
EMOJI_PLAYER = '🤺'
EMOJI_DEAD = '💀'
_EIGHTHS = (' ', '▏', '▎', '▍', '▌', '▋', '▊', '▉')
_tick = 0


def wide(ch):
    """Один символ → ровно CELL_W колонок."""
    return ch.ljust(CELL_W)


def tile_glyph(pal, t, x, y):
    if EMOJI_TILES and t in WIDE_EMOJI:
        return WIDE_EMOJI[t]
    table = GLYPH_PIXEL if pal.mode == 'pixel' else GLYPH_CLASSIC
    g = table.get(t, '  ')
    if t == WATER and WATER_ANIM:
        g = '≈≈' if (x + y + _tick) % 2 else '~~'
    elif t == GRASS and GRASS_TEXTURE and pal.mode == 'pixel':
        if (x * 7 + y * 13) % 11 == 0:
            g = ', '
    return g


def light_level(dx, dy, radius, dungeon):
    """Уровень освещённости клетки по расстоянию до игрока."""
    near, mid = ((NEAR_FRAC_DUNGEON, MID_FRAC_DUNGEON) if dungeon
                 else (NEAR_FRAC, MID_FRAC))
    d = math.hypot(dx, dy)
    if d <= radius * near:
        return LIGHT_NEAR
    if d <= radius * mid:
        return LIGHT_MID
    return LIGHT_FAR


def mini_bar(ratio, width=CELL_W):
    """Короткая полоска HP из восьмых долей блока."""
    ratio = max(0.0, min(1.0, ratio))
    total = int(round(ratio * width * 8))
    full, rem = divmod(total, 8)
    s = '█' * full
    if rem and full < width:
        s += _EIGHTHS[rem]
    return s.ljust(width, '░')


class Overlay:
    """Что подсвечивать поверх карты: радиус, прицел или выбор инструмента."""
    def __init__(self, ring=(), aim_cells=(), aim_angle=None,
                 aim_target=None, aim_ranged=False, tool_mode=False,
                 farm_mode=False, fertilize_mode=False):
        self.ring = set(ring)
        self.aim_cells = set(aim_cells)
        self.aim_angle = aim_angle
        self.aim_target = aim_target
        self.aim_ranged = aim_ranged
        self.tool_mode = tool_mode
        self.farm_mode = farm_mode
        self.fertilize_mode = fertilize_mode


def crop_glyph(value):
    """Символ посева по типу культуры и стадии роста."""
    if isinstance(value, dict):
        crop_id = value.get('crop_id', 'wheat')
        growth = value.get('growth', 0)
        grow_ticks = value.get('grow_ticks_override', CROPS.get(crop_id, CROPS['wheat'])['grow_ticks'])
    else:  # совместимость со старым форматом роста пшеницы
        crop_id, growth = 'wheat', value
        grow_ticks = CROPS['wheat']['grow_ticks']
    cfg = CROPS.get(crop_id, CROPS['wheat'])
    if growth >= grow_ticks:
        return cfg['mature_glyph']
    if growth >= grow_ticks // 2:
        return '🌿'
    return '🌱'


def _draw_map(scr, lvl, player, visible, camx, camy, vw, vh, pal, ov, ambient_tint='bright'):
    grid = lvl.grid
    radius = lvl.view_radius
    dungeon = lvl.is_dungeon
    for sy in range(vh):
        wy = camy + sy
        row = grid[wy]
        for sx in range(vw):
            wx = camx + sx
            pos = (wx, wy)
            t = row[wx]
            px = sx * CELL_W
            if pos in visible:
                light = light_level(wx - player.x, wy - player.y, radius, dungeon)
                if ambient_tint == 'dark':
                    light = min(LIGHT_MEMORY, light + 1)
                elif ambient_tint == 'dim' and light >= LIGHT_FAR:
                    light = LIGHT_MEMORY
                base = tile_glyph(pal, t, wx, wy)
                if pos in lvl.crops:
                    base = crop_glyph(lvl.crops[pos])
                if pos in ov.aim_cells:
                    glyph = wide('*') if ov.aim_ranged else base
                    put(scr, sy, px, glyph, pal.aim_attr(t, light))
                elif pos in ov.ring:
                    glyph = base if t in RING_KEEP_GLYPH else wide(RING_GLYPH)
                    put(scr, sy, px, glyph, pal.ring_attr(t, light))
                else:
                    put(scr, sy, px, base, pal.tile_attr(t, light))
            elif pos in lvl.seen:
                memory_glyph = tile_glyph(pal, t, wx, wy)
                if pos in lvl.crops:
                    memory_glyph = crop_glyph(lvl.crops[pos])
                put(scr, sy, px, memory_glyph, pal.tile_attr(t, LIGHT_MEMORY))


def _entity_glyph(e):
    # Во время междеревенского рейса торговец визуально становится караваном.
    if getattr(e, 'caravan_active', False):
        return '🐎' if EMOJI_ENTITIES else wide('C')
    if not EMOJI_ENTITIES:
        return wide(e.char)
    if e.elder:
        return EMOJI_ELDER
    return EMOJI_ENTITY.get(e.char) or wide(e.char)


def _draw_entities(scr, lvl, player, visible, camx, camy, vw, vh, pal, ov, ambient_attr=0):
    occupied = {(e.x, e.y) for e in lvl.entities}
    for e in lvl.entities:
        if (e.x, e.y) not in visible:
            continue
        sx, sy = e.x - camx, e.y - camy
        if not (0 <= sx < vw and 0 <= sy < vh):
            continue
        if e is ov.aim_target:
            attr = pal.aim_target_attr()
        elif (e.x, e.y) in ov.aim_cells:
            attr = pal.entity_attr(e.char, e.elder, e.attitude) | curses.A_REVERSE
        else:
            attr = pal.entity_attr(e.char, e.elder, e.attitude) | ambient_attr
        put(scr, sy, sx * CELL_W, _entity_glyph(e), attr)

        if not SHOW_ENEMY_HP or e.kind == 'chest' or sy <= 0:
            continue
        boss = TYPES.get(e.char, {}).get('boss', False)
        if e.hp >= e.maxhp and not boss:
            continue
        above = (e.x, e.y - 1)
        if above in occupied or above == (player.x, player.y) or above not in visible:
            continue
        ratio = max(0, e.hp) / max(1, e.maxhp)
        put(scr, sy - 1, sx * CELL_W, mini_bar(ratio), pal.map_bar_attr(ratio))


def _log_attr(line, pal):
    if line.startswith('[БОЙ]'):
        return pal.R | curses.A_BOLD
    if 'тебя: -' in line or 'погибаешь' in line:
        return pal.R | curses.A_BOLD
    if 'Новый уровень' in line or 'победил' in line or 'КОРОЛЬ' in line:
        return pal.C | curses.A_BOLD
    if line.startswith('Добыча') or 'сундук' in line or 'Ты крепнешь' in line:
        return pal.G
    if line.startswith('Ты бьёшь') or 'оглушён' in line:
        return pal.Y
    if 'Задание' in line or 'задание' in line:
        return pal.C
    if any(word in line for word in ('киркой', 'срубаешь дерево', 'перекапываешь', 'посадил', 'урожай собран', 'созрела', 'поливаешь', 'удобрил', 'накормлено', 'продукция готова', 'получено:')):
        return pal.G | curses.A_BOLD
    return pal.WH


def _draw_status(scr, state, y, pal, ov):
    player = state['player']
    _maxy, maxx = scr.getmaxyx()
    combat = state.get('mode') == 'combat'

    if player.hp <= 0:
        chip, chip_attr = ' ПОГИБ ', pal.R | curses.A_BOLD | curses.A_REVERSE
    elif combat:
        chip = f' БОЙ · ход {state.get("combat_turn", 0)} · время стоит '
        chip_attr = pal.R | curses.A_BOLD | curses.A_REVERSE
    elif state.get('paused'):
        chip = f' ПАУЗА · ДЕНЬ {state.get("day_number", 1)} · {clock_text(state)} '
        chip_attr = pal.Y | curses.A_BOLD | curses.A_REVERSE
    else:
        phase = state.get('day_phase', 'day')
        phase_attr = {
            'dawn': pal.Y, 'day': pal.G,
            'evening': pal.Y, 'night': pal.B,
        }.get(phase, pal.G)
        chip = (f' ДЕНЬ {state.get("day_number", 1)} · '
                f'{clock_text(state)} · {phase_label(state).upper()} ')
        chip_attr = phase_attr | curses.A_BOLD

    room = max(0, maxx - len(chip) - 2)
    if ov.tool_mode:
        tool_name = ITEMS.get(player.equipped_tool, {}).get('name', 'Инструмент')
        left = f'{tool_name}: выбери направление (стрелки/wasd, Esc — отмена)'
        left_attr = pal.Y | curses.A_BOLD
    elif ov.farm_mode:
        crop_id = getattr(player, 'selected_crop', 'wheat')
        crop_name = CROPS.get(crop_id, CROPS['wheat'])['name']
        left = f'{crop_name}: выбери грядку для посадки или сбора (Esc — отмена)'
        left_attr = pal.G | curses.A_BOLD
    elif ov.fertilize_mode:
        left = 'Удобрение: выбери засеянную грядку (Esc — отмена)'
        left_attr = pal.Y | curses.A_BOLD
    elif ov.aim_angle is not None:
        what = 'цель есть' if ov.aim_target else 'цели нет'
        left = (f'Прицел {int(ov.aim_angle)}° ({what}): '
                f'←/→ или a/d — вращать, Enter/f — удар, Esc — отмена')
        left_attr = pal.Y | curses.A_BOLD
    elif player.quest:
        q = QUESTS[player.quest]
        prog = min(player.quest_progress, q['target'])
        left = f'Задание: {q["text"]} [{prog}/{q["target"]}]'
        left_attr = pal.C
    elif combat:
        left = 'Схватка: время стоит, каждый твой шаг — ход.'
        left_attr = pal.WH | curses.A_DIM
    else:
        left = 't — взаимодействие, Shift+направление — атака; WASD — ход.'
        left_attr = pal.WH | curses.A_DIM

    put(scr, y, 0, left[:room], left_attr)
    put(scr, y, max(0, maxx - len(chip) - 1), chip, chip_attr)
    for i, line in enumerate(state['log'][-2:]):
        put(scr, y + 1 + i, 0, line, _log_attr(line, pal))


def draw_frame(scr, state, pal, overlay):
    """Рисует кадр целиком: карту, существ, панели и журнал."""
    global _tick
    _tick = state.get('clock', 0)
    maxy, maxx = scr.getmaxyx()
    lvl, player = state['current'], state['player']
    visible = compute_visible(lvl.grid, player.x, player.y, lvl.view_radius)
    lvl.seen.update(visible)

    vw = min((maxx - 1) // CELL_W, lvl.w)
    vh = min(maxy - 3, lvl.h)
    camx = max(0, min(player.x - vw // 2, lvl.w - vw))
    camy = max(0, min(player.y - vh // 2, lvl.h - vh))

    scr.erase()
    tint = phase_tint(state.get('day_phase', 'day')) if not lvl.is_dungeon else 'bright'
    ambient_attr = curses.A_DIM if tint in ('dim', 'dark') else 0
    _draw_map(scr, lvl, player, visible, camx, camy, vw, vh,
              pal, overlay, tint)
    _draw_entities(scr, lvl, player, visible, camx, camy, vw, vh,
                   pal, overlay, ambient_attr)

    if EMOJI_ENTITIES:
        pglyph = EMOJI_DEAD if player.hp <= 0 else EMOJI_PLAYER
    else:
        pglyph = wide('@')
    put(scr, player.y - camy, (player.x - camx) * CELL_W, pglyph,
        pal.player_attr(player.hp <= 0))

    draw_corner_panels(scr, state, 0, 0, vw * CELL_W, vh, pal)
    _draw_status(scr, state, maxy - 3, pal, overlay)
    scr.refresh()
