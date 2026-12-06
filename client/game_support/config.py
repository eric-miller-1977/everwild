"""Конфигурация, тайлы, типы существ и квесты."""
import locale
import random


def setup_locale():
    try:
        locale.setlocale(locale.LC_ALL, '')
    except locale.Error:
        pass
    encoding = locale.getpreferredencoding(False).replace('_', '-').lower()
    if encoding not in ('utf-8', 'utf8'):
        for candidate in ('C.UTF-8', 'C.utf8'):
            try:
                locale.setlocale(locale.LC_CTYPE, candidate)
                break
            except locale.Error:
                continue


WORLD_W, WORLD_H = 240, 120
DUNGEON_W, DUNGEON_H = 70, 40
DUNGEON_DEPTH = 3
SIGHT = 8
VIEW_WORLD = 22
VIEW_DUNGEON = 12
RNG = random.Random()

# Тайлы поверхности и подземелий. DIRT и FARMLAND — новые тайлы инструментов.
(GRASS, TREE, ROCK, CAVE, WATER, HOUSE, DOOR, ROAD, FLOOR,
 STAIRS_DOWN, STAIRS_UP, DIRT, FARMLAND, FENCE, FENCE_GATE) = range(15)
WALKABLE = {GRASS, CAVE, DOOR, ROAD, FLOOR, STAIRS_DOWN, STAIRS_UP,
            DIRT, FARMLAND, FENCE_GATE}
OPAQUE = {TREE, ROCK, HOUSE}
GLYPH = {
    GRASS: '.', TREE: 'T', ROCK: '#', CAVE: ',', WATER: '~',
    HOUSE: '#', DOOR: '+', ROAD: '=', FLOOR: ' ',
    STAIRS_DOWN: '>', STAIRS_UP: '<', DIRT: ':', FARMLAND: '=', FENCE: '╫', FENCE_GATE: '╧',
}

FIELD, FOREST, MOUNTAIN = range(3)
BIOME_NAME = ('Поля', 'Лес', 'Горы')
