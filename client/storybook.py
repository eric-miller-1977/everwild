"""Experimental illustrated top-down renderer for Everwild.

The world grid remains authoritative and invisible to the player. This module
turns grid cells into an organic, hand-illustrated woodland scene with large
depth-sorted props and unified character silhouettes.
"""
from __future__ import annotations

import math
import random
import time

import pygame

from pixel_assets import entity_sprite_key


TILE_SIZE = 28
_SPRITE_SCALE = 3
_SPRITE_CACHE: dict[tuple[str, int, int], pygame.Surface] = {}

# A muted, storybook woodland palette. Each biome changes the ground, not the
# shape language, so all regions still look like the same illustrated world.
_GROUND = {
    "heartlands": ((69, 104, 66), (82, 117, 70), (50, 82, 56)),
    "frostlands": ((151, 169, 157), (177, 190, 177), (120, 143, 137)),
    "desert": ((159, 132, 82), (183, 152, 94), (130, 107, 71)),
    "swamp": ((57, 83, 59), (73, 98, 64), (40, 64, 50)),
    "quarry": ((102, 105, 91), (125, 123, 103), (74, 82, 77)),
    "capital": ((111, 105, 85), (133, 122, 96), (82, 82, 75)),
}
_REGION_BG = {
    "heartlands": (45, 69, 49),
    "frostlands": (112, 132, 132),
    "desert": (119, 94, 62),
    "swamp": (35, 57, 45),
    "quarry": (63, 70, 65),
    "capital": (72, 72, 64),
}


def _s(value: float) -> int:
    return int(round(float(value) * _SPRITE_SCALE))


def _scaled_points(points):
    return [(_s(x), _s(y)) for x, y in points]


def _poly(surface, color, points, width=0):
    pygame.draw.polygon(
        surface, color, _scaled_points(points), max(0, _s(width)),
    )


def _ellipse(surface, color, rect, width=0):
    x, y, w, h = rect
    pygame.draw.ellipse(
        surface, color,
        (_s(x), _s(y), max(1, _s(w)), max(1, _s(h))),
        max(0, _s(width)),
    )


def _rect(surface, color, rect, width=0, radius=0):
    x, y, w, h = rect
    scaled = (_s(x), _s(y), max(1, _s(w)), max(1, _s(h)))
    if radius:
        pygame.draw.rect(
            surface, color, scaled, max(0, _s(width)),
            border_radius=_s(radius),
        )
    else:
        pygame.draw.rect(surface, color, scaled, max(0, _s(width)))


def _line(surface, color, start, end, width=1):
    pygame.draw.line(
        surface, color, (_s(start[0]), _s(start[1])),
        (_s(end[0]), _s(end[1])), max(1, _s(width)),
    )


def _screen_ellipse(surface, color, rect, width=0):
    x, y, w, h = rect
    pygame.draw.ellipse(
        surface, color,
        (round(x), round(y), max(1, round(w)), max(1, round(h))),
        max(0, int(width)),
    )


def _screen_line(surface, color, start, end, width=1):
    pygame.draw.line(
        surface, color,
        (round(start[0]), round(start[1])),
        (round(end[0]), round(end[1])),
        max(1, int(width)),
    )


def _canvas(width, height):
    return pygame.Surface(
        (_s(width), _s(height)), pygame.SRCALPHA,
    )


def _finish(image, size):
    return pygame.transform.smoothscale(
        image, (int(size[0]), int(size[1])),
    )


def _tree_sprite(variant: int) -> pygame.Surface:
    """Layered broadleaf, pine and birch crowns with a shared inked outline."""
    variant %= 4
    width, height = 84, 108
    image = _canvas(width, height)
    _ellipse(image, (17, 29, 19, 105), (13, 91, 59, 14))
    _poly(image, (48, 39, 29), [
        (37, 98), (36, 74), (30, 59), (38, 58), (42, 75),
        (47, 61), (51, 66), (46, 84), (48, 101),
    ])
    _poly(image, (112, 75, 43), [
        (39, 98), (39, 77), (43, 66), (46, 78), (45, 100),
    ])

    if variant == 1:
        # A tapered evergreen crown with overlapping, uneven boughs.
        layers = [
            (42, 4, 23, 31), (42, 20, 34, 34),
            (42, 39, 47, 34), (42, 60, 58, 32),
        ]
        for index, (cx, y, w, h) in enumerate(layers):
            points = [
                (cx, y), (cx - w * .31, y + h * .28),
                (cx - w * .18, y + h * .25),
                (cx - w * .50, y + h * .73),
                (cx - w * .27, y + h * .68),
                (cx - w * .58, y + h),
                (cx + w * .58, y + h),
                (cx + w * .27, y + h * .68),
                (cx + w * .50, y + h * .73),
                (cx + w * .18, y + h * .25),
                (cx + w * .31, y + h * .28),
            ]
            _poly(image, (24, 48, 37), points)
            _poly(image, (42, 83, 54), [
                (cx, y + 4), (cx - w * .26, y + h * .34),
                (cx - w * .05, y + h * .42),
                (cx - w * .37, y + h * .85),
                (cx + w * .10, y + h * .83),
                (cx + w * .34, y + h * .47),
                (cx + w * .18, y + h * .30),
            ])
            _line(image, (118, 145, 82), (cx, y + 8), (cx - 5, y + h * .58), 1.5)
            if index in (1, 3):
                _line(image, (83, 119, 69), (cx + 2, y + 12), (cx + 13, y + h * .65), 1)
    else:
        if variant == 2:
            outline, deep, mid, light = (
                (39, 39, 31), (39, 69, 52), (75, 112, 67), (142, 158, 100),
            )
            trunk = (197, 183, 143)
        elif variant == 3:
            outline, deep, mid, light = (
                (35, 40, 30), (38, 73, 48), (84, 112, 62), (148, 142, 78),
            )
            trunk = (95, 70, 46)
        else:
            outline, deep, mid, light = (
                (31, 43, 31), (30, 65, 43), (56, 101, 55), (112, 143, 68),
            )
            trunk = (111, 73, 43)

        if variant == 2:
            _rect(image, trunk, (39, 54, 8, 46))
            _line(image, (232, 217, 172), (41, 60), (41, 92), 2)
            _line(image, (84, 65, 48), (47, 70), (45, 75), 1)
            _line(image, (84, 65, 48), (40, 83), (44, 84), 1)
        crown = [
            (42, 8), (55, 11), (64, 20), (72, 24), (76, 37),
            (73, 49), (79, 59), (71, 73), (59, 79), (50, 76),
            (43, 84), (30, 80), (20, 73), (12, 63), (13, 49),
            (7, 40), (14, 27), (24, 20), (29, 11),
        ]
        _poly(image, outline, crown)
        inner = [(x * .96 + 2, y * .95 + 2) for x, y in crown]
        _poly(image, deep, inner)
        lobes = [
            (20, 30, 24, 24), (41, 18, 28, 25),
            (50, 37, 27, 25), (25, 48, 31, 28),
            (47, 56, 28, 23), (14, 47, 22, 24),
        ]
        for index, rect in enumerate(lobes):
            _ellipse(image, outline, (rect[0] - 2, rect[1] - 2, rect[2] + 4, rect[3] + 4))
            _ellipse(image, mid if index % 3 else deep, rect)
        _ellipse(image, light, (27, 17, 27, 17))
        _ellipse(image, (116, 151, 76), (20, 38, 18, 12))
        _ellipse(image, (139, 162, 91), (47, 29, 16, 12))
        for index, (x, y) in enumerate(
            ((22, 38), (34, 29), (54, 42), (61, 58), (37, 61), (18, 57), (49, 70))
        ):
            shade = light if index % 2 else (95, 137, 72)
            _ellipse(image, shade, (x, y, 4, 3))
        if variant == 3:
            # A few warm leaves make the fourth crown an autumn tree.
            for x, y in ((26, 25), (56, 32), (62, 52), (33, 68)):
                _ellipse(image, (185, 133, 61), (x, y, 5, 4))
    return _finish(image, (width, height))


