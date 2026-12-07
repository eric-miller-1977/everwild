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


WORLD_W, WORLD_H = 240, 240
DUNGEON_W, DUNGEON_H = 75, 75
DUNGEON_DEPTH = 3
SIGHT = 8
VIEW_WORLD = 22
VIEW_DUNGEON = 12
RNG = random.Random()

# Начальная локация новых персонажей: heartlands, capital, frostlands, desert или swamp.
START_REGION = "capital"

# Тайлы поверхности и подземелий. DIRT и FARMLAND — новые тайлы инструментов.
(GRASS, TREE, ROCK, CAVE, WATER, HOUSE, DOOR, ROAD, FLOOR,
 STAIRS_DOWN, STAIRS_UP, DIRT, FARMLAND, FENCE, FENCE_GATE,
 REGION_GATE, SNOW, SNOW_TREE, ICE, SAND, DUNE, DESERT_ROCK, MUD,
 SWAMP_WATER, REEDS, SWAMP_TREE) = range(26)
LOW_OBJECT = 26
FURNITURE = 27
CITY_WALL = 28
CITY_TOWER = 29
WALKABLE = {GRASS, CAVE, DOOR, ROAD, FLOOR, STAIRS_DOWN, STAIRS_UP,
            DIRT, FARMLAND, FENCE_GATE, REGION_GATE, SNOW, ICE, SAND, DUNE, MUD}
OPAQUE = {TREE, ROCK, HOUSE, SNOW_TREE, DESERT_ROCK, REEDS, SWAMP_TREE, CITY_WALL, CITY_TOWER}
GLYPH = {
    GRASS: '.', TREE: 'T', ROCK: '#', CAVE: ',', WATER: '~',
    HOUSE: '#', DOOR: '+', ROAD: '=', FLOOR: ' ',
    STAIRS_DOWN: '>', STAIRS_UP: '<', DIRT: ':', FARMLAND: '=', FENCE: '╫', FENCE_GATE: '╧',
    REGION_GATE: '◎', SNOW: '.', SNOW_TREE: '♠', ICE: '~', SAND: '.', DUNE: ':',
    DESERT_ROCK: '▲', MUD: '.', SWAMP_WATER: '~', REEDS: '♣', SWAMP_TREE: '♠', LOW_OBJECT: '▪', FURNITURE: '¤', CITY_WALL: '╬', CITY_TOWER: '▣',
}

FIELD, FOREST, MOUNTAIN = range(3)
BIOME_NAME = ('Поля', 'Лес', 'Горы')
