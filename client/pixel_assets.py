"""Tiny original 16x16 pixel-art sprites for the experimental Pygame client.

The sprite API intentionally returns transparent pygame Surfaces so the
procedural placeholders can later be replaced by licensed PNG sprite sheets.
"""
from __future__ import annotations

import pygame

TILE_COLORS = {
    "grass": (83, 145, 75), "tree": (53, 105, 62),
    "rock": (112, 119, 125), "cave": (67, 65, 72),
    "water": (55, 125, 177), "house": (151, 104, 72),
    "door": (137, 91, 55), "road": (166, 143, 104),
    "floor": (115, 105, 91), "stairs_down": (94, 84, 75),
    "stairs_up": (130, 119, 103), "dirt": (139, 103, 68),
    "farmland": (112, 85, 55), "fence": (151, 113, 72),
    "fence_gate": (151, 113, 72),
}


def make_sprite(kind: str) -> pygame.Surface:
    image = pygame.Surface((16, 16), pygame.SRCALPHA)
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(image, color, (x, y, w, h))

    if kind == "grass":
        image.fill((83, 145, 75))
        for x, y in ((2, 3), (8, 6), (12, 12), (5, 13)):
            p((112, 174, 91), x, y)
            p((62, 119, 65), x + 1, y + 1)
    elif kind == "tree":
        image.fill((83, 145, 75))
        p((91, 62, 43), 7, 8, 3, 7)
        p((35, 91, 54), 3, 3, 10, 7)
        p((48, 122, 65), 5, 1, 7, 8)
        p((104, 157, 76), 6, 3, 2, 2)
    elif kind == "rock":
        image.fill((83, 145, 75))
        p((92, 99, 105), 3, 7, 10, 6)
        p((139, 145, 147), 5, 4, 7, 5)
        p((73, 79, 86), 4, 11, 8, 2)
    elif kind == "water":
        image.fill((55, 125, 177))
        for y in (4, 10):
            p((104, 183, 210), 2, y, 5, 1)
            p((104, 183, 210), 10, y + 2, 4, 1)
    elif kind == "cave":
        image.fill((83, 145, 75))
        p((79, 76, 82), 2, 5, 12, 9)
        p((31, 34, 43), 5, 8, 6, 6)
    elif kind in ("house", "door"):
        image.fill((83, 145, 75))
        p((123, 76, 52), 2, 6, 12, 8)
        p((174, 119, 74), 1, 5, 14, 3)
        p((82, 54, 47), 6, 9, 4, 5)
        if kind == "door":
            p((190, 151, 92), 9, 11)
    elif kind in ("road", "floor"):
        image.fill((166, 143, 104) if kind == "road" else (115, 105, 91))
        for x, y in ((2, 3), (11, 5), (6, 12)):
            p((190, 168, 128), x, y)
    elif kind in ("dirt", "farmland"):
        image.fill((139, 103, 68) if kind == "dirt" else (112, 85, 55))
        for y in (4, 9, 14):
            p((75, 58, 42), 1, y, 14, 1)
    elif kind in ("fence", "fence_gate"):
        image.fill((83, 145, 75))
        p((126, 87, 52), 3, 3, 2, 11)
        p((126, 87, 52), 11, 3, 2, 11)
        p((181, 137, 82), 2, 6, 12, 2)
        p((181, 137, 82), 2, 11, 12, 2)
    elif kind in ("stairs_down", "stairs_up"):
        image.fill((103, 95, 86))
        for y in (4, 7, 10, 13):
            p((164, 151, 128), 3, y, 10, 2)
    elif kind == "player" or kind == "elder" or kind.startswith("entity_"):
        # Small readable character silhouettes with transparent surroundings.
        p((55, 42, 36), 5, 2, 6, 5)
        p((224, 177, 133) if kind != "elder" else (220, 198, 157), 6, 3, 4, 4)
        p((55, 88, 151) if kind == "player" else (93, 119, 76), 4, 7, 8, 6)
        p((49, 43, 41), 4, 13, 3, 2)
        p((49, 43, 41), 9, 13, 3, 2)
        if kind == "elder":
            p((222, 222, 205), 3, 0, 10, 2)
    elif kind in ("campfire", "workbench", "forge"):
        image.fill((83, 145, 75))
        if kind == "campfire":
            p((105, 67, 45), 3, 10, 10, 3)
            p((244, 142, 48), 6, 5, 4, 6)
            p((255, 218, 90), 7, 7, 2, 3)
        elif kind == "workbench":
            p((112, 72, 43), 2, 6, 12, 3)
            p((83, 54, 37), 4, 9, 2, 5)
            p((83, 54, 37), 10, 9, 2, 5)
            p((184, 135, 79), 5, 4, 6, 2)
        else:
            p((83, 84, 91), 3, 8, 10, 6)
            p((174, 82, 52), 5, 4, 6, 5)
            p((244, 171, 74), 7, 6, 2, 3)
    elif kind.startswith("crop_"):
        image.fill((83, 145, 75))
        p((45, 107, 54), 7, 8, 2, 6)
        p((89, 171, 77), 4, 7, 4, 2)
        p((89, 171, 77), 8, 5, 4, 2)
        if kind == "crop_mature":
            p((229, 190, 75), 6, 2, 4, 5)
    else:
        image.fill((83, 145, 75))
    return image