def _bush_sprite(variant: int = 0, flowers: bool = False) -> pygame.Surface:
    width, height = 58, 42
    image = _canvas(width, height)
    _ellipse(image, (19, 31, 20, 85), (5, 29, 48, 10))
    outline = (30, 41, 29)
    palette = ((39, 78, 49), (61, 101, 55), (91, 127, 64), (127, 147, 77))
    for index, rect in enumerate(
        ((7, 15, 23, 19), (19, 7, 25, 23), (32, 13, 20, 19), (15, 19, 28, 14))
    ):
        _ellipse(image, outline, (rect[0] - 2, rect[1] - 2, rect[2] + 4, rect[3] + 4))
        _ellipse(image, palette[(index + variant) % 3], rect)
    _ellipse(image, palette[3], (19, 10, 17, 10))
    for x, y in ((13, 23), (25, 16), (38, 22), (30, 28), (19, 29)):
        _line(image, (31, 59, 38), (x, y), (x + 3, y - 5), 1)
    if flowers:
        for x, y in ((16, 14), (36, 17), (27, 8)):
            _ellipse(image, (232, 213, 166), (x, y, 4, 4))
            _ellipse(image, (194, 142, 62), (x + 1, y + 1, 2, 2))
    elif variant % 3 == 1:
        for x, y in ((16, 22), (33, 17), (41, 25)):
            _ellipse(image, (185, 53, 48), (x, y, 4, 5))
            _ellipse(image, (238, 128, 93), (x + 1, y + 1, 1.5, 1.5))
    return _finish(image, (width, height))


def _rock_sprite(variant: int = 0) -> pygame.Surface:
    width, height = 54, 41
    image = _canvas(width, height)
    _ellipse(image, (16, 27, 19, 90), (4, 29, 47, 9))
    palettes = (
        ((58, 68, 61), (103, 109, 91), (143, 140, 111), (180, 167, 128)),
        ((65, 75, 78), (102, 116, 115), (146, 151, 137), (185, 181, 156)),
        ((103, 83, 56), (143, 113, 69), (173, 143, 91), (205, 171, 111)),
        ((54, 68, 59), (81, 103, 77), (122, 133, 92), (157, 164, 112)),
    )
    dark, base, light, shine = palettes[variant % 4]
    points = [(5, 26), (8, 15), (18, 7), (31, 5), (44, 12), (50, 24), (42, 33), (14, 34)]
    _poly(image, (36, 39, 34), points)
    _poly(image, base, [(8, 25), (11, 16), (20, 9), (31, 8), (42, 14), (46, 24), (39, 30), (16, 31)])
    _poly(image, light, [(12, 17), (21, 10), (31, 9), (26, 20), (17, 25)])
    _poly(image, dark, [(27, 21), (42, 15), (46, 24), (39, 30), (24, 29)])
    _line(image, shine, (15, 16), (23, 11), 1)
    _line(image, (55, 65, 56), (30, 23), (38, 19), 1)
    if variant % 2:
        _ellipse(image, (85, 112, 68), (18, 7, 14, 5))
    return _finish(image, (width, height))


def _cottage_sprite(variant: int = 0) -> pygame.Surface:
    width, height = 148, 124
    image = _canvas(width, height)
    _ellipse(image, (17, 26, 17, 115), (9, 101, 132, 17))
    # Rear wall and side face.
    _poly(image, (54, 39, 31), [(25, 51), (76, 30), (126, 48), (126, 91), (77, 108), (25, 89)])
    _poly(image, (173, 143, 100), [(27, 51), (77, 33), (77, 96), (27, 82)])
    _poly(image, (129, 97, 64), [(77, 33), (125, 49), (125, 90), (77, 106)])
    # Timber frame, plaster seams and front door.
    _line(image, (76, 48, 32), (32, 53), (32, 83), 4)
    _line(image, (76, 48, 32), (71, 39), (71, 101), 4)
    _line(image, (76, 48, 32), (82, 44), (82, 103), 3)
    _line(image, (213, 178, 123), (38, 59), (66, 49), 2)
    _poly(image, (61, 42, 31), [(51, 70), (63, 66), (63, 98), (51, 101)])
    _poly(image, (138, 82, 47), [(53, 73), (61, 70), (61, 96), (53, 98)])
    _ellipse(image, (231, 184, 91), (58, 83, 2, 2))
    # Warm windows.
    for x, y in ((36, 62), (91, 59)):
        _rect(image, (58, 41, 29), (x - 2, y - 2, 13, 13))
        _rect(image, (237, 187, 92), (x, y, 9, 9))
        _line(image, (71, 49, 31), (x + 4, y), (x + 4, y + 9), 1.5)
        _line(image, (71, 49, 31), (x, y + 4), (x + 9, y + 4), 1.5)
    # Deep roof silhouette with separate shingle rows.
    roof = [(13, 53), (73, 16), (137, 51), (128, 62), (75, 35), (22, 66)]
    _poly(image, (46, 35, 29), roof)
    _poly(image, (117, 63, 43), [(18, 51), (73, 20), (130, 51), (124, 57), (73, 31), (24, 61)])
    _poly(image, (161, 88, 53), [(21, 50), (73, 24), (121, 49), (73, 41)])
    for row in range(3):
        y = 34 + row * 7
        _line(image, (83, 48, 35), (25 + row * 3, y + 7), (72, y - 14), 1)
        _line(image, (83, 48, 35), (76, y - 14), (122 - row * 3, y + 7), 1)
    for x, y in ((39, 43), (58, 35), (92, 37), (109, 45)):
        _line(image, (207, 133, 76), (x, y), (x + 8, y - 4), 1)
    # Chimney and a little smoke.
    _poly(image, (63, 57, 47), [(96, 18), (106, 13), (106, 32), (96, 37)])
    _poly(image, (159, 135, 103), [(98, 19), (106, 16), (106, 30), (98, 33)])
    _rect(image, (72, 52, 43), (94, 12, 15, 5))
    _ellipse(image, (204, 201, 174, 90), (106, 3, 8, 8))
    _ellipse(image, (204, 201, 174, 45), (112, 0, 8, 7))
    # Small doorstep and loose stones.
    _poly(image, (102, 91, 69), [(46, 101), (65, 96), (71, 103), (50, 110)])
    _ellipse(image, (105, 104, 80), (17, 91, 12, 5))
    _ellipse(image, (111, 108, 82), (118, 92, 14, 6))
    return _finish(image, (width, height))


