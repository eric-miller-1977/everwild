"""Original 16x16 pixel-art sprites for the experimental Pygame client.

Character sprites are deliberately procedural: every role/species has its own
silhouette and palette, and the renderer can later swap this API for PNG atlases.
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

NPC_SPRITES = {
    "elder": "npc_elder",
    "guard": "npc_guard",
    "crop_farmer": "npc_farmer",
    "herder": "npc_herder",
    "trader": "npc_trader",
    "resident": "npc_resident",
}


def entity_sprite_key(entity: dict) -> str:
    """Choose a sprite from the server-authoritative entity description."""
    if entity.get("caravan_active"):
        return "entity_caravan"
    if entity.get("elder") or entity.get("job") == "elder":
        return NPC_SPRITES["elder"]
    profession = entity.get("job")
    if profession in NPC_SPRITES:
        return NPC_SPRITES[profession]
    char = str(entity.get("ch", "?"))
    if char == "v":
        return NPC_SPRITES["resident"]
    if char == "f":
        return NPC_SPRITES["crop_farmer"]
    return f"entity_{char}"


def _draw_person(image: pygame.Surface, role: str) -> None:
    """Draw compact humanoid sprites with role-specific clothes and equipment."""
    palettes = {
        "player": ((48, 83, 145), (30, 47, 76), (105, 177, 218), (63, 43, 34)),
        "npc_resident": ((62, 128, 111), (43, 82, 74), (210, 169, 107), (75, 47, 34)),
        "npc_farmer": ((106, 143, 65), (66, 98, 48), (224, 183, 105), (87, 54, 34)),
        "npc_herder": ((151, 105, 61), (94, 65, 43), (196, 145, 96), (70, 45, 32)),
        "npc_trader": ((121, 76, 151), (72, 48, 100), (225, 180, 116), (58, 39, 35)),
        "npc_guard": ((83, 109, 139), (48, 64, 88), (171, 184, 194), (45, 41, 39)),
        "npc_elder": ((91, 72, 127), (55, 46, 85), (219, 198, 158), (224, 224, 211)),
        "bandit": ((74, 67, 65), (36, 37, 43), (186, 132, 92), (28, 28, 33)),
        "goblin": ((67, 133, 76), (83, 62, 48), (87, 46, 39), (45, 49, 33)),
        "goblin_king": ((70, 112, 76), (104, 45, 48), (205, 164, 63), (44, 36, 33)),
    }
    tunic, shade, skin, hair = palettes[role]
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(
        image, color, (x, y, w, h)
    )

    # Legs, boots, arms and tunic create a readable standing silhouette.
    p((73, 65, 58), 5, 12, 2, 3)
    p((73, 65, 58), 9, 12, 2, 3)
    p((39, 35, 35), 4, 14, 3, 2)
    p((39, 35, 35), 9, 14, 3, 2)
    p(shade, 3, 8, 2, 4)
    p(shade, 11, 8, 2, 4)
    p(tunic, 4, 7, 8, 6)
    p(shade, 4, 11, 8, 2)
    p((226, 190, 126), 7, 9, 2, 1)  # belt buckle
    p(skin, 5, 3, 6, 5)
    p(hair, 5, 1, 6, 3)
    p((37, 33, 31), 6, 5, 1, 1)
    p((37, 33, 31), 9, 5, 1, 1)
    p((111, 66, 48), 7, 7, 2, 1)

    if role == "player":
        p((60, 111, 174), 5, 7, 6, 2)
        p((213, 220, 217), 12, 7, 1, 6)
        p((213, 220, 217), 11, 6, 3, 1)
        p((108, 74, 48), 12, 12, 2, 2)
    elif role == "npc_resident":
        p((183, 121, 82), 6, 1, 4, 1)
        p((236, 198, 138), 5, 8, 1, 2)
    elif role == "npc_farmer":
        p((189, 147, 72), 3, 1, 10, 2)
        p((220, 184, 104), 5, 0, 6, 2)
        p((104, 74, 44), 8, 9, 1, 3)  # wooden pitchfork handle
        p((185, 157, 96), 7, 8, 3, 1)
        p((185, 157, 96), 7, 7, 1, 2)
    elif role == "npc_herder":
        p((123, 78, 47), 2, 2, 12, 2)
        p((171, 116, 69), 4, 1, 8, 2)
        p((222, 199, 151), 5, 8, 6, 2)  # wool/leather apron
        p((108, 75, 45), 12, 8, 2, 5)  # crook
        p((108, 75, 45), 11, 8, 3, 1)
    elif role == "npc_trader":
        p((226, 180, 76), 4, 7, 2, 5)
        p((226, 180, 76), 10, 7, 2, 5)
        p((96, 65, 131), 3, 2, 10, 2)  # hood/cap
        p((240, 205, 101), 11, 10, 3, 3)  # coin pouch
        p((248, 216, 130), 12, 11, 1, 1)
    elif role == "npc_guard":
        p((158, 177, 194), 4, 1, 8, 3)
        p((83, 105, 128), 5, 0, 6, 2)
        p((202, 214, 220), 6, 8, 4, 2)
        p((155, 57, 56), 4, 8, 2, 4)  # shield
        p((190, 198, 203), 3, 8, 1, 4)
        p((181, 190, 197), 13, 2, 1, 12)  # spear
        p((181, 190, 197), 12, 2, 3, 2)
    elif role == "npc_elder":
        # Tall hood, long pale beard, robe and walking staff.
        p((74, 57, 112), 3, 1, 10, 4)
        p((220, 218, 196), 6, 6, 4, 5)
        p((231, 225, 205), 5, 8, 6, 4)
        p((133, 103, 72), 13, 4, 1, 11)
        p((184, 150, 94), 12, 3, 3, 2)
        p((226, 191, 112), 7, 11, 2, 1)
    elif role == "bandit":
        p((34, 34, 41), 4, 1, 8, 4)
        p((35, 35, 42), 5, 5, 6, 2)  # face mask
        p((202, 176, 141), 6, 4, 1, 1)
        p((202, 176, 141), 9, 4, 1, 1)
        p((187, 187, 178), 13, 8, 1, 6)  # dagger
        p((112, 78, 49), 12, 12, 3, 2)
    elif role == "goblin":
        # Long pointed ears and a broad green head differentiate goblins.
        pygame.draw.polygon(image, (67, 133, 76), [(5, 4), (1, 2), (3, 7)])
        pygame.draw.polygon(image, (67, 133, 76), [(11, 4), (15, 2), (13, 7)])
        p((76, 147, 82), 5, 1, 6, 6)
        p((244, 204, 86), 6, 4)
        p((244, 204, 86), 9, 4)
        p((96, 56, 43), 6, 7, 4, 1)
        p((123, 79, 52), 3, 8, 2, 3)
        p((123, 79, 52), 11, 8, 2, 3)
    elif role == "goblin_king":
        pygame.draw.polygon(image, (69, 133, 77), [(5, 4), (1, 2), (3, 7)])
        pygame.draw.polygon(image, (69, 133, 77), [(11, 4), (15, 2), (13, 7)])
        p((76, 147, 82), 5, 1, 6, 6)
        p((239, 193, 63), 4, 0, 2, 3)
        p((239, 193, 63), 7, 0, 2, 3)
        p((239, 193, 63), 10, 0, 2, 3)
        p((239, 193, 63), 6, 4)
        p((239, 193, 63), 9, 4)
        p((135, 43, 48), 3, 7, 10, 7)
        p((212, 174, 79), 4, 9, 8, 2)
        p((205, 205, 195), 13, 8, 2, 6)


def _draw_animal(image: pygame.Surface, species: str) -> None:
    """Draw species-specific silhouettes rather than recolouring one person."""
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(
        image, color, (x, y, w, h)
    )
    dark = (48, 43, 39)

    if species == "rat":
        pygame.draw.ellipse(image, (111, 111, 119), (3, 7, 9, 6))
        pygame.draw.ellipse(image, (151, 148, 151), (7, 6, 6, 5))
        p((183, 142, 145), 12, 8, 2, 2)
        pygame.draw.line(image, (177, 119, 119), (4, 11), (1, 14), 1)
        p(dark, 10, 7)
    elif species == "wolf":
        pygame.draw.polygon(image, (115, 126, 134), [(2, 8), (5, 5), (11, 6), (14, 9), (11, 13), (4, 12)])
        pygame.draw.polygon(image, (147, 155, 158), [(9, 6), (12, 3), (15, 5), (14, 10)])
        p((178, 177, 160), 12, 8, 3, 2)
        p(dark, 13, 6)
        pygame.draw.line(image, (76, 84, 94), (3, 8), (1, 5), 2)
        for x in (5, 11):
            p((72, 78, 84), x, 11, 2, 4)
    elif species == "cow":
        pygame.draw.ellipse(image, (225, 221, 203), (2, 5, 12, 8))
        p((53, 52, 54), 4, 6, 3, 3)
        p((53, 52, 54), 9, 9, 3, 3)
        pygame.draw.ellipse(image, (225, 221, 203), (10, 3, 5, 5))
        pygame.draw.polygon(image, (199, 189, 156), [(11, 3), (10, 1), (12, 3)])
        pygame.draw.polygon(image, (199, 189, 156), [(14, 3), (15, 1), (15, 4)])
        p((205, 132, 137), 13, 6, 2, 2)
        for x in (4, 10):
            p((73, 61, 51), x, 12, 1, 3)
    elif species == "sheep":
        for x, y in ((3, 6), (5, 4), (8, 4), (10, 6), (5, 8), (8, 8)):
            pygame.draw.ellipse(image, (231, 228, 211), (x, y, 5, 5))
        pygame.draw.ellipse(image, (194, 166, 139), (11, 6, 4, 5))
        p(dark, 12, 7)
        p((218, 183, 153), 14, 9, 2, 1)
        for x in (5, 10):
            p((98, 75, 60), x, 12, 1, 3)
    elif species == "chicken":
        pygame.draw.ellipse(image, (236, 231, 211), (3, 6, 10, 7))
        pygame.draw.ellipse(image, (236, 231, 211), (8, 3, 6, 6))
        p((181, 57, 53), 9, 1, 2, 2)
        p((181, 57, 53), 12, 2)
        pygame.draw.polygon(image, (235, 167, 55), [(13, 5), (16, 6), (13, 7)])
        p(dark, 12, 4)
        p((223, 169, 57), 6, 12, 1, 3)
        p((223, 169, 57), 10, 12, 1, 3)
        pygame.draw.polygon(image, (209, 207, 190), [(3, 7), (0, 4), (1, 9)])
    elif species == "rabbit":
        pygame.draw.ellipse(image, (213, 204, 183), (3, 8, 10, 6))
        pygame.draw.ellipse(image, (231, 222, 202), (8, 5, 6, 6))
        p((198, 187, 171), 8, 0, 2, 7)
        p((198, 187, 171), 11, 1, 2, 6)
        p((46, 40, 39), 12, 7)
        p((218, 126, 134), 13, 9)
        pygame.draw.circle(image, (239, 234, 223), (3, 12), 2)
    elif species == "deer":
        pygame.draw.ellipse(image, (166, 112, 70), (2, 7, 10, 6))
        pygame.draw.ellipse(image, (177, 126, 79), (9, 4, 5, 6))
        pygame.draw.polygon(image, (177, 126, 79), [(11, 4), (10, 1), (12, 3)])
        pygame.draw.polygon(image, (177, 126, 79), [(13, 4), (15, 1), (15, 5)])
        p((50, 41, 35), 13, 6)
        pygame.draw.line(image, (107, 79, 52), (11, 2), (9, 0), 1)
        pygame.draw.line(image, (107, 79, 52), (11, 2), (12, 0), 1)
        for x in (4, 9):
            p((104, 72, 48), x, 12, 1, 3)
    elif species == "fox":
        pygame.draw.polygon(image, (198, 98, 43), [(2, 8), (6, 5), (11, 6), (14, 9), (10, 13), (4, 12)])
        pygame.draw.polygon(image, (222, 125, 55), [(10, 6), (12, 2), (15, 5), (15, 10)])
        pygame.draw.polygon(image, (245, 235, 214), [(12, 8), (16, 8), (14, 11), (11, 10)])
        pygame.draw.polygon(image, (230, 229, 215), [(2, 8), (0, 5), (1, 12), (5, 12)])
        p(dark, 13, 6)
        for x in (5, 10):
            p((99, 62, 43), x, 11, 1, 4)
    elif species == "boar":
        pygame.draw.ellipse(image, (114, 75, 49), (2, 6, 12, 8))
        pygame.draw.ellipse(image, (138, 91, 57), (10, 5, 5, 6))
        p((223, 205, 164), 13, 9, 3, 2)
        pygame.draw.polygon(image, (225, 212, 183), [(11, 9), (12, 12), (13, 9)])
        pygame.draw.polygon(image, (225, 212, 183), [(14, 9), (15, 12), (15, 9)])
        p(dark, 13, 7)
        for x in (4, 10):
            p((66, 49, 39), x, 12, 1, 3)
    elif species == "bear":
        pygame.draw.ellipse(image, (112, 75, 51), (2, 4, 12, 11))
        pygame.draw.ellipse(image, (133, 91, 61), (8, 2, 7, 8))
        pygame.draw.circle(image, (133, 91, 61), (9, 3), 2)
        pygame.draw.circle(image, (133, 91, 61), (14, 3), 2)
        pygame.draw.ellipse(image, (198, 154, 113), (11, 7, 4, 3))
        p(dark, 12, 5)
        for x in (4, 11):
            p((75, 51, 38), x, 12, 2, 3)
    elif species == "snake":
        pygame.draw.line(image, (74, 143, 78), (2, 13), (5, 10), 3)
        pygame.draw.line(image, (74, 143, 78), (5, 10), (9, 12), 3)
        pygame.draw.line(image, (74, 143, 78), (9, 12), (11, 8), 3)
        pygame.draw.ellipse(image, (91, 162, 87), (9, 4, 6, 5))
        p((223, 200, 91), 12, 5)
        p(dark, 14, 5)
        p((211, 70, 75), 15, 7)
    else:
        # Unknown species stays a clear, neutral fallback instead of a person.
        pygame.draw.ellipse(image, (126, 126, 126), (3, 5, 10, 9))


def _draw_chest(image: pygame.Surface) -> None:
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(
        image, color, (x, y, w, h)
    )
    p((88, 53, 35), 2, 7, 12, 7)
    p((153, 93, 49), 2, 6, 12, 4)
    p((187, 125, 67), 3, 5, 10, 3)
    p((217, 177, 97), 7, 7, 2, 7)
    p((231, 207, 139), 7, 9, 2, 2)
    p((55, 45, 39), 2, 13, 12, 2)


def _draw_caravan(image: pygame.Surface) -> None:
    """A pack horse silhouette marks the travelling merchant caravan."""
    pygame.draw.ellipse(image, (130, 82, 49), (2, 7, 11, 6))
    pygame.draw.polygon(image, (143, 92, 56), [(9, 8), (11, 3), (14, 3), (15, 8)])
    pygame.draw.polygon(image, (83, 53, 39), [(12, 3), (12, 1), (14, 3)])
    pygame.draw.polygon(image, (98, 60, 44), [(3, 8), (0, 5), (1, 11)])
    for x in (4, 10):
        pygame.draw.rect(image, (76, 52, 39), (x, 12, 2, 3))
    pygame.draw.rect(image, (105, 67, 129), (4, 4, 7, 5))
    pygame.draw.rect(image, (224, 179, 81), (5, 5, 5, 2))
    pygame.draw.rect(image, (224, 179, 81), (8, 7, 2, 2))


def make_sprite(kind: str, *, frame: int = 0) -> pygame.Surface:
    image = pygame.Surface((16, 16), pygame.SRCALPHA)
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(image, color, (x, y, w, h))

    if kind in ("player", *NPC_SPRITES.values(), "npc_resident",
                "npc_farmer", "npc_herder", "npc_trader", "npc_guard",
                "entity_b", "entity_g", "entity_G"):
        role = {
            "player": "player",
            "npc_resident": "npc_resident",
            "npc_farmer": "npc_farmer",
            "npc_herder": "npc_herder",
            "npc_trader": "npc_trader",
            "npc_guard": "npc_guard",
            "npc_elder": "npc_elder",
            "entity_b": "bandit",
            "entity_g": "goblin",
            "entity_G": "goblin_king",
        }[kind]
        _draw_person(image, role)
    elif kind == "elder":
        _draw_person(image, "npc_elder")
    elif kind == "entity_caravan":
        _draw_caravan(image)
    elif kind == "entity_C":
        _draw_chest(image)
    elif kind.startswith("entity_"):
        species = {
            "entity_r": "rat", "entity_w": "wolf",
            "entity_c": "cow", "entity_o": "sheep", "entity_h": "chicken",
            "entity_k": "rabbit", "entity_d": "deer", "entity_e": "fox",
            "entity_p": "boar", "entity_z": "bear", "entity_s": "snake",
        }.get(kind, "unknown")
        _draw_animal(image, species)
    elif kind == "grass":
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
    if int(frame) % 2:
        # Shift only the lower silhouette by one pixel: a crisp, pixel-art
        # step pose that works for humanoids and quadrupeds alike.
        lower_body = image.subsurface((0, 10, 16, 6)).copy()
        image.fill((0, 0, 0, 0), (0, 10, 16, 6))
        image.blit(lower_body, (1, 10))
    return image
