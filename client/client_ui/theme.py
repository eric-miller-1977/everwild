"""Визуальная тема: палитра, фоны тайлов и уровни освещённости.

Режимы: 'pixel' — 256 цветов; 'color' — 8/16 цветов; 'mono' — без цветов.
"""
import curses

from config import (CAVE, DIRT, DOOR, FARMLAND, FLOOR, GRASS, HOUSE, ROAD,
                    ROCK, STAIRS_DOWN, STAIRS_UP, TREE, WATER, FENCE, FENCE_GATE)

VISUAL_MODE = 'auto'  # 'auto' | 'pixel' | 'classic'
LIGHT_NEAR, LIGHT_MID, LIGHT_FAR, LIGHT_MEMORY = range(4)
NEAR_FRAC, MID_FRAC = 0.40, 0.75
NEAR_FRAC_DUNGEON, MID_FRAC_DUNGEON = 0.30, 0.60
ENTITY_BG = 234
PLAYER_BG = 236
PANEL_BG = 234

# Palette and glyphs are intentionally separate: light/color styling is shared
# by render modes, while each mode chooses a different two-column tile glyph.
# The client regression suite checks that all three tables cover the same tiles.
# Тайл -> (фоны по уровням света, цвета символов по уровням света).
_STYLE = {
    GRASS:       ((28, 22, 235, 234), (34, 28, 238, 237)),
    TREE:        ((22, 22, 234, 234), (40, 34, 240, 238)),
    ROCK:        ((240, 238, 236, 234), (243, 241, 239, 238)),
    CAVE:        ((237, 236, 235, 234), (137, 95, 239, 237)),
    WATER:       ((24, 18, 17, 234), (39, 33, 240, 237)),
    HOUSE:       ((94, 94, 235, 234), (130, 94, 238, 238)),
    DOOR:        ((94, 94, 236, 234), (220, 214, 244, 240)),
    ROAD:        ((137, 94, 236, 234), (180, 137, 240, 238)),
    FLOOR:      ((238, 237, 235, 234), (243, 241, 239, 237)),
    STAIRS_DOWN: ((238, 237, 235, 234), (220, 214, 244, 240)),
    STAIRS_UP:   ((238, 237, 235, 234), (220, 214, 244, 240)),
    DIRT:        ((94, 94, 235, 234), (180, 137, 240, 238)),
    FARMLAND:    ((58, 58, 235, 234), (114, 108, 240, 238)),
    FENCE:       ((94, 94, 235, 234), (130, 94, 240, 238)),
    FENCE_GATE:  ((94, 94, 235, 234), (220, 214, 244, 240)),
}

_ENTITY_FG = {
    'r': 220, 'g': 203, 'b': 201, 'w': 255,
    'v': 51, 'f': 45, 'c': 214, 'o': 255,
    'k': 252, 'd': 180, 'e': 208, 'p': 137, 'z': 94, 's': 70,
    'G': 196, 'C': 220,
}

GLYPH_PIXEL = {
    GRASS: '  ', TREE: '▲ ', ROCK: '▓▓', CAVE: '· ', WATER: '~~',
    HOUSE: '██', DOOR: '+ ', ROAD: '░░', FLOOR: '  ',
    STAIRS_DOWN: '> ', STAIRS_UP: '< ', DIRT: '::', FARMLAND: '≡ ',
    FENCE: '╫ ', FENCE_GATE: '╧ ',
}

GLYPH_CLASSIC = {
    GRASS: '. ', TREE: 'TT', ROCK: '##', CAVE: ', ', WATER: '~~',
    HOUSE: '##', DOOR: '+ ', ROAD: '==', FLOOR: '  ',
    STAIRS_DOWN: '> ', STAIRS_UP: '< ', DIRT: '..', FARMLAND: '==',
    FENCE: '||', FENCE_GATE: '++',
}