def _well_sprite() -> pygame.Surface:
    width, height = 60, 72
    image = _canvas(width, height)
    _ellipse(image, (18, 27, 19, 95), (5, 59, 52, 10))
    _poly(image, (49, 39, 29), [(10, 33), (50, 33), (47, 59), (13, 59)])
    for row in range(3):
        y = 38 + row * 7
        for col in range(4):
            x = 12 + col * 9 + (row % 2) * 4
            _rect(image, (92, 91, 72), (x, y, 9, 6), radius=2)
            _line(image, (153, 146, 116), (x + 1, y), (x + 7, y), 1)
    _ellipse(image, (52, 45, 34), (9, 28, 42, 17))
    _ellipse(image, (133, 139, 119), (13, 31, 34, 11))
    _ellipse(image, (43, 76, 82), (18, 34, 24, 6))
    _rect(image, (88, 55, 35), (12, 9, 4, 28))
    _rect(image, (88, 55, 35), (44, 9, 4, 28))
    _poly(image, (75, 47, 34), [(7, 10), (29, 0), (53, 10), (49, 15), (29, 7), (11, 15)])
    _line(image, (190, 137, 78), (29, 7), (29, 29), 2)
    return _finish(image, (width, height))


def _campfire_sprite(frame: int = 0) -> pygame.Surface:
    width, height = 46, 42
    image = _canvas(width, height)
    _ellipse(image, (18, 24, 17, 100), (5, 31, 36, 8))
    _ellipse(image, (63, 59, 44), (7, 23, 32, 13))
    for index, rect in enumerate(((8, 26, 16, 5), (20, 25, 17, 6), (14, 31, 18, 5))):
        _ellipse(image, (77, 57, 39), rect)
        _line(image, (177, 121, 69), (rect[0] + 3, rect[1] + 1), (rect[0] + rect[2] - 3, rect[1] + 1), 1)
    lift = 2 if frame % 2 else 0
    _poly(image, (110, 43, 27), [(22, 27), (13, 20 - lift), (18, 14), (19, 7 - lift), (25, 14), (31, 5 + lift), (33, 19), (27, 27)])
    _poly(image, (235, 105, 37), [(22, 27), (18, 19 - lift), (23, 13), (25, 20), (29, 12 + lift), (30, 23), (26, 28)])
    _poly(image, (255, 209, 100), [(24, 26), (23, 20 - lift), (27, 17), (28, 25)])
    return _finish(image, (width, height))


def _character_sprite(variant: int = 0, frame: int = 0) -> pygame.Surface:
    width, height = 38, 48
    image = _canvas(width, height)
    palettes = (
        ((51, 87, 66), (88, 127, 78), (189, 143, 99), (58, 45, 37)),
        ((112, 84, 47), (169, 127, 66), (197, 148, 101), (69, 46, 32)),
        ((53, 77, 91), (95, 121, 133), (193, 153, 111), (43, 42, 40)),
        ((79, 63, 91), (133, 108, 135), (205, 166, 121), (57, 42, 37)),
        ((92, 50, 39), (142, 71, 51), (188, 139, 98), (44, 34, 29)),
        ((70, 81, 54), (117, 127, 69), (192, 150, 107), (58, 45, 34)),
    )
    cloak, tunic, skin, hair = palettes[variant % len(palettes)]
    _ellipse(image, (17, 26, 19, 95), (5, 39, 28, 7))
    foot_shift = 1 if frame % 2 else 0
    _ellipse(image, (47, 37, 30), (10, 37 + foot_shift, 8, 5))
    _ellipse(image, (47, 37, 30), (22, 37 - foot_shift, 8, 5))
    _poly(image, (37, 33, 29), [(8, 24), (13, 18), (26, 18), (31, 25), (29, 39), (10, 39)])
    _poly(image, cloak, [(10, 24), (15, 18), (25, 18), (30, 25), (28, 39), (12, 39)])
    _poly(image, tunic, [(16, 21), (25, 21), (27, 36), (14, 36)])
    _line(image, (221, 196, 146), (18, 23), (18, 34), 1)
    _ellipse(image, skin, (12, 6, 16, 16))
    _ellipse(image, (41, 34, 28), (11, 5, 18, 17), 1)
    _poly(image, hair, [(12, 13), (14, 5), (25, 4), (29, 12), (24, 10), (17, 11)])
    _ellipse(image, (228, 210, 174), (16, 12, 2, 2))
    _ellipse(image, (228, 210, 174), (22, 12, 2, 2))
    # A simple role marker: hood for guards, a cap for traders and a leaf for scouts.
    if variant in (1, 2, 4):
        _poly(image, (48, 44, 35), [(10, 9), (16, 1), (27, 4), (30, 10), (22, 8), (16, 8)])
        _poly(image, (177, 122, 66), [(11, 9), (16, 3), (26, 5), (28, 9)])
    elif variant == 5:
        _ellipse(image, (65, 90, 48), (21, 1, 11, 6))
        _line(image, (157, 173, 93), (25, 2), (30, 0), 1)
    return _finish(image, (width, height))


def _animal_sprite(variant: int = 0, frame: int = 0) -> pygame.Surface:
    width, height = 44, 34
    image = _canvas(width, height)
    palettes = (
        ((130, 94, 57), (186, 151, 106), (225, 206, 169)),  # rabbit
        ((67, 74, 72), (111, 121, 113), (168, 170, 147)),   # wolf
        ((104, 66, 43), (158, 107, 67), (215, 170, 111)),   # deer / fox
        ((146, 126, 91), (191, 177, 142), (234, 220, 182)), # sheep / chicken
        ((92, 67, 49), (139, 97, 65), (196, 147, 97)),      # boar / bear
        ((58, 59, 56), (119, 100, 77), (203, 165, 119)),    # cat
    )
    dark, base, light = palettes[variant % len(palettes)]
    _ellipse(image, (17, 27, 18, 95), (5, 25, 34, 7))
    leg_y = 23 + (frame % 2)
    for x in (11, 18, 29, 35):
        _line(image, dark, (x, 18), (x - 1, leg_y + 5), 2)
    _ellipse(image, (42, 38, 31), (6, 8, 31, 21))
    _ellipse(image, base, (7, 8, 29, 18))
    _ellipse(image, light, (12, 10, 17, 10))
    _ellipse(image, base, (26, 5, 13, 13))
    _ellipse(image, (38, 34, 28), (25, 4, 14, 14), 1)
    _ellipse(image, light, (29, 7, 8, 7))
    _ellipse(image, (27, 26, 22), (35, 10, 3, 3))
    _ellipse(image, (238, 224, 191), (31, 8, 2, 2))
    # Ears and tail vary enough to keep the silhouette readable at game scale.
    if variant == 0:
        _poly(image, dark, [(28, 8), (25, 0), (31, 5), (34, 8)])
        _poly(image, light, [(29, 7), (27, 2), (31, 6)])
        _poly(image, dark, [(35, 7), (38, 0), (39, 8)])
        _poly(image, light, [(36, 6), (38, 2), (38, 7)])
    elif variant == 1:
        _poly(image, dark, [(27, 9), (25, 2), (33, 6), (34, 10)])
        _poly(image, dark, [(34, 8), (39, 3), (40, 11)])
    elif variant in (2, 4):
        _poly(image, dark, [(28, 7), (30, 0), (34, 7)])
        _poly(image, dark, [(35, 7), (40, 1), (40, 9)])
    else:
        _ellipse(image, dark, (2, 8, 9, 8))
        _ellipse(image, light, (2, 9, 5, 5))
    _line(image, dark, (7, 15), (2, 12), 2)
    return _finish(image, (width, height))


def _small_prop_sprite(kind: str, variant: int = 0, frame: int = 0) -> pygame.Surface:
    if kind == "cart":
        image = _canvas(66, 42)
        _ellipse(image, (17, 27, 18, 90), (4, 34, 58, 6))
        _ellipse(image, (37, 31, 25), (10, 25, 16, 15))
        _ellipse(image, (37, 31, 25), (43, 25, 16, 15))
        _ellipse(image, (153, 119, 75), (13, 28, 10, 9))
        _ellipse(image, (153, 119, 75), (46, 28, 10, 9))
        _poly(image, (73, 47, 31), [(5, 12), (53, 12), (50, 29), (10, 29)])
        _poly(image, (148, 98, 57), [(8, 13), (50, 13), (47, 25), (11, 25)])
        _line(image, (215, 162, 97), (11, 15), (47, 15), 1)
        _ellipse(image, (114, 83, 55), (19, 3, 16, 15))
        _ellipse(image, (181, 133, 81), (22, 5, 11, 10))
        _poly(image, (77, 82, 51), [(34, 7), (45, 2), (52, 13), (40, 17)])
        return _finish(image, (66, 42))
    if kind == "stump":
        image = _canvas(46, 40)
        _ellipse(image, (17, 27, 18, 95), (3, 31, 39, 7))
        _poly(image, (73, 48, 31), [(8, 17), (15, 11), (31, 11), (38, 18), (35, 34), (9, 34)])
        _poly(image, (165, 117, 68), [(10, 17), (17, 13), (29, 13), (35, 18), (32, 33), (10, 31)])
        _ellipse(image, (77, 51, 33), (9, 8, 28, 13))
        _ellipse(image, (190, 151, 98), (12, 9, 22, 9))
        _ellipse(image, (113, 76, 44), (18, 12, 11, 3), 1)
        return _finish(image, (46, 40))
    if kind == "log":
        image = _canvas(64, 34)
        _ellipse(image, (17, 28, 19, 95), (7, 26, 52, 6))
        _poly(image, (72, 48, 30), [(8, 11), (49, 4), (58, 12), (54, 25), (12, 29), (5, 21)])
        _poly(image, (149, 102, 59), [(10, 12), (48, 7), (53, 12), (49, 22), (13, 26), (8, 20)])
        _ellipse(image, (190, 145, 91), (4, 10, 14, 17))
        _ellipse(image, (92, 59, 35), (6, 12, 10, 13), 1)
        _ellipse(image, (179, 129, 74), (9, 15, 5, 7), 1)
        return _finish(image, (64, 34))
    if kind == "mushrooms":
        image = _canvas(48, 42)
        _ellipse(image, (18, 26, 18, 85), (5, 33, 38, 6))
        for x, y, size in ((8, 24, 12), (21, 14, 18), (34, 25, 10)):
            _rect(image, (190, 178, 144), (x + size * .36, y + 5, size * .27, 11), radius=3)
            _ellipse(image, (43, 39, 31), (x, y, size, 11))
            _ellipse(image, (164, 54, 42), (x + 1, y + 1, size - 2, 8))
            _ellipse(image, (241, 217, 173), (x + size * .35, y + 3, 2, 2))
        return _finish(image, (48, 42))
    if kind == "sign":
        image = _canvas(40, 58)
        _ellipse(image, (17, 27, 17, 90), (4, 49, 31, 6))
        _rect(image, (81, 52, 35), (18, 23, 5, 30))
        _rect(image, (51, 36, 27), (4, 8, 33, 20), radius=3)
        _rect(image, (151, 99, 55), (6, 10, 29, 15), radius=2)
        _line(image, (219, 169, 101), (10, 13), (29, 13), 1)
        _line(image, (219, 169, 101), (10, 18), (24, 18), 1)
        return _finish(image, (40, 58))
    if kind == "cave":
        image = _canvas(56, 42)
        _ellipse(image, (16, 24, 17, 105), (3, 28, 49, 9))
        _poly(image, (46, 49, 44), [(5, 32), (7, 15), (17, 4), (39, 5), (50, 17), (51, 32)])
        _poly(image, (21, 27, 27), [(13, 31), (15, 17), (24, 9), (37, 13), (43, 31)])
        _ellipse(image, (7, 12, 16), (18, 16, 21, 20))
        _line(image, (129, 120, 96), (9, 16), (16, 7), 2)
        return _finish(image, (56, 42))
    if kind == "workbench":
        image = _canvas(48, 38)
        _ellipse(image, (17, 27, 18, 80), (5, 29, 38, 6))
        _rect(image, (84, 52, 34), (8, 15, 32, 8))
        _rect(image, (146, 98, 56), (9, 13, 30, 7))
        for x in (12, 33):
            _rect(image, (82, 53, 36), (x, 21, 4, 12))
        _line(image, (219, 169, 105), (11, 14), (35, 14), 1)
        return _finish(image, (48, 38))
    if kind == "chest":
        image = _canvas(42, 34)
        _ellipse(image, (18, 28, 18, 80), (4, 27, 34, 6))
        _rect(image, (68, 43, 29), (5, 10, 32, 19), radius=4)
        _rect(image, (155, 99, 52), (7, 11, 28, 15), radius=3)
        _line(image, (76, 47, 30), (7, 18), (35, 18), 2)
        _rect(image, (225, 182, 94), (18, 17, 6, 8), radius=1)
        return _finish(image, (42, 34))
    image = _canvas(46, 42)
    _ellipse(image, (17, 27, 18, 85), (4, 31, 38, 6))
    _poly(image, (43, 46, 32), [(5, 31), (11, 14), (22, 7), (35, 14), (41, 31)])
    _poly(image, (80, 111, 57), [(9, 29), (14, 15), (23, 10), (33, 16), (37, 29)])
    return _finish(image, (46, 42))