class Palette:
    """Атрибуты curses для карты, существ и интерфейса."""
    def __init__(self):
        self.mode = 'mono'
        self.default_bg = -1
        self._pairs = {}
        self._pair_limit = 0
        try:
            curses.start_color()
            if curses.has_colors():
                try:
                    curses.use_default_colors()
                except curses.error:
                    self.default_bg = curses.COLOR_BLACK
                self._pair_limit = max(1, curses.COLOR_PAIRS - 1)
                pixel_ok = VISUAL_MODE != 'classic' and curses.COLORS >= 256
                self.mode = 'pixel' if pixel_ok else 'color'
        except curses.error:
            self.mode = 'mono'

        self.WH = self._basic(curses.COLOR_WHITE)
        self.Y = self._basic(curses.COLOR_YELLOW)
        self.R = self._basic(curses.COLOR_RED)
        self.G = self._basic(curses.COLOR_GREEN)
        self.C = self._basic(curses.COLOR_CYAN)
        self.B = self._basic(curses.COLOR_BLUE)
        self.M = self._basic(curses.COLOR_MAGENTA)

        self._classic_tile = {
            GRASS: self.G | curses.A_DIM,
            TREE: self.G | curses.A_BOLD,
            ROCK: self.WH | curses.A_DIM,
            CAVE: self.Y | curses.A_DIM,
            WATER: self.B | curses.A_BOLD,
            HOUSE: self.Y,
            DOOR: self.Y | curses.A_BOLD,
            ROAD: self.Y | curses.A_DIM,
            FLOOR: self.WH | curses.A_DIM,
            STAIRS_DOWN: self.WH | curses.A_BOLD,
            STAIRS_UP: self.WH | curses.A_BOLD,
            DIRT: self.Y | curses.A_DIM,
            FARMLAND: self.G | curses.A_DIM,
            FENCE: self.Y | curses.A_BOLD,
            FENCE_GATE: self.Y | curses.A_BOLD | curses.A_REVERSE,
        }
        self._classic_entity = {
            'r': self.Y | curses.A_BOLD, 'g': self.R | curses.A_BOLD,
            'b': self.M | curses.A_BOLD, 'w': self.WH | curses.A_BOLD,
            'v': self.C | curses.A_BOLD, 'f': self.C,
            'c': self.Y, 'o': self.WH,
            'k': self.WH, 'd': self.Y, 'e': self.Y | curses.A_BOLD,
            'p': self.R, 'z': self.R | curses.A_BOLD, 's': self.G,
            'G': self.R | curses.A_BOLD | curses.A_REVERSE,
            'C': self.Y | curses.A_BOLD,
        }
        self.panel = self._make_panel()

    def pair(self, fg, bg):
        """Лениво создаёт и кэширует цветовую пару."""
        if self.mode == 'mono':
            return 0
        key = (fg, bg)
        attr = self._pairs.get(key)
        if attr is not None:
            return attr
        if len(self._pairs) >= self._pair_limit:
            return 0
        try:
            curses.init_pair(len(self._pairs) + 1, fg, bg)
        except curses.error:
            self._pair_limit = len(self._pairs)
            return 0
        attr = curses.color_pair(len(self._pairs) + 1)
        self._pairs[key] = attr
        return attr

    def _basic(self, color):
        if self.mode == 'mono':
            return 0
        return self.pair(color, self.default_bg)

    def tile_attr(self, tile, light=LIGHT_MID):
        if self.mode == 'pixel':
            bg, fg = _STYLE.get(tile, _STYLE[GRASS])
            return self.pair(fg[light], bg[light])
        if self.mode == 'color':
            base = self._classic_tile.get(tile, self.WH)
            if light == LIGHT_NEAR:
                return base | curses.A_BOLD
            if light in (LIGHT_FAR, LIGHT_MEMORY):
                return base | curses.A_DIM
            return base
        if light == LIGHT_NEAR:
            return curses.A_BOLD
        if light in (LIGHT_FAR, LIGHT_MEMORY):
            return curses.A_DIM
        return 0

    def structure_attr(self, station_id, memory=False):
        """High-contrast marker styling for fixed-width production stations."""
        if self.mode == 'pixel':
            colors = {
                'campfire': (220, 52),
                'workbench': (51, 17),
                'forge': (214, 53),
            }
            fg, bg = colors.get(station_id, (255, 234))
            attr = self.pair(fg, bg) | curses.A_BOLD
        elif self.mode == 'color':
            colors = {
                'campfire': self.R,
                'workbench': self.C,
                'forge': self.Y,
            }
            attr = colors.get(station_id, self.WH) | curses.A_BOLD
        else:
            attr = curses.A_BOLD | curses.A_REVERSE
        return attr | (curses.A_DIM if memory else 0)

    def ring_attr(self, tile, light):
        if self.mode == 'pixel':
            bg = _STYLE.get(tile, _STYLE[GRASS])[0][light]
            return self.pair(51, bg) | curses.A_BOLD
        return self.C | curses.A_BOLD

    def aim_attr(self, tile, light):
        if self.mode == 'pixel':
            return self.pair(232, 45)
        return self.tile_attr(tile, light) | curses.A_REVERSE

    def aim_target_attr(self):
        if self.mode == 'pixel':
            return self.pair(231, 196) | curses.A_BOLD
        return self.R | curses.A_BOLD | curses.A_REVERSE

    def entity_attr(self, char, elder=False, attitude=None):
        """Цвет существа отражает отношение к игроку, а не его вид."""
        relation_fg = {
            'hostile': 196,   # красный
            'neutral': 220,   # жёлтый
            'friendly': 51,   # голубой
            'owned': 40,      # зелёный
        }
        relation_bg = {
            'hostile': 52,
            'neutral': 58,
            'friendly': 17,
            'owned': 22,
        }
        if attitude in relation_fg:
            if self.mode == 'pixel':
                # Цветной фон остаётся заметным и под полноцветным emoji.
                return self.pair(relation_fg[attitude], relation_bg[attitude]) | curses.A_BOLD
            if self.mode == 'color':
                attrs = {
                    'hostile': self.R,
                    'neutral': self.Y,
                    'friendly': self.C,
                    'owned': self.G,
                }
                return attrs[attitude] | curses.A_BOLD
            mono_attrs = {
                'hostile': curses.A_BOLD | curses.A_REVERSE,
                'neutral': curses.A_DIM,
                'friendly': curses.A_BOLD,
                'owned': curses.A_BOLD | curses.A_UNDERLINE,
            }
            return mono_attrs[attitude]

        if self.mode == 'pixel':
            if elder:
                return self.pair(51, 17) | curses.A_BOLD
            if char == 'G':
                return self.pair(231, 52) | curses.A_BOLD
            return self.pair(_ENTITY_FG.get(char, 255), ENTITY_BG) | curses.A_BOLD
        if elder:
            return self.C | curses.A_BOLD
        return self._classic_entity.get(char, self.WH)

    def player_attr(self, dead=False):
        if self.mode == 'pixel':
            return self.pair(196 if dead else 231, PLAYER_BG) | curses.A_BOLD
        return (self.R if dead else self.WH) | curses.A_BOLD

    @staticmethod
    def hp_kind(ratio):
        if ratio <= 0.30:
            return 'bad'
        if ratio <= 0.60:
            return 'warn'
        return 'good'

    def map_bar_attr(self, ratio):
        kind = self.hp_kind(ratio)
        if self.mode == 'pixel':
            fg = {'good': 40, 'warn': 214, 'bad': 196}[kind]
            return self.pair(fg, ENTITY_BG) | curses.A_BOLD
        return {'good': self.G, 'warn': self.Y, 'bad': self.R}[kind] | curses.A_BOLD

    def _make_panel(self):
        if self.mode == 'pixel':
            def mk(fg, extra=0):
                return self.pair(fg, PANEL_BG) | extra
            return {
                'border': mk(240), 'text': mk(250), 'dim': mk(242),
                'title': mk(51, curses.A_BOLD), 'gold': mk(220),
                'good': mk(40, curses.A_BOLD),
                'warn': mk(214, curses.A_BOLD),
                'bad': mk(196, curses.A_BOLD),
            }
        if self.mode == 'color':
            return {
                'border': self.WH | curses.A_DIM, 'text': self.WH,
                'dim': self.WH | curses.A_DIM,
                'title': self.C | curses.A_BOLD, 'gold': self.Y,
                'good': self.G | curses.A_BOLD,
                'warn': self.Y | curses.A_BOLD,
                'bad': self.R | curses.A_BOLD,
            }
        return {
            'border': curses.A_DIM, 'text': 0, 'dim': curses.A_DIM,
            'title': curses.A_BOLD, 'gold': curses.A_BOLD,
            'good': 0, 'warn': curses.A_BOLD, 'bad': curses.A_BOLD,
        }

    @property
    def panel_attrs(self):
        """Совместимость со старым вызовом draw_corner_panels."""
        return self.WH, self.Y, self.R, self.G