def make_sprite(kind: str, variant: int = 0, frame: int = 0) -> pygame.Surface:
    """Return a cached, anti-aliased illustrated sprite."""
    cache_key = (str(kind), int(variant) % 16, int(frame) % 2)
    cached = _SPRITE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    if kind.startswith("tree"):
        image = _tree_sprite(variant)
    elif kind == "cottage":
        image = _cottage_sprite(variant)
    elif kind == "well":
        image = _well_sprite()
    elif kind == "campfire":
        image = _campfire_sprite(frame)
    elif kind == "bush":
        image = _bush_sprite(variant)
    elif kind == "flowers":
        image = _bush_sprite(variant, flowers=True)
    elif kind == "rock":
        image = _rock_sprite(variant)
    elif kind == "actor":
        image = _character_sprite(variant, frame)
    elif kind == "animal":
        image = _animal_sprite(variant, frame)
    elif kind in {"stump", "log", "mushrooms", "sign", "cave", "workbench", "chest", "cart"}:
        image = _small_prop_sprite(kind, variant, frame)
    elif kind == "reeds":
        image = _canvas(42, 52)
        _ellipse(image, (18, 28, 18, 75), (4, 43, 34, 7))
        for x, h in ((9, 29), (17, 39), (25, 32), (33, 43)):
            _line(image, (57, 82, 48), (x, 47), (x + (variant % 3) - 1, 47 - h), 2)
            _ellipse(image, (122, 105, 57), (x - 2, 47 - h, 5, 7))
        image = _finish(image, (42, 52))
    elif kind == "crop":
        image = _canvas(34, 42)
        _ellipse(image, (18, 28, 18, 70), (2, 34, 30, 6))
        growth = variant % 3
        for index in range(growth + 1):
            x = 17 + (index - growth / 2) * 5
            top = 27 - index * 4
            _line(image, (56, 95, 45), (17, 35), (x, top), 2)
            _ellipse(image, (93, 135, 65), (x - 5, top - 3, 9, 5))
        if growth == 2:
            _ellipse(image, (205, 169, 73), (12, 7, 9, 11))
            _ellipse(image, (221, 190, 94), (14, 8, 4, 5))
        image = _finish(image, (34, 42))
    elif kind == "fence":
        image = _canvas(34, 32)
        _ellipse(image, (18, 28, 18, 65), (3, 25, 28, 5))
        _rect(image, (78, 50, 33), (5, 8, 4, 21))
        _rect(image, (78, 50, 33), (25, 8, 4, 21))
        _rect(image, (153, 103, 58), (5, 10, 24, 4))
        _rect(image, (153, 103, 58), (5, 19, 24, 4))
        _line(image, (220, 174, 111), (6, 10), (28, 10), 1)
        image = _finish(image, (34, 32))
    else:
        image = _small_prop_sprite("workbench", variant, frame)

    _SPRITE_CACHE[cache_key] = image
    return image


def _seed(x: int, y: int, salt: int = 0) -> random.Random:
    value = (
        int(x) * 73856093 ^ int(y) * 19349663
        ^ int(salt) * 83492791
    ) & 0xFFFFFFFF
    return random.Random(value)


def _cell_center(x, y, offset_x, offset_y):
    return (
        offset_x + (float(x) + 0.5) * TILE_SIZE,
        offset_y + (float(y) + 0.5) * TILE_SIZE,
    )


def _draw_ground_cell(surface, wx, wy, tile_id, region_id, px, py):
    """Lay down overlapping organic patches instead of visible square tiles."""
    rng = _seed(wx, wy, tile_id)
    palette = _GROUND.get(region_id, _GROUND["heartlands"])
    base, light, dark = palette
    cx, cy = px + TILE_SIZE / 2, py + TILE_SIZE / 2

    if tile_id in (16, 17, 18):
        base, light, dark = (152, 173, 167), (190, 202, 185), (118, 147, 146)
    elif tile_id in (19, 20, 21):
        base, light, dark = (157, 128, 79), (186, 153, 96), (124, 103, 68)
    elif tile_id in (22, 23, 24, 25):
        base, light, dark = (58, 83, 59), (78, 103, 66), (39, 65, 48)
    elif tile_id in (2, 3) or region_id == "quarry":
        base, light, dark = (91, 99, 87), (116, 120, 101), (67, 77, 71)
    elif tile_id in (7, 11, 12):
        base, light, dark = (111, 91, 61), (139, 111, 72), (85, 70, 51)
    elif tile_id in (8, 27, 28, 29) or region_id == "capital":
        base, light, dark = (105, 101, 84), (129, 122, 99), (77, 79, 70)

    jitter_x, jitter_y = rng.randint(-5, 5), rng.randint(-5, 5)
    radius_x, radius_y = rng.randint(11, 18), rng.randint(9, 16)
    _screen_ellipse(
        surface, base,
        (cx - radius_x + jitter_x, cy - radius_y + jitter_y,
         radius_x * 2, radius_y * 2),
    )
    _screen_ellipse(
        surface, light,
        (cx - radius_x * .45 + jitter_x, cy - radius_y * .55 + jitter_y,
         radius_x * .8, radius_y * .55),
    )
    if tile_id in (7, 11):
        for index in range(3):
            x = cx + rng.randint(-9, 9)
            y = cy + rng.randint(-7, 7)
            _screen_ellipse(surface, (157, 126, 84), (x, y, 2, 2))
            _screen_ellipse(surface, dark, (x - 1, y + 1, 2, 2))
    elif tile_id == 12:
        for offset in (-7, 0, 7):
            _screen_line(surface, dark, (cx - 12, cy + offset), (cx + 12, cy + offset - 2), 1)
            _screen_line(surface, light, (cx - 10, cy + offset - 2), (cx + 10, cy + offset - 4), 1)
    elif tile_id in (4, 23):
        water = (49, 103, 113) if tile_id == 4 else (49, 83, 69)
        _screen_ellipse(surface, (27, 61, 67), (cx - 17, cy - 12, 34, 26))
        _screen_ellipse(surface, water, (cx - 15, cy - 12, 30, 22))
        _screen_ellipse(surface, (111, 151, 141), (cx - 8, cy - 8, 11, 3))
        _screen_line(surface, (150, 173, 151), (cx + 3, cy + 5), (cx + 10, cy + 4), 1)
    elif tile_id in (18,):
        _screen_ellipse(surface, (145, 175, 176), (cx - 15, cy - 11, 30, 22))
        _screen_line(surface, (214, 224, 202), (cx - 7, cy - 4), (cx + 6, cy - 7), 1)
    elif tile_id in (0, 1, 5, 6, 13, 14, 15, 26):
        # Fine grass marks are sparse and coordinate-seeded, never a tile grid.
        for index in range(rng.randint(1, 3)):
            x = cx + rng.randint(-12, 12)
            y = cy + rng.randint(-10, 10)
            _screen_line(surface, (43, 79, 48), (x, y + 3), (x + rng.randint(-2, 2), y - 2), 1)
        if tile_id == 0 and rng.random() < 0.13:
            flower = (222, 195, 133) if rng.random() < .6 else (191, 177, 184)
            _screen_ellipse(surface, flower, (cx + rng.randint(-10, 10), cy + rng.randint(-8, 8), 2, 2))
    else:
        for index in range(2):
            x = cx + rng.randint(-10, 10)
            y = cy + rng.randint(-9, 9)
            _screen_ellipse(surface, dark, (x, y, 3, 2))
            _screen_ellipse(surface, light, (x + 1, y - 1, 2, 2))


def _draw_path_network(surface, path_cells, offset_x, offset_y):
    """Connect road cells into soft-edged, variable-looking dirt ribbons."""
    dark, soil, edge = (75, 57, 43), (132, 101, 66), (166, 132, 87)
    centers = {
        pos: _cell_center(pos[0], pos[1], offset_x, offset_y)
        for pos in path_cells
    }
    for (wx, wy), center in centers.items():
        for dx, dy in ((1, 0), (0, 1)):
            neighbor = (wx + dx, wy + dy)
            if neighbor not in centers:
                continue
            end = centers[neighbor]
            start_point = (round(center[0]), round(center[1]))
            end_point = (round(end[0]), round(end[1]))
            pygame.draw.line(surface, dark, start_point, end_point, 18)
            pygame.draw.line(surface, soil, start_point, end_point, 14)
            pygame.draw.line(surface, edge, start_point, end_point, 2)
        pygame.draw.circle(surface, dark, (round(center[0]), round(center[1])), 9)
        pygame.draw.circle(surface, soil, (round(center[0]), round(center[1])), 7)
        rng = _seed(wx, wy, 91)
        for _ in range(2):
            x = round(center[0] + rng.randint(-7, 7))
            y = round(center[1] + rng.randint(-5, 5))
            pygame.draw.circle(surface, (190, 153, 103), (x, y), 1)


def _house_components(tile_ids):
    """Find one connected wall-and-door outline per house footprint."""
    remaining = {
        position for position, tile_id in tile_ids.items()
        if tile_id in (5, 6)
    }
    components = []
    while remaining:
        start = remaining.pop()
        stack = [start]
        component = [start]
        while stack:
            x, y = stack.pop()
            for neighbor in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    stack.append(neighbor)
                    component.append(neighbor)
        if len(component) >= 4:
            components.append(component)
    return components


def _fence_segment(surface, wx, wy, tile_ids, offset_x, offset_y):
    cx, cy = _cell_center(wx, wy, offset_x, offset_y)
    neighbors = {
        "n": tile_ids.get((wx, wy - 1)) in (13, 14),
        "e": tile_ids.get((wx + 1, wy)) in (13, 14),
        "s": tile_ids.get((wx, wy + 1)) in (13, 14),
        "w": tile_ids.get((wx - 1, wy)) in (13, 14),
    }
    center = (round(cx), round(cy))
    points = {
        "n": (center[0], center[1] - 14), "e": (center[0] + 14, center[1]),
        "s": (center[0], center[1] + 14), "w": (center[0] - 14, center[1]),
    }
    for side in ("e", "s"):
        if neighbors[side]:
            end = points[side]
            pygame.draw.line(surface, (70, 47, 32), (center[0], center[1] - 3), (end[0], end[1] - 3), 4)
            pygame.draw.line(surface, (158, 105, 59), (center[0], center[1] - 4), (end[0], end[1] - 4), 2)
            pygame.draw.line(surface, (200, 154, 94), (center[0], center[1] - 5), (end[0], end[1] - 5), 1)
    pygame.draw.rect(surface, (71, 47, 32), (center[0] - 3, center[1] - 6, 6, 15), border_radius=2)
    pygame.draw.rect(surface, (166, 111, 62), (center[0] - 2, center[1] - 5, 4, 12), border_radius=1)
    pygame.draw.line(surface, (221, 172, 103), (center[0] - 2, center[1] - 4), (center[0] + 1, center[1] - 4), 1)


def _is_humanoid(key: str) -> bool:
    return (
        key in {
            "player", "elder", "entity_b", "entity_g", "entity_G",
            "entity_A", "entity_I", "entity_U", "entity_H",
        }
        or str(key).startswith("npc_")
    )


def _actor_variant(key: str) -> int:
    value = str(key).lower()
    if value in {"entity_b", "entity_g", "entity_a", "entity_i", "entity_u", "entity_h"}:
        return 4
    if "guard" in value or "captain" in value:
        return 2
    if "elder" in value or "magistrate" in value:
        return 3
    if "bandit" in value or "goblin" in value:
        return 4
    if "farmer" in value or "herder" in value or "hunter" in value:
        return 5
    if "trader" in value or "merchant" in value or "carpenter" in value:
        return 1
    return 0


def _animal_variant(key: str) -> int:
    regional = {
        "entity_B": 4, "entity_W": 1, "entity_F": 2, "entity_R": 2,
        "entity_Q": 4, "entity_Y": 1, "entity_L": 4, "entity_K": 4,
        "entity_T": 4, "entity_V": 1, "entity_X": 4,
    }
    if key in regional:
        return regional[key]
    value = str(key).lower()
    if value.endswith("_r"):
        return 0
    if value.endswith(("_w", "_b")) or "wolf" in value:
        return 1
    if value.endswith(("_d", "_e", "_r")) or "deer" in value or "fox" in value:
        return 2
    if value.endswith(("_h", "_o", "_c")) or "chicken" in value or "sheep" in value:
        return 3
    if value.endswith(("_p", "_z")) or "boar" in value or "bear" in value:
        return 4
    if value.endswith(("_m", "_j")) or "cat" in value or "dog" in value:
        return 5
    return 0


def _memory_overlay(surface, wx, wy, offset_x, offset_y):
    cx, cy = _cell_center(wx, wy, offset_x, offset_y)
    shade = pygame.Surface((TILE_SIZE + 8, TILE_SIZE + 8), pygame.SRCALPHA)
    pygame.draw.ellipse(shade, (10, 18, 17, 82), (0, 0, TILE_SIZE + 8, TILE_SIZE + 8))
    surface.blit(shade, (round(cx - (TILE_SIZE + 8) / 2), round(cy - (TILE_SIZE + 8) / 2)))


def draw_map(game, surface, state):
    """Render a complete illustrated world while preserving all server state."""
    level, cells = game._map_data(state)
    level_key = (
        str(level.get("region_id") or "heartlands"),
        str(level.get("name") or ""),
        int(level.get("depth", 0)),
        int(level.get("w", 0)),
        int(level.get("h", 0)),
    )
    if getattr(game, "_seen_level_key", None) != level_key:
        game.seen = set()
        game._seen_tiles = {}
        game._seen_level_key = level_key

    current_status = {}
    for wx, wy, tile_id, status in cells:
        position = (wx, wy)
        game.seen.add(position)
        game._seen_tiles[position] = tile_id
        current_status[position] = status

    view = state.get("view", {})
    me = state.get("me", {})
    player_x, player_y = int(me.get("x", 0)), int(me.get("y", 0))
    rows = view.get("rows", [])
    view_w = max((len(row) for row in rows), default=1)
    view_h = max(1, len(rows))
    viewport_w = max(view_w, getattr(game, "viewport_tiles_w", view_w))
    viewport_h = max(1, getattr(game, "viewport_tiles_h", view_h))
    x0, y0 = int(view.get("x0", 0)), int(view.get("y0", 0))
    map_w, map_h = viewport_w * TILE_SIZE, viewport_h * TILE_SIZE
    width, height = surface.get_size()
    base_offset_x = (width - map_w) // 2
    base_offset_y = (height - map_h) // 2
    camera_x, camera_y = game._camera_position(
        player_x, player_y, map_w, map_h,
        world_w=level.get("w"), world_h=level.get("h"),
    )
    offset_x = base_offset_x + x0 * TILE_SIZE - camera_x
    offset_y = base_offset_y + y0 * TILE_SIZE - camera_y
    viewport = pygame.Rect(base_offset_x, base_offset_y, map_w, map_h)
    previous_clip = surface.get_clip()
    region_id = str(level.get("region_id") or "heartlands")
    surface.fill(_REGION_BG.get(region_id, _REGION_BG["heartlands"]))
    surface.set_clip(previous_clip.clip(viewport))

    first_x = max(0, math.floor(camera_x / TILE_SIZE))
    first_y = max(0, math.floor(camera_y / TILE_SIZE))
    last_x = math.ceil((camera_x + map_w) / TILE_SIZE)
    last_y = math.ceil((camera_y + map_h) / TILE_SIZE)
    if level.get("w") is not None:
        last_x = min(last_x, int(level["w"]))
    if level.get("h") is not None:
        last_y = min(last_y, int(level["h"]))

    tile_ids = game._seen_tiles
    render_cells = []
    for wy in range(first_y, max(first_y, last_y)):
        for wx in range(first_x, max(first_x, last_x)):
            tile_id = tile_ids.get((wx, wy))
            if tile_id is not None:
                render_cells.append((
                    wx, wy, tile_id,
                    current_status.get((wx, wy), "remembered"),
                ))

    # Continuous ground base; every cell contributes overlapping organic
    # patches, so the underlying logic grid never appears as a visible lattice.
    for wx, wy, tile_id, _status in render_cells:
        px = offset_x + wx * TILE_SIZE
        py = offset_y + wy * TILE_SIZE
        _draw_ground_cell(surface, wx, wy, tile_id, region_id, px, py)

    path_cells = {
        (wx, wy) for wx, wy, tile_id, _status in render_cells
        if tile_id == 7
    }
    door_cells = {
        (wx, wy) for wx, wy, tile_id, _status in render_cells
        if tile_id == 6
    }
    connected_paths = path_cells | {
        door for door in door_cells
        if any((door[0] + dx, door[1] + dy) in path_cells
               for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    }
    _draw_path_network(surface, connected_paths, offset_x, offset_y)

    operations = []
    is_dungeon = bool(level.get("dungeon"))
    for wx, wy, tile_id, status in render_cells:
        # Remembered ground stays visible but subdued; live entities are only
        # shown by the server when they are actually in view.
        if status == "remembered":
            _memory_overlay(surface, wx, wy, offset_x, offset_y)

        if tile_id in (5, 6):
            continue
        if tile_id in (1, 17, 25):
            variant = _seed(wx, wy, tile_id).randrange(4)
            kind = "tree"
            if tile_id == 25:
                variant = 3
            elif tile_id == 17:
                variant = 2
            cx, cy = _cell_center(wx, wy, offset_x, offset_y)
            operations.append((wy + 1.05, 0, wx, "sprite", (
                make_sprite(kind, variant), (round(cx), round(cy + 7)), "midbottom",
            )))
        elif tile_id in (2, 21, 28, 29):
            variant = 2 if tile_id == 21 else (1 if is_dungeon else 0)
            cx, cy = _cell_center(wx, wy, offset_x, offset_y)
            operations.append((wy + .92, 1, wx, "sprite", (
                make_sprite("rock", variant), (round(cx), round(cy + 3)), "midbottom",
            )))
        elif tile_id == 3:
            cx, cy = _cell_center(wx, wy, offset_x, offset_y)
            operations.append((wy + .95, 1, wx, "sprite", (
                make_sprite("cave"), (round(cx), round(cy + 2)), "midbottom",
            )))
        elif tile_id == 15:
            cx, cy = _cell_center(wx, wy, offset_x, offset_y)
            operations.append((wy + 1.0, 1, wx, "sprite", (
                make_sprite("sign"), (round(cx), round(cy + 8)), "midbottom",
            )))
        elif tile_id == 24:
            cx, cy = _cell_center(wx, wy, offset_x, offset_y)
            operations.append((wy + 1.0, 1, wx, "sprite", (
                make_sprite("reeds", _seed(wx, wy, 7).randrange(4)),
                (round(cx), round(cy + 6)), "midbottom",
            )))
        elif tile_id == 26:
            rng = _seed(wx, wy, 26)
            kind = ("bush", "flowers", "mushrooms", "stump")[rng.randrange(4)]
            cx, cy = _cell_center(wx, wy, offset_x, offset_y)
            operations.append((wy + .98, 2, wx, "sprite", (
                make_sprite(kind, rng.randrange(4)),
                (round(cx), round(cy + 3)), "midbottom",
            )))
        elif tile_id in (13, 14):
            operations.append((wy + .96, 3, wx, "fence", (wx, wy, tile_ids)))
        elif tile_id in (9, 10):
            cx, cy = _cell_center(wx, wy, offset_x, offset_y)
            operations.append((wy + .94, 2, wx, "sprite", (
                make_sprite("rock", 0), (round(cx), round(cy + 1)), "midbottom",
            )))

    # The original map stores house walls as perimeter cells. Collapse each
    # connected perimeter into one illustrated building rather than drawing a
    # pile of miniature wall tiles on top of one another.
    for component in _house_components(tile_ids):
        xs = [pos[0] for pos in component]
        ys = [pos[1] for pos in component]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        if max_x < first_x - 3 or min_x > last_x + 3 or max_y < first_y - 5 or min_y > last_y + 1:
            continue
        house_width = max(112, min(176, (max_x - min_x + 1) * TILE_SIZE + 8))
        house_height = max(96, min(136, (max_y - min_y + 1) * TILE_SIZE + 20))
        cottage = pygame.transform.smoothscale(
            make_sprite("cottage", _seed(min_x, min_y, 5).randrange(4)),
            (house_width, house_height),
        )
        center_x = offset_x + (min_x + max_x + 1) * TILE_SIZE / 2
        bottom_y = offset_y + (max_y + 1) * TILE_SIZE + 4
        operations.append((
            max_y + 1.1, 4, min_x, "house",
            (cottage, (round(center_x), round(bottom_y)), "midbottom"),
        ))

    # Crop rows, crafting stations and furniture become ground-anchored props.
    for crop in state.get("crops", []):
        cx, cy = int(crop["x"]), int(crop["y"])
        growth = 2 if crop.get("ready") else min(1, max(0, int(crop.get("growth", 0)) > 0))
        center = _cell_center(cx, cy, offset_x, offset_y)
        operations.append((cy + .98, 5, cx, "sprite", (
            make_sprite("crop", growth),
            (round(center[0]), round(center[1] + 5)), "midbottom",
        )))

    for structure in level.get("structures", []):
        sx, sy = int(structure["x"]), int(structure["y"])
        kind = str(structure.get("type", "workbench"))
        sprite_kind = "campfire" if kind == "campfire" else (
            "well" if kind in ("well", "water_well") else "workbench"
        )
        frame = int(time.monotonic() * 4) % 2 if kind == "campfire" else 0
        center = _cell_center(sx, sy, offset_x, offset_y)
        operations.append((sy + .98, 6, sx, "sprite", (
            make_sprite(sprite_kind, 0, frame),
            (round(center[0]), round(center[1] + 4)), "midbottom",
        )))

    for furnishing in level.get("furniture", []):
        fx, fy = int(furnishing["x"]), int(furnishing["y"])
        center = _cell_center(fx, fy, offset_x, offset_y)
        operations.append((fy + .98, 6, fx, "sprite", (
            make_sprite("workbench"),
            (round(center[0]), round(center[1] + 4)), "midbottom",
        )))

    # Depth-sort all living things and props by the point where they touch
    # the ground, not by the top of their large illustrated sprite.
    for index, entity in enumerate(state.get("entities", [])):
        ex, ey = int(entity["x"]), int(entity["y"])
        key = entity_sprite_key(entity)
        humanoid = _is_humanoid(key)
        frame = game._movement_frame(
            game._entity_animation_key(entity, "entity", index), ex, ey,
        )
        if key == "entity_C":
            sprite = make_sprite("chest")
        elif key == "entity_caravan":
            sprite = make_sprite("cart")
        elif humanoid:
            sprite = make_sprite("actor", _actor_variant(key), frame)
        else:
            sprite = make_sprite("animal", _animal_variant(key), frame)
        center = _cell_center(ex, ey, offset_x, offset_y)
        operations.append((ey + .98, 8, ex, "sprite", (
            sprite, (round(center[0]), round(center[1] + 7)), "midbottom",
        )))

    for index, other in enumerate(state.get("players", [])):
        ox, oy = int(other["x"]), int(other["y"])
        center = _cell_center(ox, oy, offset_x, offset_y)
        if int(other.get("hp", 1)) <= 0:
            sprite = make_sprite("actor", 4)
        else:
            frame = game._movement_frame(
                game._entity_animation_key(other, "player", index), ox, oy,
            )
            sprite = make_sprite("actor", 0, frame)
        operations.append((oy + .99, 9, ox, "sprite", (
            sprite, (round(center[0]), round(center[1] + 7)), "midbottom",
        )))

    player_px = player_py = 0
    player_visible = first_x <= player_x < last_x and first_y <= player_y < last_y
    if player_visible:
        frame = game._movement_frame(("player", "local"), player_x, player_y)
        center = _cell_center(player_x, player_y, offset_x, offset_y)
        operations.append((player_y + 1.0, 10, player_x, "sprite", (
            make_sprite("actor", 0, frame),
            (round(center[0]), round(center[1] + 7)), "midbottom",
        )))
        player_px = round(offset_x + player_x * TILE_SIZE)
        player_py = round(offset_y + player_y * TILE_SIZE)

    for _depth, _priority, _x, kind, payload in sorted(operations, key=lambda item: item[:3]):
        if kind == "fence":
            _fence_segment(surface, *payload, offset_x, offset_y)
        else:
            sprite, position, anchor = payload
            rect = sprite.get_rect(**{anchor: position})
            surface.blit(sprite, rect)

    # Keep the standard gameplay cues: they use grid coordinates and therefore
    # remain perfectly aligned with the new renderer without protocol changes.
    phase = (state.get("day") or {}).get("phase", "day")
    if phase in ("dusk", "night", "dawn"):
        alpha = {"dusk": 24, "night": 66, "dawn": 35}[phase]
        shade = pygame.Surface((map_w, map_h), pygame.SRCALPHA)
        shade.fill((13, 20, 33, alpha))
        surface.blit(shade, viewport.topleft)

    if hasattr(game, "_draw_chatter_bubbles"):
        game._draw_chatter_bubbles(
            surface, state, x0, y0, offset_x, offset_y, view_w, view_h,
        )
    if hasattr(game, "_draw_entity_health_bars"):
        game._draw_entity_health_bars(surface, state, x0, y0, offset_x, offset_y)
    if hasattr(game, "_draw_world_overlays"):
        game._draw_world_overlays(
            surface, state, x0, y0, offset_x, offset_y, view_w, view_h,
        )
    if player_visible and hasattr(game, "_draw_player_health_bar"):
        game._draw_player_health_bar(surface, player_px, player_py, me)
    if player_visible and hasattr(game, "_draw_player_feedback"):
        game._draw_player_feedback(surface, me, player_px, player_py)

    surface.set_clip(previous_clip)
    return base_offset_y + map_h
