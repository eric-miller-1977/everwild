"""Original 16x16 pixel-art sprites for the experimental Pygame client.

Character sprites are deliberately procedural: every role/species has its own
silhouette and palette, and the renderer can later swap this API for PNG atlases.
"""
from __future__ import annotations

import pygame

TILE_COLORS = {
    "grass": (76, 132, 72), "tree": (49, 105, 59),
    "rock": (111, 119, 117), "cave": (47, 48, 57),
    "water": (49, 111, 145), "house": (174, 119, 75),
    "door": (139, 67, 49), "road": (177, 143, 96),
    "floor": (105, 98, 84), "stairs_down": (72, 76, 77),
    "stairs_up": (164, 157, 139), "dirt": (125, 83, 55),
    "farmland": (100, 69, 49), "fence": (184, 132, 76),
    "fence_gate": (184, 132, 76), "cave_floor": (104, 100, 87),
    "dungeon_floor": (76, 77, 75), "mountain_rock": (59, 69, 65),
    "dungeon_wall": (43, 50, 56), "house_wall": (150, 104, 66),
    "forest_floor": (57, 91, 57), "path": (164, 126, 83),
    "region_gate": (127, 125, 163), "city_wall": (126, 132, 133),
    "city_tower": (141, 145, 138), "city_gate": (148, 111, 68),
    "snow": (205, 224, 231),
    "snow_tree": (80, 120, 130), "ice": (118, 184, 202),
    "sand": (218, 190, 128), "dune": (192, 157, 96),
    "desert_rock": (145, 103, 67), "mud": (91, 91, 62),
    "swamp_water": (45, 83, 76), "reeds": (97, 117, 65),
    "swamp_tree": (49, 76, 54), "low_object": (137, 111, 82), "snow_path": (164, 190, 197),
    "sand_path": (159, 119, 68), "mud_path": (113, 91, 61),
}

NPC_SPRITES = {
    "elder": "npc_elder",
    "guard": "npc_guard",
    "crop_farmer": "npc_farmer",
    "herder": "npc_herder",
    "trader": "npc_trader",
    "resident": "npc_resident",
    "north_hunter": "npc_north_hunter",
    "north_trader": "npc_north_trader",
    "desert_guide": "npc_desert_guide",
    "desert_trader": "npc_desert_trader",
    "swamp_herbalist": "npc_swamp_herbalist",
    "swamp_fisher": "npc_swamp_fisher",
    "city_weapon_merchant": "npc_city_weapon_merchant",
    "city_armor_merchant": "npc_city_armor_merchant",
    "city_food_merchant": "npc_city_food_merchant",
    "city_material_merchant": "npc_city_material_merchant",
    "city_tool_merchant": "npc_city_tool_merchant",
    "city_general_merchant": "npc_city_general_merchant",
    "city_guard": "npc_city_guard",
    "city_captain": "npc_city_captain",
    "city_gate_guard": "npc_city_gate_guard",
    "city_clerk": "npc_city_clerk",
    "city_magistrate": "npc_city_magistrate",
    "city_scribe": "npc_city_scribe",
    "city_blacksmith": "npc_city_blacksmith",
    "city_carpenter": "npc_city_carpenter",
    "city_leatherworker": "npc_city_leatherworker",
    "city_alchemist": "npc_city_alchemist",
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
    if char == "m" and profession == "city_pet":
        coat = int(entity.get("coat_variant", 0)) % 8
        return f"entity_cat_{coat}"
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
        "bandit_archer": ((102, 91, 67), (48, 47, 42), (193, 143, 99), (39, 34, 30)),
        "bandit_brute": ((111, 69, 48), (59, 39, 35), (186, 132, 92), (33, 29, 29)),
        "bandit_chief": ((119, 78, 47), (64, 40, 37), (206, 150, 99), (43, 28, 26)),
        "goblin": ((67, 133, 76), (83, 62, 48), (87, 46, 39), (45, 49, 33)),
        "goblin_king": ((70, 112, 76), (104, 45, 48), (205, 164, 63), (44, 36, 33)),
        "north_hunter": ((111, 145, 157), (54, 83, 99), (215, 195, 164), (62, 69, 70)),
        "north_trader": ((148, 111, 83), (83, 63, 51), (226, 193, 153), (118, 103, 82)),
        "desert_guide": ((190, 143, 75), (113, 78, 43), (190, 142, 96), (66, 48, 35)),
        "desert_trader": ((163, 111, 53), (91, 58, 34), (202, 149, 97), (49, 41, 33)),
        "swamp_herbalist": ((87, 113, 72), (48, 71, 54), (190, 151, 105), (65, 58, 42)),
        "swamp_fisher": ((79, 112, 114), (43, 70, 76), (194, 154, 112), (61, 54, 43)),
        "city_weapon_merchant": ((112, 77, 57), (72, 48, 40), (216, 174, 128), (54, 39, 34)),
        "city_armor_merchant": ((105, 113, 121), (57, 65, 76), (218, 189, 151), (66, 55, 47)),
        "city_food_merchant": ((171, 116, 58), (105, 68, 37), (226, 187, 132), (81, 49, 31)),
        "city_material_merchant": ((121, 101, 69), (70, 62, 47), (199, 159, 112), (68, 49, 37)),
        "city_tool_merchant": ((88, 115, 105), (48, 75, 70), (204, 163, 117), (68, 48, 37)),
        "city_general_merchant": ((130, 83, 135), (72, 48, 91), (221, 178, 127), (61, 41, 39)),
        "city_guard": ((78, 105, 139), (43, 62, 91), (190, 159, 125), (49, 41, 38)),
        "city_captain": ((107, 125, 152), (51, 66, 98), (220, 185, 135), (51, 39, 34)),
        "city_gate_guard": ((86, 111, 128), (43, 61, 75), (195, 159, 121), (46, 39, 36)),
        "city_clerk": ((124, 95, 139), (73, 57, 91), (222, 183, 138), (71, 48, 40)),
        "city_magistrate": ((100, 71, 130), (55, 40, 83), (220, 190, 148), (70, 47, 39)),
        "city_scribe": ((93, 115, 127), (50, 73, 84), (212, 174, 134), (79, 57, 43)),
        "city_blacksmith": ((87, 83, 79), (45, 45, 48), (196, 152, 113), (55, 41, 35)),
        "city_carpenter": ((153, 111, 64), (91, 66, 42), (208, 164, 117), (75, 47, 33)),
        "city_leatherworker": ((132, 87, 58), (78, 50, 38), (201, 153, 111), (56, 43, 34)),
        "city_alchemist": ((77, 124, 102), (43, 78, 67), (211, 171, 133), (58, 47, 40)),
    }
    tunic, shade, skin, hair = palettes[role]
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(
        image, color, (x, y, w, h)
    )
    pygame.draw.ellipse(image, (27, 49, 32, 105), (2, 12, 12, 4))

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
    elif role == "bandit_archer":
        p((45, 42, 38), 4, 1, 8, 4)
        p((202, 176, 141), 6, 4, 1, 1)
        p((202, 176, 141), 9, 4, 1, 1)
        pygame.draw.arc(image, (122, 80, 48), (10, 5, 6, 10), 4.6, 1.5, 2)
        pygame.draw.line(image, (215, 196, 145), (13, 6), (13, 14), 1)
        pygame.draw.line(image, (188, 177, 148), (8, 10), (15, 7), 1)
    elif role == "bandit_brute":
        p((52, 39, 35), 3, 1, 10, 5)
        p((143, 91, 57), 2, 7, 3, 5)
        p((143, 91, 57), 11, 7, 3, 5)
        p((194, 174, 145), 13, 7, 2, 7)
        p((193, 143, 99), 4, 7, 8, 2)
    elif role == "bandit_chief":
        p((52, 36, 33), 4, 1, 8, 4)
        p((205, 164, 82), 4, 1, 8, 2)
        p((205, 164, 82), 6, 0, 4, 1)
        p((150, 53, 43), 3, 7, 10, 6)
        p((226, 189, 104), 6, 9, 4, 3)
        p((202, 176, 141), 13, 8, 1, 6)

    elif role.startswith("city_"):
        if role == "city_weapon_merchant":
            p((174, 179, 180), 12, 7, 2, 6)
            p((119, 78, 48), 11, 6, 4, 2)
            p((213, 203, 180), 4, 8, 2, 4)
        elif role == "city_armor_merchant":
            p((167, 183, 188), 4, 7, 8, 5)
            p((205, 215, 208), 6, 8, 4, 2)
            p((77, 87, 96), 4, 12, 8, 1)
        elif role == "city_food_merchant":
            p((229, 214, 185), 3, 8, 10, 4)
            p((178, 72, 51), 5, 7, 6, 2)
            p((214, 176, 105), 12, 8, 2, 4)
        elif role == "city_material_merchant":
            p((128, 85, 48), 2, 8, 3, 5)
            p((188, 139, 76), 2, 9, 3, 2)
            p((104, 72, 47), 11, 8, 3, 5)
        elif role == "city_tool_merchant" or role == "city_blacksmith":
            p((96, 67, 46), 12, 8, 2, 5)
            p((184, 190, 185), 11, 6, 4, 2)
            p((190, 149, 96), 4, 8, 8, 2)
        elif role == "city_general_merchant":
            p((231, 185, 88), 11, 10, 4, 4)
            p((245, 212, 132), 12, 11, 2, 1)
        elif role in {"city_guard", "city_gate_guard", "city_captain"}:
            p((166, 182, 194), 4, 1, 8, 3)
            p((74, 91, 117), 5, 0, 6, 2)
            p((193, 204, 209), 5, 8, 6, 3)
            p((157, 57, 51), 3, 8, 2, 4)
            p((189, 195, 194), 13, 2, 1, 12)
            if role == "city_captain":
                p((228, 190, 85), 5, 0, 6, 2)
                p((228, 190, 85), 4, 8, 2, 2)
        elif role in {"city_clerk", "city_magistrate", "city_scribe"}:
            p((229, 215, 180), 4, 8, 8, 4)
            p((174, 129, 77), 4, 1, 8, 2)
            p((228, 214, 177), 12, 9, 3, 4)
            if role == "city_magistrate":
                p((227, 184, 82), 6, 0, 4, 2)
                p((227, 184, 82), 7, 9, 2, 2)
            elif role == "city_scribe":
                pygame.draw.line(image, (224, 215, 190), (13, 4), (15, 1), 1)
        elif role == "city_carpenter":
            p((125, 84, 48), 2, 8, 3, 5)
            p((204, 176, 120), 4, 8, 8, 3)
            pygame.draw.line(image, (174, 187, 189), (12, 8), (15, 12), 2)
        elif role == "city_leatherworker":
            p((210, 168, 116), 3, 8, 10, 5)
            p((127, 80, 48), 4, 9, 8, 2)
        elif role == "city_alchemist":
            p((62, 142, 118), 11, 8, 4, 5)
            p((185, 219, 161), 12, 9, 2, 2)
            p((218, 224, 179), 12, 12, 2, 1)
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


def _draw_animal(image: pygame.Surface, species: str, variant: int = 0) -> None:
    """Draw species-specific silhouettes rather than recolouring one person."""
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(
        image, color, (x, y, w, h)
    )
    dark = (48, 43, 39)
    pygame.draw.ellipse(image, (27, 49, 32, 95), (2, 12, 13, 4))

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
    elif species == "cat":
        # Eight readable coat patterns.  The body silhouette stays consistent,
        # while patches, socks, facial blaze and tabby stripes make each coat
        # identifiable even at the native 16×16 sprite size.
        coats = (
            ((177, 105, 48), (218, 158, 83), (112, 65, 34), (240, 207, 157)),  # ginger
            ((120, 128, 139), (166, 173, 180), (69, 76, 88), (222, 220, 208)),  # blue-grey
            ((43, 43, 49), (65, 65, 73), (22, 23, 28), (220, 216, 201)),       # black
            ((222, 218, 207), (244, 239, 225), (135, 139, 147), (252, 247, 231)), # white
            ((42, 42, 47), (60, 60, 66), (24, 24, 29), (235, 230, 216)),       # tuxedo
            ((225, 225, 211), (243, 239, 222), (64, 61, 59), (250, 242, 221)), # calico base
            ((66, 52, 46), (91, 69, 57), (30, 29, 31), (221, 201, 175)),       # tortie
            ((208, 174, 122), (235, 209, 166), (122, 88, 60), (250, 231, 195)), # cream
        )
        body, head, shade, pale = coats[int(variant) % len(coats)]
        pygame.draw.ellipse(image, body, (2, 7, 10, 7))
        pygame.draw.ellipse(image, head, (8, 5, 7, 6))
        pygame.draw.polygon(image, head, [(9, 6), (9, 1), (12, 5)])
        pygame.draw.polygon(image, head, [(13, 5), (15, 1), (15, 7)])
        pygame.draw.polygon(image, pale, [(10, 3), (10, 1), (12, 4)])
        pygame.draw.line(image, shade, (3, 10), (0, 7), 2)
        p(shade, 13, 7)
        for x in (5, 10):
            p(shade, x, 12, 1, 3)
        pygame.draw.line(image, pale, (13, 9), (15, 8), 1)
        pattern = int(variant) % 8
        if pattern in (0, 1):
            stripe = (115, 66, 35) if pattern == 0 else (75, 82, 95)
            for sx, sy in ((4, 8), (7, 10), (10, 8)):
                pygame.draw.line(image, stripe, (sx, sy), (sx + 1, sy + 2), 1)
            pygame.draw.line(image, stripe, (10, 6), (11, 5), 1)
        elif pattern == 2:
            p((226, 222, 210), 8, 10, 3, 3)
            p((226, 222, 210), 11, 8, 2, 2)
            p((226, 222, 210), 5, 12, 1, 2)
        elif pattern == 3:
            p((143, 147, 154), 9, 5, 3, 2)
            p((143, 147, 154), 2, 8, 3, 2)
            p((143, 147, 154), 13, 3, 2, 2)
            p((143, 147, 154), 3, 12, 1, 2)
        elif pattern == 4:
            p((232, 228, 214), 8, 10, 3, 3)
            p((232, 228, 214), 9, 5, 2, 2)
            p((232, 228, 214), 5, 12, 1, 2)
        elif pattern == 5:
            p((205, 116, 56), 3, 8, 3, 3)
            p((57, 55, 55), 7, 10, 3, 3)
            p((206, 117, 57), 12, 5, 2, 2)
            p((57, 55, 55), 13, 9, 2, 2)
        elif pattern == 6:
            p((191, 104, 52), 3, 8, 3, 2)
            p((185, 143, 89), 7, 11, 3, 2)
            p((198, 113, 60), 12, 5, 2, 2)
            p((181, 128, 71), 4, 12, 1, 2)
        elif pattern == 7:
            p((129, 89, 61), 9, 5, 2, 2)
            p((129, 89, 61), 13, 4, 2, 2)
            p((129, 89, 61), 3, 12, 1, 2)
        p((38, 32, 30), 13, 7)
    elif species == "dog":
        pygame.draw.ellipse(image, (157, 111, 70), (2, 7, 11, 7))
        pygame.draw.ellipse(image, (185, 139, 91), (8, 5, 7, 7))
        pygame.draw.polygon(image, (102, 68, 47), [(9, 6), (7, 2), (11, 4), (12, 7)])
        pygame.draw.polygon(image, (102, 68, 47), [(13, 6), (15, 3), (15, 8), (13, 9)])
        pygame.draw.ellipse(image, (219, 190, 153), (12, 8, 4, 3))
        pygame.draw.line(image, (112, 72, 49), (3, 9), (0, 6), 2)
        p(dark, 13, 6)
        for x in (5, 10):
            p((91, 63, 45), x, 12, 1, 3)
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


def _draw_grass(image: pygame.Surface, variant: int = 0) -> None:
    """Paint a softly varied meadow tile with small hand-placed pixel details."""
    palettes = (
        ((76, 132, 72), (104, 157, 80), (55, 105, 61)),
        ((81, 139, 75), (113, 164, 84), (60, 111, 63)),
        ((73, 128, 70), (101, 153, 78), (52, 100, 58)),
        ((84, 141, 78), (119, 168, 87), (63, 114, 65)),
    )
    base, light, shade = palettes[int(variant) % len(palettes)]
    image.fill(base)
    flecks = (
        ((1, 2), (5, 5), (12, 2), (9, 12), (3, 14), (14, 10)),
        ((3, 1), (10, 4), (14, 7), (6, 10), (1, 12), (11, 14)),
        ((2, 4), (7, 1), (13, 5), (4, 9), (12, 12), (7, 14)),
        ((1, 7), (5, 2), (10, 3), (14, 11), (7, 9), (2, 14)),
    )[int(variant) % 4]
    for index, (x, y) in enumerate(flecks):
        image.set_at((x, y), light if index % 2 == 0 else shade)
        if index % 3 == 0 and y < 14:
            image.set_at((x, y + 1), shade)
    # A couple of short grass blades break up the tiled, checkerboard feel.
    for x, y in ((2 + variant % 3, 8), (10, 6 + variant % 2)):
        image.set_at((x, y), light)
        image.set_at((x + 1, y - 1), light)
    if int(variant) == 2:
        # Rare tiny meadow flowers; their density stays intentionally low.
        for x, y, petal in ((4, 4, (231, 207, 143)), (13, 13, (230, 218, 175))):
            image.set_at((x, y), petal)
            image.set_at((x + 1, y), (239, 226, 177))
            image.set_at((x, y + 1), (239, 226, 177))
            image.set_at((x, y + 1), (222, 178, 91))


# Cardinal neighbour bits used to join walls and cliffs into continuous forms.
EDGE_N, EDGE_E, EDGE_S, EDGE_W = 1, 2, 4, 8


def _draw_stone_floor(image: pygame.Surface, variant: int = 0,
                      dungeon: bool = False) -> None:
    """A continuous stone surface with subtle, irregular seams and no grass underlay."""
    if dungeon:
        palettes = (
            ((68, 69, 68), (82, 82, 77), (54, 58, 59), (104, 99, 85)),
            ((64, 67, 68), (77, 80, 78), (50, 55, 59), (96, 94, 84)),
            ((72, 71, 66), (88, 85, 77), (57, 60, 59), (111, 101, 83)),
            ((66, 69, 65), (81, 82, 75), (52, 57, 56), (99, 99, 87)),
        )
    else:
        palettes = (
            ((104, 100, 87), (125, 119, 101), (81, 82, 76), (148, 137, 111)),
            ((99, 98, 87), (119, 116, 99), (76, 79, 73), (143, 133, 108)),
            ((110, 104, 89), (132, 123, 101), (85, 84, 76), (153, 139, 111)),
            ((101, 99, 91), (121, 117, 103), (79, 81, 76), (144, 135, 115)),
        )
    base, light, shade, sparkle = palettes[int(variant) % 4]
    image.fill(base)
    patterns = (
        (((1, 5), (7, 2), (14, 6)), ((4, 11), (10, 9), (13, 14))),
        (((3, 2), (11, 4), (6, 7)), ((1, 12), (9, 13), (14, 10))),
        (((2, 8), (8, 3), (13, 5)), ((5, 13), (11, 11), (14, 14))),
        (((1, 3), (6, 6), (12, 2)), ((3, 13), (9, 10), (14, 12))),
    )
    seams, flecks = patterns[int(variant) % 4]
    for index, (x, y) in enumerate(seams):
        image.set_at((x, y), shade)
        if x + 1 < 16:
            image.set_at((x + 1, y), light)
        if y + 1 < 16 and index != 1:
            image.set_at((x, y + 1), base)
    for index, (x, y) in enumerate(flecks):
        image.set_at((x, y), sparkle if index == 0 else light)
        if index == 2:
            image.set_at((x, y - 1), shade)
    if variant in (1, 3):
        pygame.draw.line(image, shade, (4, 4), (5, 5), 1)
        pygame.draw.line(image, light, (5, 5), (6, 5), 1)
    else:
        pygame.draw.line(image, shade, (10, 6), (11, 7), 1)
        pygame.draw.line(image, light, (11, 7), (12, 7), 1)


def _draw_rock_wall(image: pygame.Surface, edge_mask: int,
                    variant: int = 0, dungeon: bool = False) -> None:
    """Draw connected solid cliff/wall cells with bevels only on exposed edges."""
    if dungeon:
        palettes = (
            ((37, 44, 50), (52, 61, 66), (28, 34, 41), (82, 91, 91)),
            ((40, 47, 53), (56, 64, 68), (30, 36, 43), (87, 94, 92)),
            ((34, 42, 48), (49, 58, 64), (26, 32, 39), (77, 87, 89)),
            ((39, 46, 51), (54, 62, 66), (29, 35, 41), (84, 90, 88)),
        )
    else:
        palettes = (
            ((51, 62, 57), (70, 82, 74), (35, 44, 42), (102, 113, 93)),
            ((55, 65, 59), (75, 86, 76), (38, 47, 43), (109, 116, 96)),
            ((47, 58, 55), (67, 78, 71), (32, 41, 39), (98, 108, 91)),
            ((54, 63, 58), (73, 83, 75), (37, 45, 42), (106, 113, 94)),
        )
    base, facet, shadow, highlight = palettes[int(variant) % 4]
    image.fill(base)
    shapes = (
        [(1, 2), (7, 1), (12, 3), (14, 8), (10, 12), (3, 11), (1, 7)],
        [(2, 1), (10, 2), (14, 6), (12, 11), (6, 14), (2, 10)],
        [(1, 4), (5, 1), (12, 2), (15, 7), (11, 13), (4, 12)],
        [(3, 1), (11, 1), (14, 5), (13, 11), (7, 14), (2, 9)],
    )
    pygame.draw.polygon(image, facet, shapes[int(variant) % 4])
    pygame.draw.polygon(image, shadow,
                        [(3, 8), (7, 6), (13, 8), (12, 12), (6, 14), (2, 11)])
    for x, y in ((4, 4), (9, 3), (12, 6), (6, 10), (10, 12)):
        image.set_at((x, y), highlight if (x + variant) % 2 else base)
    if not edge_mask & EDGE_N:
        pygame.draw.line(image, shadow, (0, 0), (15, 0), 2)
        pygame.draw.line(image, highlight, (1, 2), (14, 2), 1)
    if not edge_mask & EDGE_E:
        pygame.draw.line(image, shadow, (15, 0), (15, 15), 2)
        pygame.draw.line(image, highlight, (13, 1), (13, 14), 1)
    if not edge_mask & EDGE_S:
        pygame.draw.line(image, shadow, (0, 15), (15, 15), 2)
        pygame.draw.line(image, highlight, (1, 13), (14, 13), 1)
    if not edge_mask & EDGE_W:
        pygame.draw.line(image, shadow, (0, 0), (0, 15), 2)
        pygame.draw.line(image, highlight, (2, 1), (2, 14), 1)


def _draw_house_wall(image: pygame.Surface, edge_mask: int,
                     variant: int = 0) -> None:
    """A continuous timber-and-plaster wall segment, never a miniature house."""
    wood_dark = (91, 57, 39)
    wood = (139, 88, 52)
    wood_light = (184, 126, 73)
    plaster = (188, 151, 105)
    plaster_light = (211, 177, 128)
    image.fill(wood_dark)
    horizontal = bool(edge_mask & EDGE_E and edge_mask & EDGE_W)
    vertical = bool(edge_mask & EDGE_N and edge_mask & EDGE_S)
    if horizontal:
        pygame.draw.rect(image, wood, (0, 1, 16, 14))
        pygame.draw.rect(image, plaster, (0, 4, 16, 8))
        pygame.draw.line(image, wood_dark, (0, 3), (15, 3), 1)
        pygame.draw.line(image, wood_light, (0, 4), (15, 4), 1)
        pygame.draw.line(image, wood_dark, (0, 11), (15, 11), 1)
        pygame.draw.line(image, wood_light, (0, 12), (15, 12), 1)
        image.set_at((4 + variant * 2, 7), plaster_light)
        image.set_at((10, 9 - variant % 2), (173, 135, 94))
    elif vertical:
        pygame.draw.rect(image, wood, (1, 0, 14, 16))
        pygame.draw.rect(image, plaster, (4, 0, 8, 16))
        pygame.draw.line(image, wood_dark, (3, 0), (3, 15), 1)
        pygame.draw.line(image, wood_light, (4, 0), (4, 15), 1)
        pygame.draw.line(image, wood_dark, (11, 0), (11, 15), 1)
        pygame.draw.line(image, wood_light, (12, 0), (12, 15), 1)
        image.set_at((7, 4 + variant * 2), plaster_light)
    else:
        pygame.draw.rect(image, wood, (1, 1, 14, 14))
        pygame.draw.rect(image, plaster, (4, 4, 8, 8))
        pygame.draw.rect(image, wood_light, (2, 2, 12, 1))
        pygame.draw.rect(image, wood_dark, (2, 13, 12, 1))
        image.set_at((7, 7 + variant % 2), plaster_light)
    if not edge_mask & EDGE_N:
        pygame.draw.line(image, (54, 39, 31), (0, 0), (15, 0), 2)
        pygame.draw.line(image, wood_light, (1, 2), (14, 2), 1)
    if not edge_mask & EDGE_E:
        pygame.draw.line(image, (54, 39, 31), (15, 0), (15, 15), 2)
        pygame.draw.line(image, wood_light, (13, 1), (13, 14), 1)
    if not edge_mask & EDGE_S:
        pygame.draw.line(image, (54, 39, 31), (0, 15), (15, 15), 2)
        pygame.draw.line(image, wood_light, (1, 13), (14, 13), 1)
    if not edge_mask & EDGE_W:
        pygame.draw.line(image, (54, 39, 31), (0, 0), (0, 15), 2)
        pygame.draw.line(image, wood_light, (2, 1), (2, 14), 1)


def _draw_house_door(image: pygame.Surface, side: str) -> None:
    """Doorway integrated into the wall plane, with its threshold on the outside."""
    wall_mask = EDGE_E | EDGE_W if side in ("n", "s") else EDGE_N | EDGE_S
    _draw_house_wall(image, wall_mask, 0)
    dark = (46, 35, 29)
    wood = (113, 67, 42)
    wood_light = (181, 121, 65)
    if side == "s":
        pygame.draw.rect(image, dark, (4, 8, 8, 8))
        pygame.draw.rect(image, wood_light, (3, 7, 10, 2))
        pygame.draw.rect(image, wood, (5, 9, 6, 5))
        pygame.draw.line(image, wood_light, (6, 10), (6, 13), 1)
        pygame.draw.line(image, (214, 171, 100), (4, 14), (11, 14), 1)
    elif side == "n":
        pygame.draw.rect(image, dark, (4, 0, 8, 8))
        pygame.draw.rect(image, wood_light, (3, 6, 10, 2))
        pygame.draw.rect(image, wood, (5, 2, 6, 5))
        pygame.draw.line(image, wood_light, (6, 2), (6, 5), 1)
        pygame.draw.line(image, (214, 171, 100), (4, 1), (11, 1), 1)
    elif side == "e":
        pygame.draw.rect(image, dark, (8, 4, 8, 8))
        pygame.draw.rect(image, wood_light, (7, 3, 2, 10))
        pygame.draw.rect(image, wood, (9, 5, 5, 6))
        pygame.draw.line(image, wood_light, (10, 6), (13, 6), 1)
        pygame.draw.line(image, (214, 171, 100), (14, 4), (14, 11), 1)
    else:
        pygame.draw.rect(image, dark, (0, 4, 8, 8))
        pygame.draw.rect(image, wood_light, (7, 3, 2, 10))
        pygame.draw.rect(image, wood, (2, 5, 5, 6))
        pygame.draw.line(image, wood_light, (2, 6), (5, 6), 1)
        pygame.draw.line(image, (214, 171, 100), (1, 4), (1, 11), 1)


def _draw_forest_ground(image: pygame.Surface, variant: int = 0) -> None:
    """Leaf-litter and moss floor for dense woodland, kept distinct from meadow grass."""
    palettes = (
        ((57, 91, 57), (77, 111, 65), (42, 73, 49), (105, 118, 70)),
        ((60, 94, 59), (82, 115, 69), (44, 77, 49), (111, 121, 75)),
        ((53, 86, 55), (73, 105, 62), (39, 68, 46), (99, 113, 69)),
        ((63, 96, 60), (86, 119, 70), (47, 78, 50), (119, 126, 78)),
    )
    base, leaf, shadow, moss = palettes[int(variant) % 4]
    image.fill(base)
    leaves = (
        ((2, 3), (7, 6), (12, 2), (4, 12), (13, 13), (9, 10)),
        ((3, 2), (11, 5), (6, 9), (1, 13), (13, 11), (8, 14)),
        ((1, 6), (5, 2), (10, 4), (14, 8), (4, 13), (11, 14)),
        ((2, 2), (8, 4), (13, 5), (5, 8), (1, 12), (11, 13)),
    )[int(variant) % 4]
    for index, (x, y) in enumerate(leaves):
        image.set_at((x, y), leaf if index % 2 == 0 else shadow)
        if index in (1, 4):
            image.set_at((x + 1, y), moss)
    # Low contrast patches of moss break up large areas without looking noisy.
    pygame.draw.line(image, moss, (2, 10), (4, 9), 1)
    if variant % 2:
        pygame.draw.line(image, shadow, (10, 2), (12, 3), 1)
    if variant == 3:
        # One tiny mushroom cluster, intentionally rare.
        image.set_at((6, 5), (219, 190, 143))
        image.set_at((7, 5), (231, 207, 164))
        image.set_at((6, 6), (225, 216, 181))
        image.set_at((6, 7), (166, 136, 91))


def _draw_tree(image: pygame.Surface, variant: int = 0) -> None:
    """Four readable top-down woodland silhouettes with a shared art direction."""
    _draw_forest_ground(image, variant)
    pygame.draw.ellipse(image, (24, 47, 35, 135), (0, 9, 16, 6))
    if variant % 4 == 1:
        # Pine: stepped triangular tiers, darkest at the outer silhouette.
        pygame.draw.rect(image, (91, 62, 40), (7, 9, 3, 6))
        pygame.draw.polygon(image, (27, 65, 48), [
            (8, 0), (4, 5), (6, 5), (2, 9), (5, 9), (1, 13),
            (15, 13), (11, 9), (14, 9), (10, 5), (12, 5),
        ])
        pygame.draw.polygon(image, (46, 103, 67), [
            (8, 2), (5, 6), (7, 6), (3, 10), (8, 11), (13, 10), (9, 6), (11, 6),
        ])
        pygame.draw.line(image, (111, 151, 82), (8, 3), (8, 7), 1)
        pygame.draw.line(image, (111, 151, 82), (5, 10), (7, 10), 1)
    elif variant % 4 == 3:
        # Birch: pale segmented trunk beneath a loose crown.
        pygame.draw.rect(image, (198, 184, 143), (7, 7, 3, 8))
        pygame.draw.line(image, (75, 65, 49), (7, 9), (9, 9), 1)
        pygame.draw.line(image, (75, 65, 49), (7, 12), (9, 12), 1)
        pygame.draw.polygon(image, (37, 82, 55), [
            (3, 7), (2, 4), (5, 1), (9, 1), (13, 4), (14, 8),
            (11, 11), (5, 11),
        ])
        pygame.draw.polygon(image, (80, 135, 72), [
            (4, 5), (7, 2), (11, 3), (12, 6), (9, 9), (5, 8),
        ])
        for x, y in ((5, 5), (10, 4), (8, 7), (12, 8)):
            image.set_at((x, y), (143, 171, 91))
    else:
        # Broadleaf oak / maple crown with several overlapping lobes.
        pygame.draw.rect(image, (101, 64, 39), (7, 8, 3, 7))
        pygame.draw.polygon(image, (28, 70, 46), [
            (2, 7), (1, 4), (4, 2), (6, 1), (9, 1), (13, 3),
            (15, 7), (13, 11), (9, 13), (4, 12),
        ])
        pygame.draw.polygon(image, (48, 112, 61), [
            (3, 6), (4, 3), (7, 2), (10, 3), (13, 5), (12, 9),
            (9, 11), (5, 10),
        ])
        pygame.draw.ellipse(image, (86, 145, 70), (4, 2, 7, 5))
        if variant % 4 == 2:
            # Autumn-tinted tree, still within the woodland palette.
            pygame.draw.polygon(image, (135, 128, 59), [
                (8, 3), (12, 4), (14, 7), (12, 10), (9, 8),
            ])
            image.set_at((10, 5), (194, 154, 73))
        else:
            for x, y in ((4, 6), (8, 3), (11, 7), (7, 9)):
                image.set_at((x, y), (130, 164, 81))
    image.set_at((8, 13), (133, 86, 49))


def _draw_path(image: pygame.Surface, edge_mask: int, variant: int = 0) -> None:
    """Build a continuous footpath from connected arms, with grassy verges."""
    _draw_grass(image, variant)
    dark = (100, 72, 49)
    soil = ((164, 126, 83), (157, 121, 81), (170, 132, 88), (153, 118, 80))[variant % 4]
    light = (198, 160, 111)

    # Dark edging first, then a compact warm dirt track over it.
    pygame.draw.ellipse(image, dark, (2, 2, 12, 12))
    pygame.draw.ellipse(image, soil, (3, 3, 10, 10))
    arms = (
        (EDGE_N, (3, 0, 10, 9), (5, 0, 6, 9)),
        (EDGE_E, (7, 3, 9, 10), (7, 5, 9, 6)),
        (EDGE_S, (3, 7, 10, 9), (5, 7, 6, 9)),
        (EDGE_W, (0, 3, 9, 10), (0, 5, 9, 6)),
    )
    for bit, outer, inner in arms:
        if edge_mask & bit:
            pygame.draw.rect(image, dark, outer)
            pygame.draw.rect(image, soil, inner)

    # Subtle gravel, pressed earth and a few warm flecks.
    specks = (
        ((4, 5), (10, 8), (7, 11)),
        ((5, 4), (11, 7), (8, 12)),
        ((3, 8), (9, 5), (12, 10)),
        ((5, 10), (8, 4), (12, 7)),
    )[variant % 4]
    for x, y in specks:
        image.set_at((x, y), light)
    image.set_at((6 + variant % 3, 7), (125, 91, 60))


def _draw_fence(image: pygame.Surface, edge_mask: int, variant: int = 0,
                gate: bool = False) -> None:
    """Connected wooden rails; posts appear at ends and junctions, not every cell."""
    _draw_grass(image, variant)
    dark = (83, 54, 37)
    wood = (154, 104, 61)
    highlight = (211, 158, 94)
    horizontal = bool(edge_mask & EDGE_E or edge_mask & EDGE_W)
    vertical = bool(edge_mask & EDGE_N or edge_mask & EDGE_S)
    if horizontal:
        pygame.draw.rect(image, dark, (0, 5, 16, 3))
        pygame.draw.rect(image, wood, (0, 5, 16, 2))
        pygame.draw.rect(image, dark, (0, 10, 16, 3))
        pygame.draw.rect(image, wood, (0, 10, 16, 2))
        pygame.draw.line(image, highlight, (0, 5), (15, 5), 1)
    if vertical:
        pygame.draw.rect(image, dark, (5, 0, 3, 16))
        pygame.draw.rect(image, wood, (5, 0, 2, 16))
        pygame.draw.rect(image, dark, (10, 0, 3, 16))
        pygame.draw.rect(image, wood, (10, 0, 2, 16))
        pygame.draw.line(image, highlight, (5, 0), (5, 15), 1)
    # A post is visible where a run starts or ends. At a junction a single
    # central post ties all rails together.
    if not horizontal and not vertical:
        pygame.draw.rect(image, dark, (5, 3, 6, 11))
        pygame.draw.rect(image, wood, (6, 4, 4, 9))
    elif horizontal and not (edge_mask & EDGE_E and edge_mask & EDGE_W):
        pygame.draw.rect(image, dark, (6, 3, 4, 11))
        pygame.draw.rect(image, wood, (7, 4, 2, 9))
    elif vertical and not (edge_mask & EDGE_N and edge_mask & EDGE_S):
        pygame.draw.rect(image, dark, (3, 6, 11, 4))
        pygame.draw.rect(image, wood, (4, 7, 9, 2))
    if gate:
        pygame.draw.line(image, (69, 46, 33), (4, 5), (11, 12), 2)
        pygame.draw.rect(image, highlight, (10, 8, 2, 2))



def _draw_held_item(image: pygame.Surface, item_id: str) -> None:
    """Draw a compact top-down weapon/tool silhouette pointing to the right."""
    dark = (65, 48, 39)
    wood = (126, 79, 48)
    wood_light = (190, 137, 79)
    metal = (151, 165, 164)
    metal_light = (224, 231, 216)
    gold = (224, 181, 83)

    def line(color, start, end, width=1):
        pygame.draw.line(image, color, start, end, width)

    if item_id in ("sword", "king_blade"):
        blade = gold if item_id == "king_blade" else metal
        shine = (255, 226, 139) if item_id == "king_blade" else metal_light
        pygame.draw.rect(image, dark, (2, 7, 4, 3))
        pygame.draw.rect(image, wood, (3, 7, 3, 2))
        pygame.draw.rect(image, gold, (6, 5, 2, 7))
        pygame.draw.polygon(image, blade, [(7, 6), (13, 6), (16, 8), (13, 10), (7, 10)])
        line(shine, (8, 7), (13, 7))
    elif item_id in ("axe", "hatchet"):
        line(wood, (3, 13), (12, 4), 2)
        line(wood_light, (4, 12), (11, 4), 1)
        pygame.draw.polygon(image, metal, [(9, 3), (14, 2), (15, 5), (13, 9), (9, 7)])
        line(metal_light, (11, 4), (14, 3))
    elif item_id == "hammer":
        line(wood, (3, 13), (11, 5), 2)
        pygame.draw.rect(image, dark, (9, 2, 6, 5))
        pygame.draw.rect(image, metal, (9, 2, 5, 3))
        line(metal_light, (10, 3), (13, 3))
    elif item_id == "spear":
        line(dark, (1, 9), (13, 9), 3)
        line(wood_light, (2, 8), (13, 8), 1)
        pygame.draw.polygon(image, metal, [(12, 5), (16, 8), (12, 11), (13, 8)])
        line(metal_light, (13, 7), (15, 8))
    elif item_id == "bow":
        pygame.draw.lines(image, dark, False, [(4, 1), (9, 3), (12, 8), (9, 13), (4, 15)], 3)
        pygame.draw.lines(image, wood, False, [(4, 1), (9, 3), (12, 8), (9, 13), (4, 15)], 2)
        line(metal_light, (4, 1), (4, 15))
        line((220, 214, 184), (4, 8), (12, 8))
        pygame.draw.rect(image, wood_light, (8, 7, 3, 2))
    elif item_id == "crossbow":
        line(dark, (2, 8), (14, 8), 4)
        line(wood, (3, 8), (13, 8), 2)
        line(metal, (8, 3), (14, 8), 2)
        line(metal, (14, 8), (8, 13), 2)
        line(metal_light, (8, 3), (8, 13))
        line(wood_light, (8, 7), (13, 7))
    elif item_id == "stone_weapon":
        line(wood, (3, 10), (10, 6), 2)
        pygame.draw.polygon(image, (133, 139, 133), [(9, 4), (13, 4), (15, 7), (13, 10), (9, 9)])
        pygame.draw.line(image, (199, 202, 190), (10, 5), (13, 5), 1)
    elif item_id == "pickaxe":
        line(dark, (4, 13), (12, 4), 3)
        line(wood_light, (5, 12), (12, 4), 1)
        line(metal, (7, 3), (15, 4), 3)
        line(metal_light, (9, 3), (14, 3))
        pygame.draw.polygon(image, metal, [(7, 3), (9, 1), (11, 3), (8, 5)])
    elif item_id == "shovel":
        line(dark, (3, 13), (12, 4), 3)
        line(wood_light, (4, 12), (11, 4), 1)
        pygame.draw.polygon(image, metal, [(10, 2), (15, 3), (14, 8), (11, 7)])
        line(metal_light, (11, 3), (14, 4))
    elif item_id == "rake":
        line(dark, (3, 13), (12, 4), 3)
        line(wood_light, (4, 12), (11, 4), 1)
        line(metal, (9, 2), (15, 7), 2)
        for x, y in ((10, 2), (12, 3), (14, 5), (15, 7)):
            pygame.draw.rect(image, metal_light, (x, y, 1, 2))
    else:
        # Any future tool still gets a recognisable wooden shaft and metal head.
        line(dark, (3, 13), (12, 4), 3)
        line(wood_light, (4, 12), (11, 4), 1)
        pygame.draw.rect(image, metal, (10, 2, 5, 3))
        line(metal_light, (11, 2), (14, 2))



def _draw_region_tile(image: pygame.Surface, kind: str, variant: int = 0) -> None:
    """Distinct 16×16 pixel-art terrain for the new climate regions."""
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(image, color, (x, y, w, h))
    if kind == "snow":
        image.fill((211, 229, 235))
        for x, y in ((2, 3), (11, 5), (6, 12), (14, 14)):
            p((235, 244, 244), x, y, 2, 1)
        p((180, 208, 219), 1, 9, 3, 1)
    elif kind == "snow_tree":
        image.fill((201, 222, 229))
        pygame.draw.ellipse(image, (150, 179, 188), (1, 10, 14, 5))
        p((105, 75, 51), 7, 10, 3, 6)
        for y, width in ((1, 4), (4, 7), (8, 10)):
            left = 8 - width
            pygame.draw.polygon(image, (36, 83, 82), [
                (8, y), (left, y + 5), (16 - left, y + 5),
            ])
            pygame.draw.polygon(image, (224, 239, 240), [
                (8, y), (left + 1, y + 4), (8, y + 3),
                (15 - left, y + 4),
            ])
    elif kind == "ice":
        image.fill((119, 185, 203))
        pygame.draw.polygon(image, (169, 218, 228), [(1, 2), (7, 1), (5, 5), (2, 7)])
        pygame.draw.line(image, (218, 240, 241), (3, 4), (9, 11), 1)
        pygame.draw.line(image, (218, 240, 241), (9, 11), (13, 8), 1)
        pygame.draw.line(image, (78, 145, 170), (7, 1), (8, 6), 1)
    elif kind == "sand":
        image.fill((220, 193, 133))
        for x, y in ((2, 4), (9, 2), (13, 9), (5, 13), (11, 14)):
            p((184, 148, 91), x, y)
            p((241, 219, 165), x + 1, y)
    elif kind == "dune":
        image.fill((211, 176, 112))
        pygame.draw.arc(image, (244, 218, 157), (-3, 1, 22, 18), 0.15, 2.9, 2)
        pygame.draw.arc(image, (166, 127, 74), (1, 5, 20, 14), 3.0, 6.1, 1)
        p((238, 210, 150), 2 + variant % 5, 6, 2, 1)
    elif kind == "desert_rock":
        image.fill((215, 185, 126))
        pygame.draw.polygon(image, (115, 82, 57), [(1, 13), (3, 5), (7, 2), (13, 5), (15, 14)])
        pygame.draw.polygon(image, (168, 119, 73), [(3, 12), (5, 5), (8, 4), (12, 7), (13, 13)])
        pygame.draw.line(image, (225, 179, 109), (5, 6), (8, 4), 1)
    elif kind == "mud":
        image.fill((106, 99, 68))
        for x, y in ((2, 3), (10, 5), (5, 12), (13, 13)):
            pygame.draw.ellipse(image, (74, 76, 54), (x, y, 3, 2))
        pygame.draw.line(image, (136, 120, 78), (1, 8), (6, 7), 1)
    elif kind == "swamp_water":
        image.fill((39, 78, 70))
        pygame.draw.ellipse(image, (58, 112, 94), (2, 3, 11, 7))
        pygame.draw.line(image, (116, 151, 105), (4, 5), (8, 5), 1)
        pygame.draw.line(image, (83, 130, 106), (8, 12), (14, 12), 1)
        p((156, 159, 111), 12, 3)
    elif kind == "reeds":
        image.fill((91, 99, 61))
        for x, h in ((3, 9), (7, 12), (11, 8), (14, 11)):
            pygame.draw.line(image, (43, 81, 49), (x, 15), (x - 1, 15 - h), 2)
            p((151, 145, 83), x - 1, 15 - h, 2, 2)
        pygame.draw.ellipse(image, (63, 79, 52), (1, 12, 14, 4))
    elif kind == "swamp_tree":
        image.fill((87, 99, 66))
        pygame.draw.ellipse(image, (43, 75, 49), (1, 2, 14, 11))
        pygame.draw.line(image, (73, 54, 37), (8, 7), (6, 15), 4)
        pygame.draw.line(image, (73, 54, 37), (8, 9), (13, 4), 2)
        pygame.draw.line(image, (73, 54, 37), (7, 10), (2, 5), 2)
        pygame.draw.line(image, (124, 151, 79), (3, 3), (7, 5), 2)
        p((154, 160, 96), 12, 2, 2, 3)
    elif kind == "region_gate":
        image.fill((69, 77, 76))
        pygame.draw.rect(image, (36, 45, 50), (2, 2, 12, 13))
        pygame.draw.rect(image, (124, 110, 92), (3, 1, 3, 15))
        pygame.draw.rect(image, (124, 110, 92), (10, 1, 3, 15))
        pygame.draw.arc(image, (189, 171, 127), (3, -1, 10, 12), 0, 3.14, 2)
        pygame.draw.ellipse(image, (100, 163, 178), (6, 5, 4, 6))
        p((207, 220, 174), 7, 7, 2, 2)
    elif kind in ("snow_path", "sand_path", "mud_path"):
        base = {"snow_path": (174, 199, 207),
                "sand_path": (167, 126, 73),
                "mud_path": (121, 99, 67)}[kind]
        image.fill(base)
        edge = {"snow_path": (214, 231, 233),
                "sand_path": (223, 191, 127),
                "mud_path": (157, 131, 88)}[kind]
        pygame.draw.line(image, edge, (0, 5), (15, 5), 2)
        pygame.draw.line(image, edge, (0, 11), (15, 11), 1)
        for x, y in ((3, 2), (9, 8), (13, 14)):
            p((104, 91, 67), x, y)


def _draw_regional_creature(image: pygame.Surface, species: str) -> None:
    """Compact silhouettes for creatures unique to the arctic, desert and swamp."""
    dark = (42, 42, 35)
    if species == "polar_bear":
        pygame.draw.ellipse(image, (37, 51, 55, 90), (1, 12, 14, 4))
        pygame.draw.ellipse(image, (225, 233, 225), (2, 6, 12, 8))
        pygame.draw.ellipse(image, (241, 246, 238), (9, 3, 6, 6))
        pygame.draw.circle(image, (235, 241, 234), (11, 3), 2)
        pygame.draw.circle(image, (235, 241, 234), (14, 3), 2)
        pygame.draw.circle(image, dark, (14, 6), 1)
        for x in (4, 10):
            pygame.draw.rect(image, (190, 205, 204), (x, 12, 3, 3))
    elif species == "arctic_wolf":
        pygame.draw.ellipse(image, (47, 60, 65, 90), (1, 12, 14, 4))
        pygame.draw.polygon(image, (190, 207, 211), [(1, 8), (5, 4), (11, 5), (15, 9), (11, 13), (4, 12)])
        pygame.draw.polygon(image, (227, 236, 236), [(9, 5), (12, 2), (15, 5), (15, 10)])
        pygame.draw.polygon(image, (229, 235, 229), [(13, 8), (16, 8), (14, 11)])
        pygame.draw.line(image, (99, 125, 134), (3, 8), (0, 5), 2)
        pygame.draw.circle(image, dark, (13, 7), 1)
    elif species == "snow_fox":
        pygame.draw.ellipse(image, (51, 62, 66, 80), (1, 12, 13, 4))
        pygame.draw.ellipse(image, (232, 237, 229), (2, 7, 10, 6))
        pygame.draw.ellipse(image, (247, 247, 236), (9, 4, 6, 6))
        pygame.draw.polygon(image, (193, 204, 205), [(10, 5), (9, 1), (12, 4)])
        pygame.draw.polygon(image, (193, 204, 205), [(13, 5), (15, 2), (15, 6)])
        pygame.draw.ellipse(image, (245, 245, 230), (0, 7, 5, 5))
        pygame.draw.circle(image, dark, (13, 7), 1)
    elif species == "reindeer":
        pygame.draw.ellipse(image, (66, 52, 38, 90), (1, 12, 14, 4))
        pygame.draw.ellipse(image, (139, 94, 55), (2, 7, 10, 6))
        pygame.draw.ellipse(image, (166, 119, 73), (9, 4, 5, 6))
        pygame.draw.line(image, (104, 69, 42), (11, 4), (9, 0), 1)
        pygame.draw.line(image, (104, 69, 42), (11, 3), (14, 1), 1)
        pygame.draw.line(image, (104, 69, 42), (12, 3), (15, 4), 1)
        pygame.draw.circle(image, dark, (13, 7), 1)
    elif species == "scorpion":
        pygame.draw.ellipse(image, (95, 54, 36), (5, 7, 7, 5))
        pygame.draw.circle(image, (130, 67, 42), (8, 9), 3)
        for x in (4, 11):
            pygame.draw.line(image, (109, 57, 39), (x, 9), (1 if x < 8 else 15, 6), 2)
            pygame.draw.circle(image, (176, 91, 48), (1 if x < 8 else 15, 6), 2)
        pygame.draw.line(image, (135, 66, 42), (10, 7), (13, 3), 2)
        pygame.draw.line(image, (135, 66, 42), (13, 3), (11, 1), 2)
        pygame.draw.circle(image, (198, 59, 40), (11, 1), 2)
        for x in (6, 10):
            pygame.draw.line(image, dark, (x, 11), (x - 3, 14), 1)
    elif species == "hyena":
        pygame.draw.ellipse(image, (70, 51, 34, 90), (1, 12, 14, 4))
        pygame.draw.ellipse(image, (172, 130, 73), (2, 6, 12, 7))
        pygame.draw.polygon(image, (91, 70, 49), [(5, 6), (8, 2), (12, 5), (11, 11)])
        pygame.draw.ellipse(image, (193, 151, 86), (10, 5, 5, 6))
        pygame.draw.circle(image, dark, (14, 7), 1)
        for x, y in ((4, 9), (7, 11), (10, 8)):
            pygame.draw.circle(image, (105, 79, 52), (x, y), 1)
    elif species == "desert_lizard":
        pygame.draw.ellipse(image, (82, 80, 54, 90), (1, 12, 14, 4))
        pygame.draw.ellipse(image, (132, 127, 78), (2, 6, 12, 6))
        pygame.draw.polygon(image, (164, 151, 83), [(9, 6), (13, 3), (16, 5), (14, 9)])
        pygame.draw.line(image, (96, 101, 63), (3, 9), (0, 13), 2)
        pygame.draw.line(image, (96, 101, 63), (11, 10), (14, 14), 2)
        for x in (5, 8, 11):
            pygame.draw.circle(image, (198, 172, 101), (x, 7 + (x % 2)), 1)
        pygame.draw.circle(image, dark, (14, 6), 1)
    elif species == "crocodile":
        pygame.draw.ellipse(image, (34, 63, 52, 100), (0, 12, 16, 4))
        pygame.draw.polygon(image, (77, 112, 68), [(1, 8), (6, 5), (12, 6), (16, 9), (12, 12), (4, 12)])
        pygame.draw.polygon(image, (121, 143, 78), [(9, 6), (14, 5), (16, 8), (12, 9)])
        pygame.draw.line(image, (47, 78, 57), (2, 9), (0, 5), 2)
        pygame.draw.line(image, (47, 78, 57), (5, 11), (3, 14), 2)
        pygame.draw.line(image, (47, 78, 57), (11, 11), (13, 14), 2)
        pygame.draw.circle(image, (220, 195, 87), (13, 7), 1)
    elif species == "swamp_turtle":
        pygame.draw.ellipse(image, (43, 67, 48, 95), (1, 12, 14, 4))
        pygame.draw.ellipse(image, (76, 111, 66), (2, 5, 12, 9))
        pygame.draw.ellipse(image, (121, 128, 70), (4, 4, 8, 8))
        pygame.draw.line(image, (70, 91, 53), (8, 4), (8, 12), 1)
        pygame.draw.line(image, (70, 91, 53), (4, 8), (12, 8), 1)
        pygame.draw.ellipse(image, (141, 148, 84), (11, 7, 4, 4))
        for x, y in ((3, 12), (10, 12), (3, 5), (10, 5)):
            pygame.draw.rect(image, (84, 116, 63), (x, y, 2, 2))
    elif species == "giant_snake":
        pygame.draw.arc(image, (45, 83, 58), (1, 3, 14, 12), 0.2, 5.9, 4)
        pygame.draw.arc(image, (117, 137, 68), (3, 5, 10, 8), 0.2, 5.9, 2)
        pygame.draw.ellipse(image, (74, 112, 61), (10, 3, 5, 5))
        pygame.draw.circle(image, (220, 192, 78), (13, 5), 1)
        pygame.draw.line(image, (173, 61, 51), (15, 7), (16, 9), 1)
    else:
        pygame.draw.ellipse(image, (26, 50, 42, 100), (0, 12, 16, 4))
        pygame.draw.polygon(image, (43, 73, 55), [(1, 12), (2, 5), (5, 3), (7, 6), (9, 2), (14, 5), (15, 13)])
        pygame.draw.ellipse(image, (71, 104, 63), (4, 5, 8, 8))
        pygame.draw.circle(image, (220, 202, 98), (6, 7), 1)
        pygame.draw.circle(image, (220, 202, 98), (11, 7), 1)
        pygame.draw.polygon(image, (30, 43, 35), [(4, 10), (8, 13), (12, 10), (10, 14)])



def _draw_city_wall(image: pygame.Surface, edge_mask: int, variant: int = 0) -> None:
    """Carved limestone walls with iron-dark joins, for the capital's dense blocks."""
    dark = (65, 67, 68)
    stone = ((133, 137, 137), (142, 143, 137), (125, 132, 135), (137, 135, 127))[variant % 4]
    light = (183, 183, 168)
    shade = (91, 96, 97)
    image.fill(dark)
    pygame.draw.rect(image, stone, (1, 1, 14, 14))
    horizontal = bool(edge_mask & EDGE_E or edge_mask & EDGE_W)
    vertical = bool(edge_mask & EDGE_N or edge_mask & EDGE_S)
    if horizontal:
        pygame.draw.line(image, shade, (0, 5), (15, 5), 1)
        pygame.draw.line(image, light, (0, 6), (15, 6), 1)
        pygame.draw.line(image, shade, (0, 11), (15, 11), 1)
        pygame.draw.line(image, light, (0, 12), (15, 12), 1)
        for x in (3, 10):
            pygame.draw.line(image, dark, (x, 1), (x, 4), 1)
            pygame.draw.line(image, dark, (x + 3, 7), (x + 3, 10), 1)
    elif vertical:
        pygame.draw.line(image, shade, (5, 0), (5, 15), 1)
        pygame.draw.line(image, light, (6, 0), (6, 15), 1)
        pygame.draw.line(image, shade, (11, 0), (11, 15), 1)
        pygame.draw.line(image, light, (12, 0), (12, 15), 1)
        pygame.draw.line(image, dark, (1, 8), (4, 8), 1)
        pygame.draw.line(image, dark, (7, 3), (10, 3), 1)
    else:
        pygame.draw.rect(image, light, (2, 2, 12, 2))
        pygame.draw.rect(image, shade, (2, 12, 12, 2))
        pygame.draw.rect(image, (114, 119, 119), (4, 5, 8, 6))
    if not edge_mask & EDGE_N:
        pygame.draw.line(image, shade, (0, 0), (15, 0), 2)
    if not edge_mask & EDGE_E:
        pygame.draw.line(image, shade, (15, 0), (15, 15), 2)
    if not edge_mask & EDGE_S:
        pygame.draw.line(image, shade, (0, 15), (15, 15), 2)
    if not edge_mask & EDGE_W:
        pygame.draw.line(image, shade, (0, 0), (0, 15), 2)


def _draw_fortification_wall(image: pygame.Surface, edge_mask: int,
                             variant: int = 0) -> None:
    """Draw a heavy crenellated limestone curtain wall."""
    stones = (
        (126, 132, 134), (136, 139, 135),
        (120, 128, 131), (132, 130, 124),
    )
    stone = stones[variant % len(stones)]
    dark = (55, 60, 62)
    shade = (83, 91, 93)
    light = (181, 184, 173)
    image.fill(dark)
    horizontal = bool(edge_mask & (EDGE_E | EDGE_W))
    vertical = bool(edge_mask & (EDGE_N | EDGE_S))

    if horizontal and not vertical:
        pygame.draw.rect(image, shade, (0, 3, 16, 10))
        pygame.draw.rect(image, stone, (0, 4, 16, 8))
        pygame.draw.line(image, light, (0, 4), (15, 4), 1)
        pygame.draw.line(image, dark, (0, 8), (15, 8), 1)
        pygame.draw.line(image, light, (0, 11), (15, 11), 1)
        for x in (3 + variant % 2, 10 + variant % 2):
            pygame.draw.line(image, dark, (x, 5), (x, 7), 1)
            pygame.draw.line(image, dark, (x + 2, 9), (x + 2, 10), 1)
        for x in (2, 7, 12):
            pygame.draw.rect(image, light, (x, 2, 2, 2))
    elif vertical and not horizontal:
        pygame.draw.rect(image, shade, (3, 0, 10, 16))
        pygame.draw.rect(image, stone, (4, 0, 8, 16))
        pygame.draw.line(image, light, (4, 0), (4, 15), 1)
        pygame.draw.line(image, dark, (8, 0), (8, 15), 1)
        pygame.draw.line(image, light, (11, 0), (11, 15), 1)
        for y in (3 + variant % 2, 10 + variant % 2):
            pygame.draw.line(image, dark, (5, y), (7, y), 1)
            pygame.draw.line(image, dark, (9, y + 2), (10, y + 2), 1)
        for y in (2, 7, 12):
            pygame.draw.rect(image, light, (2, y, 2, 2))
    else:
        pygame.draw.rect(image, stone, (1, 1, 14, 14))
        pygame.draw.rect(image, shade, (3, 3, 10, 10))
        pygame.draw.line(image, light, (3, 3), (12, 3), 1)
        pygame.draw.line(image, dark, (3, 8), (12, 8), 1)
        pygame.draw.line(image, light, (3, 12), (12, 12), 1)


def _draw_fortification_tower(image: pygame.Surface, edge_mask: int,
                              variant: int = 0) -> None:
    """Draw a stone keep roof and its crenellated parapet."""
    stones = (
        (137, 143, 142), (146, 148, 140),
        (129, 138, 140), (140, 137, 129),
    )
    stone = stones[variant % len(stones)]
    image.fill((48, 53, 55))
    pygame.draw.rect(image, (75, 82, 83), (1, 1, 14, 14))
    pygame.draw.rect(image, stone, (2, 2, 12, 12))
    pygame.draw.rect(image, (84, 91, 92), (4, 4, 8, 8))
    pygame.draw.rect(image, (164, 166, 153), (5, 5, 6, 6))
    pygame.draw.rect(image, (61, 67, 68), (7, 7, 2, 2))
    for x in (3, 7, 11):
        pygame.draw.rect(image, (190, 190, 174), (x, 2, 2, 2))
        pygame.draw.rect(image, (190, 190, 174), (x, 12, 2, 2))
    for y in (3, 7, 11):
        pygame.draw.rect(image, (190, 190, 174), (2, y, 2, 2))
        pygame.draw.rect(image, (190, 190, 174), (12, y, 2, 2))
    if edge_mask & EDGE_N:
        pygame.draw.line(image, (82, 89, 90), (1, 0), (14, 0), 1)
    if edge_mask & EDGE_S:
        pygame.draw.line(image, (82, 89, 90), (1, 15), (14, 15), 1)


def _draw_city_gate(image: pygame.Surface) -> None:
    """Draw the capital's open timber gate beneath a stone arch."""
    image.fill((49, 54, 56))
    pygame.draw.rect(image, (113, 119, 118), (1, 0, 14, 16))
    pygame.draw.rect(image, (178, 179, 164), (2, 1, 12, 3))
    pygame.draw.arc(image, (210, 205, 181), (3, -2, 10, 13), 0, 3.14, 2)
    pygame.draw.rect(image, (42, 38, 34), (4, 7, 8, 9))
    pygame.draw.rect(image, (128, 82, 48), (4, 8, 3, 7))
    pygame.draw.rect(image, (128, 82, 48), (9, 8, 3, 7))
    for x in (5, 10):
        pygame.draw.line(image, (66, 43, 31), (x, 8), (x, 14), 1)
        pygame.draw.line(image, (190, 145, 84), (x, 9), (x, 13), 1)
    pygame.draw.line(image, (213, 188, 131), (3, 6), (12, 6), 1)


def _draw_city_door(image: pygame.Surface, side: str) -> None:
    """Heavy oak door set into a stone lintel."""
    _draw_city_wall(
        image, EDGE_E | EDGE_W if side in ("n", "s") else EDGE_N | EDGE_S, 1,
    )
    dark = (42, 43, 43)
    wood = (91, 60, 42)
    highlight = (166, 125, 80)
    if side == "s":
        pygame.draw.rect(image, dark, (4, 8, 8, 8))
        pygame.draw.rect(image, highlight, (3, 7, 10, 2))
        pygame.draw.rect(image, wood, (5, 9, 6, 6))
        pygame.draw.circle(image, (220, 186, 100), (10, 11), 1)
    elif side == "n":
        pygame.draw.rect(image, dark, (4, 0, 8, 8))
        pygame.draw.rect(image, highlight, (3, 6, 10, 2))
        pygame.draw.rect(image, wood, (5, 1, 6, 5))
        pygame.draw.circle(image, (220, 186, 100), (10, 4), 1)
    elif side == "e":
        pygame.draw.rect(image, dark, (8, 4, 8, 8))
        pygame.draw.rect(image, highlight, (7, 3, 2, 10))
        pygame.draw.rect(image, wood, (9, 5, 6, 6))
        pygame.draw.circle(image, (220, 186, 100), (12, 7), 1)
    else:
        pygame.draw.rect(image, dark, (0, 4, 8, 8))
        pygame.draw.rect(image, highlight, (7, 3, 2, 10))
        pygame.draw.rect(image, wood, (1, 5, 6, 6))
        pygame.draw.circle(image, (220, 186, 100), (4, 7), 1)


def _draw_city_path(image: pygame.Surface, edge_mask: int, variant: int = 0) -> None:
    """Grey cobbles and pale joints make the city avenues unlike dirt trails."""
    bases = ((113, 116, 113), (120, 119, 111), (108, 114, 116), (118, 115, 106))
    image.fill(bases[variant % 4])
    stones = (
        ((2, 2, 5, 3), (9, 2, 5, 3), (0, 8, 6, 3), (7, 8, 7, 3), (3, 13, 6, 2)),
        ((0, 2, 6, 3), (7, 2, 7, 3), (3, 7, 6, 3), (10, 7, 6, 3), (0, 13, 5, 2)),
        ((3, 1, 6, 3), (10, 1, 5, 3), (0, 6, 5, 3), (6, 6, 7, 3), (9, 12, 7, 3)),
        ((0, 1, 6, 3), (8, 1, 7, 3), (3, 6, 7, 3), (11, 6, 5, 3), (1, 12, 6, 3)),
    )[variant % 4]
    for x, y, width, height in stones:
        pygame.draw.rect(image, (85, 91, 92), (x, y, width, height), 1)
        pygame.draw.line(image, (157, 158, 149), (x + 1, y + 1),
                         (x + width - 2, y + 1), 1)
    # Keep subtle directional paving visible at road junctions.
    if edge_mask & EDGE_N:
        pygame.draw.line(image, (150, 150, 141), (1, 0), (14, 0), 1)
    if edge_mask & EDGE_S:
        pygame.draw.line(image, (90, 96, 96), (1, 15), (14, 15), 1)


def make_sprite(kind: str, *, frame: int = 0, variant: int = 0) -> pygame.Surface:
    image = pygame.Surface((16, 16), pygame.SRCALPHA)
    p = lambda color, x, y, w=1, h=1: pygame.draw.rect(image, color, (x, y, w, h))

    if kind == "armor_leather":
        pygame.draw.polygon(image, (133, 78, 48), [(5, 7), (11, 7), (13, 12), (11, 14), (5, 14), (3, 12)])
        pygame.draw.line(image, (202, 145, 83), (5, 8), (11, 8), 1)
        pygame.draw.line(image, (83, 48, 34), (8, 8), (8, 13), 1)
        p((219, 173, 104), 4, 9, 2, 2)
        p((219, 173, 104), 10, 9, 2, 2)
    elif kind == "armor_chain":
        pygame.draw.polygon(image, (91, 104, 108), [(5, 7), (11, 7), (13, 12), (11, 14), (5, 14), (3, 12)])
        for x in (5, 7, 9, 11):
            for y in (9, 11, 13):
                image.set_at((x, y), (183, 190, 184))
        pygame.draw.line(image, (221, 218, 196), (5, 8), (11, 8), 1)
    elif kind == "armor_plate":
        pygame.draw.polygon(image, (106, 121, 128), [(5, 7), (11, 7), (13, 12), (11, 14), (5, 14), (3, 12)])
        pygame.draw.line(image, (218, 220, 207), (5, 8), (11, 8), 1)
        pygame.draw.line(image, (64, 78, 88), (8, 8), (8, 13), 1)
        p((166, 181, 184), 4, 9, 2, 2)
        p((166, 181, 184), 10, 9, 2, 2)
    elif kind in ("player", *NPC_SPRITES.values(), "npc_resident",
                "npc_farmer", "npc_herder", "npc_trader", "npc_guard",
                "entity_b", "entity_g", "entity_G", "entity_A",
                "entity_I", "entity_U", "entity_H"):
        role = {
            "player": "player",
            "npc_resident": "npc_resident",
            "npc_farmer": "npc_farmer",
            "npc_herder": "npc_herder",
            "npc_trader": "npc_trader",
            "npc_guard": "npc_guard",
            "npc_elder": "npc_elder",
            "npc_north_hunter": "north_hunter",
            "npc_north_trader": "north_trader",
            "npc_desert_guide": "desert_guide",
            "npc_desert_trader": "desert_trader",
            "npc_swamp_herbalist": "swamp_herbalist",
                        "npc_swamp_fisher": "swamp_fisher",
            "npc_city_weapon_merchant": "city_weapon_merchant",
            "npc_city_armor_merchant": "city_armor_merchant",
            "npc_city_food_merchant": "city_food_merchant",
            "npc_city_material_merchant": "city_material_merchant",
            "npc_city_tool_merchant": "city_tool_merchant",
            "npc_city_general_merchant": "city_general_merchant",
            "npc_city_guard": "city_guard",
            "npc_city_captain": "city_captain",
            "npc_city_gate_guard": "city_gate_guard",
            "npc_city_clerk": "city_clerk",
            "npc_city_magistrate": "city_magistrate",
            "npc_city_scribe": "city_scribe",
            "npc_city_blacksmith": "city_blacksmith",
            "npc_city_carpenter": "city_carpenter",
            "npc_city_leatherworker": "city_leatherworker",
            "npc_city_alchemist": "city_alchemist",
            "entity_A": "bandit",
            "entity_I": "bandit_archer",
            "entity_U": "bandit_brute",
            "entity_H": "bandit_chief",
            "entity_b": "bandit",
            "entity_g": "goblin",
            "entity_G": "goblin_king",
        }[kind]
        _draw_person(image, role)
    elif kind == "player_dead":
        _draw_person(image, "player")
        # Pale skull silhouette and crossed bones make a downed player
        # immediately distinguishable from a living blue-clad adventurer.
        pygame.draw.rect(image, (211, 215, 194), (5, 2, 6, 6))
        pygame.draw.rect(image, (36, 42, 39), (6, 4, 1, 2))
        pygame.draw.rect(image, (36, 42, 39), (9, 4, 1, 2))
        pygame.draw.rect(image, (36, 42, 39), (7, 7, 2, 1))
        pygame.draw.rect(image, (188, 196, 181), (4, 8, 8, 2))
        pygame.draw.line(image, (211, 215, 194), (5, 9), (11, 13), 2)
        pygame.draw.line(image, (211, 215, 194), (11, 9), (5, 13), 2)
    elif kind.startswith("held_"):
        _draw_held_item(image, kind[5:])
    elif kind == "elder":
        _draw_person(image, "npc_elder")
    elif kind == "entity_caravan":
        _draw_caravan(image)
    elif kind == "entity_C":
        _draw_chest(image)
    elif kind.startswith("entity_cat_"):
        try:
            coat = int(kind.rsplit("_", 1)[1]) % 8
        except ValueError:
            coat = 0
        _draw_animal(image, "cat", coat)
    elif kind.startswith("entity_"):
        species = {
            "entity_r": "rat", "entity_w": "wolf",
            "entity_c": "cow", "entity_o": "sheep", "entity_h": "chicken",
            "entity_m": "cat", "entity_j": "dog", "entity_k": "rabbit", "entity_d": "deer", "entity_e": "fox",
            "entity_p": "boar", "entity_z": "bear", "entity_s": "snake",
            "entity_B": "polar_bear", "entity_W": "arctic_wolf",
            "entity_F": "snow_fox", "entity_R": "reindeer",
            "entity_Q": "scorpion", "entity_Y": "hyena",
            "entity_L": "desert_lizard", "entity_K": "crocodile",
            "entity_T": "swamp_turtle", "entity_V": "giant_snake",
            "entity_X": "swamp_horror",
        }.get(kind, "unknown")
        if species in {"polar_bear", "arctic_wolf", "snow_fox", "reindeer",
                       "scorpion", "hyena", "desert_lizard", "crocodile",
                       "swamp_turtle", "giant_snake", "swamp_horror"}:
            _draw_regional_creature(image, species)
        else:
            _draw_animal(image, species)
    elif kind in {"region_gate", "snow", "snow_tree", "ice", "sand", "dune",
                  "desert_rock", "mud", "swamp_water", "reeds", "swamp_tree",
                  "snow_path", "sand_path", "mud_path"}:
        _draw_region_tile(image, kind, variant)
    elif kind == "grass":
        _draw_grass(image, variant)
    elif kind == "tree":
        _draw_tree(image, variant)
    elif kind == "forest_floor":
        _draw_forest_ground(image, variant)
    elif kind.startswith("city_wall_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_fortification_wall(image, edge_mask, variant)
    elif kind.startswith("city_tower_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_fortification_tower(image, edge_mask, variant)
    elif kind == "city_gate":
        _draw_city_gate(image)
    elif kind.startswith("city_house_wall_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_city_wall(image, edge_mask, variant)
    elif kind.startswith("city_house_door_"):
        side = kind.rsplit("_", 1)[1]
        _draw_city_door(image, side if side in ("n", "e", "s", "w") else "s")
    elif kind.startswith("city_path_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_city_path(image, edge_mask, variant)
    elif kind == "city_floor":
        image.fill((91, 70, 51))
        plank_y = (2, 7, 12)[variant % 3]
        pygame.draw.rect(image, (135, 96, 62), (1, plank_y, 14, 4))
        pygame.draw.line(image, (170, 129, 84), (2, plank_y + 1), (13, plank_y + 1), 1)
        pygame.draw.line(image, (68, 51, 40), (1, plank_y + 3), (14, plank_y + 3), 1)
        for x in (5, 11):
            pygame.draw.line(image, (82, 59, 42), (x, plank_y), (x, plank_y + 3), 1)
        image.set_at(((3 + variant * 3) % 15, 14), (166, 124, 79))
    elif kind.startswith("path_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_path(image, edge_mask, variant)
    elif kind.startswith("fence_gate_") or (
        kind.startswith("fence_") and kind.rsplit("_", 1)[1].isdigit()
    ):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_fence(image, edge_mask, variant, gate=kind.startswith("fence_gate_"))
    elif kind == "rock":
        _draw_rock_wall(image, 0, variant, dungeon=False)
    elif kind == "water":
        water = (
            ((49, 111, 145), (81, 155, 176), (132, 199, 197)),
            ((48, 106, 143), (74, 148, 171), (126, 194, 194)),
            ((54, 116, 148), (88, 161, 181), (142, 205, 200)),
            ((46, 103, 139), (77, 145, 169), (120, 188, 190)),
        )[int(variant) % 4]
        deep, mid, sparkle = water
        image.fill(deep)
        # Uneven horizontal bands make the water feel like a surface, not a flat fill.
        for x, y, width in ((1, 2, 5), (8, 5, 6), (3, 10, 7), (10, 13, 4)):
            pygame.draw.line(image, mid, (x, y), (min(15, x + width), y), 1)
        ripple_y = 5 if int(frame) % 2 == 0 else 6
        pygame.draw.line(image, sparkle, (2 + variant % 3, ripple_y),
                         (5 + variant % 3, ripple_y), 1)
        pygame.draw.line(image, sparkle, (10, 10 + variant % 3), (13, 10 + variant % 3), 1)
        image.set_at(((7 + variant) % 15, 3 + variant % 2), (167, 215, 205))
    elif kind in ("cave", "cave_floor"):
        _draw_stone_floor(image, variant, dungeon=False)
    elif kind == "dungeon_floor":
        _draw_stone_floor(image, variant, dungeon=True)
    elif kind.startswith("mountain_rock_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_rock_wall(image, edge_mask, variant, dungeon=False)
    elif kind.startswith("dungeon_wall_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_rock_wall(image, edge_mask, variant, dungeon=True)
    elif kind.startswith("house_wall_"):
        edge_mask = int(kind.rsplit("_", 1)[1]) & 15
        _draw_house_wall(image, edge_mask, variant)
    elif kind.startswith("house_door_"):
        side = kind.rsplit("_", 1)[1]
        _draw_house_door(image, side if side in ("n", "e", "s", "w") else "s")
    elif kind == "low_object":
        # Low solid props block movement but remain transparent to map LOS.
        image.fill((137, 111, 82))
        pygame.draw.rect(image, (175, 148, 112), (1, 2, 14, 4))
        pygame.draw.line(image, (93, 75, 58), (1, 7), (14, 7), 1)
        pygame.draw.rect(image, (108, 88, 67), (2, 9, 12, 5))
    elif kind in ("house", "door"):
        if kind == "house":
            _draw_house_wall(image, 0, variant)
        else:
            _draw_house_door(image, "s")
    elif kind in ("road", "floor"):
        if kind == "road":
            _draw_path(image, 0, variant)
        else:
            image.fill((105, 98, 84))
            for y in (3, 8, 13):
                pygame.draw.line(image, (76, 72, 67), (1, y), (14, y), 1)
                pygame.draw.line(image, (143, 132, 111), (2, y - 1), (13, y - 1), 1)
            pygame.draw.line(image, (77, 71, 64), (6, 0), (6, 4), 1)
            pygame.draw.line(image, (77, 71, 64), (11, 9), (11, 13), 1)
    elif kind in ("dirt", "farmland"):
        image.fill((125, 83, 55) if kind == "dirt" else (100, 69, 49))
        for y in (3, 8, 13):
            pygame.draw.line(image, (77, 54, 42), (0, y), (15, y), 1)
            pygame.draw.line(image, (157, 109, 67), (1, y + 1), (14, y + 1), 1)
        for x, y in ((3, 5), (12, 11), (7, 1)):
            image.set_at((x, y), (184, 132, 77) if kind == "dirt" else (130, 88, 57))
        if kind == "farmland":
            pygame.draw.line(image, (67, 48, 39), (0, 6), (15, 6), 1)
    elif kind in ("fence", "fence_gate"):
        _draw_fence(image, 0, variant, gate=(kind == "fence_gate"))
    elif kind in ("stairs_down", "stairs_up"):
        image.fill((72, 76, 77))
        pygame.draw.rect(image, (45, 49, 54), (2, 2, 12, 12))
        for y in (4, 7, 10, 13):
            pygame.draw.line(image, (164, 157, 139), (3, y), (12, y), 2)
            pygame.draw.line(image, (103, 105, 102), (3, y + 1), (12, y + 1), 1)
        if kind == "stairs_up":
            pygame.draw.polygon(image, (214, 188, 127), [(8, 3), (5, 7), (7, 7), (7, 12), (9, 12), (9, 7), (11, 7)])
        else:
            pygame.draw.polygon(image, (214, 188, 127), [(5, 8), (7, 8), (7, 4), (9, 4), (9, 8), (11, 8), (8, 12)])
    elif kind in {
        "bed", "table", "chair", "hearth", "shelf", "counter", "plant",
        "wardrobe", "bookcase", "barrel", "crate", "bench", "rug", "mat",
        "well", "cart", "woodpile", "flower_bed", "lamp_post", "notice_board",
        "market_cross", "pillory", "windmill", "bridge",
    }:
        if kind in {"rug", "mat"}:
            # Soft floor dressing stays transparent around its woven center.
            pygame.draw.ellipse(image, (24, 27, 24, 75), (1, 10, 14, 5))
            if kind == "rug":
                pygame.draw.rect(image, (73, 42, 39), (1, 3, 14, 10))
                pygame.draw.rect(image, (151, 69, 57), (2, 4, 12, 8))
                pygame.draw.rect(image, (207, 157, 90), (3, 5, 10, 6), 1)
                pygame.draw.polygon(image, (230, 191, 123), [
                    (8, 5), (10, 7), (8, 10), (6, 7),
                ])
                image.set_at((4, 7), (228, 194, 130))
                image.set_at((11, 7), (228, 194, 130))
            else:
                pygame.draw.rect(image, (101, 63, 42), (3, 7, 10, 6))
                pygame.draw.rect(image, (177, 124, 73), (4, 8, 8, 4))
                for px in range(5, 12, 2):
                    pygame.draw.line(image, (105, 68, 45), (px, 8), (px, 11), 1)
        else:
            pygame.draw.ellipse(image, (24, 27, 24, 105), (1, 11, 14, 4))
            if kind == "bed":
                pygame.draw.rect(image, (65, 43, 31), (2, 2, 12, 13))
                pygame.draw.rect(image, (139, 91, 58), (3, 3, 10, 11))
                pygame.draw.rect(image, (193, 187, 160), (4, 4, 8, 3))
                quilt = ((137, 61, 54), (54, 89, 119), (111, 83, 125), (119, 105, 67))[variant % 4]
                pygame.draw.rect(image, quilt, (3, 8, 10, 5))
                pygame.draw.line(image, (220, 174, 123), (4, 8), (11, 8), 1)
                pygame.draw.rect(image, (79, 48, 35), (2, 2, 12, 1))
                pygame.draw.rect(image, (79, 48, 35), (2, 14, 12, 1))
            elif kind == "table":
                pygame.draw.rect(image, (72, 43, 29), (2, 3, 12, 10))
                pygame.draw.rect(image, (153, 96, 53), (2, 2, 12, 9))
                for y in (4, 7, 10):
                    pygame.draw.line(image, (112, 67, 39), (3, y), (12, y), 1)
                pygame.draw.line(image, (196, 139, 84), (3, 3), (12, 3), 1)
                pygame.draw.rect(image, (76, 45, 31), (3, 11, 2, 3))
                pygame.draw.rect(image, (76, 45, 31), (11, 11, 2, 3))
            elif kind == "chair":
                pygame.draw.rect(image, (74, 45, 30), (4, 2, 8, 4))
                pygame.draw.rect(image, (142, 87, 49), (3, 5, 10, 7))
                pygame.draw.rect(image, (173, 119, 69), (4, 6, 8, 5))
                pygame.draw.rect(image, (77, 47, 32), (4, 11, 2, 3))
                pygame.draw.rect(image, (77, 47, 32), (10, 11, 2, 3))
            elif kind == "hearth":
                pygame.draw.rect(image, (61, 62, 59), (2, 2, 12, 12))
                pygame.draw.rect(image, (125, 119, 103), (3, 3, 10, 10))
                for px, py in ((3, 4), (11, 4), (3, 10), (11, 10), (7, 2), (7, 12)):
                    image.set_at((px, py), (181, 168, 139))
                flame_y = 7 if int(frame) % 2 == 0 else 6
                pygame.draw.polygon(image, (178, 63, 34), [
                    (5, 11), (5, flame_y + 1), (8, flame_y - 3),
                    (11, flame_y + 1), (11, 11),
                ])
                pygame.draw.polygon(image, (245, 153, 54), [
                    (7, 10), (8, flame_y - 1), (10, 10), (8, 12),
                ])
                image.set_at((8, flame_y + 1), (255, 220, 118))
            elif kind in {"shelf", "bookcase"}:
                pygame.draw.rect(image, (73, 47, 33), (2, 2, 12, 12))
                pygame.draw.rect(image, (143, 89, 51), (3, 3, 10, 10))
                pygame.draw.line(image, (76, 48, 33), (3, 7), (12, 7), 2)
                pygame.draw.line(image, (76, 48, 33), (3, 11), (12, 11), 2)
                books = (
                    (4, 4, (177, 74, 57)), (6, 4, (206, 167, 88)),
                    (8, 4, (69, 111, 103)), (10, 4, (161, 126, 82)),
                    (4, 8, (78, 105, 133)), (7, 8, (190, 135, 62)),
                    (10, 8, (130, 77, 65)),
                )
                for px, py, color in books:
                    pygame.draw.rect(image, color, (px, py, 1, 2))
                if kind == "bookcase":
                    pygame.draw.rect(image, (203, 184, 139), (3, 2, 10, 1))
                    pygame.draw.rect(image, (203, 184, 139), (3, 13, 10, 1))
            elif kind == "counter":
                pygame.draw.rect(image, (64, 40, 28), (1, 4, 14, 9))
                pygame.draw.rect(image, (149, 91, 49), (2, 3, 12, 8))
                pygame.draw.line(image, (207, 155, 91), (2, 4), (13, 4), 1)
                for px, py, color in (
                    (4, 6, (193, 79, 55)), (8, 6, (214, 179, 101)),
                    (11, 8, (82, 121, 84)),
                ):
                    pygame.draw.rect(image, color, (px, py, 2, 2))
            elif kind == "plant":
                pygame.draw.rect(image, (115, 68, 43), (5, 10, 6, 4))
                pygame.draw.rect(image, (174, 109, 68), (5, 10, 6, 2))
                pygame.draw.line(image, (53, 96, 54), (8, 11), (8, 4), 2)
                pygame.draw.polygon(image, (68, 132, 70), [(8, 8), (3, 5), (4, 2), (9, 6)])
                pygame.draw.polygon(image, (86, 151, 74), [(8, 7), (12, 2), (14, 4), (10, 9)])
                pygame.draw.polygon(image, (50, 108, 62), [(8, 10), (3, 8), (2, 6), (8, 7)])
            elif kind == "wardrobe":
                pygame.draw.rect(image, (62, 39, 29), (2, 1, 12, 14))
                pygame.draw.rect(image, (125, 73, 42), (3, 2, 10, 12))
                pygame.draw.line(image, (78, 45, 30), (8, 2), (8, 13), 1)
                pygame.draw.rect(image, (219, 174, 91), (6, 7, 1, 2))
                pygame.draw.rect(image, (219, 174, 91), (9, 7, 1, 2))
                pygame.draw.line(image, (178, 124, 73), (4, 3), (6, 3), 1)
                pygame.draw.line(image, (178, 124, 73), (10, 3), (12, 3), 1)
            elif kind == "barrel":
                pygame.draw.ellipse(image, (82, 48, 32), (3, 2, 10, 12))
                pygame.draw.rect(image, (133, 79, 43), (4, 3, 8, 10))
                pygame.draw.ellipse(image, (171, 109, 62), (4, 2, 8, 3))
                pygame.draw.line(image, (78, 63, 50), (4, 5), (12, 5), 1)
                pygame.draw.line(image, (78, 63, 50), (4, 10), (12, 10), 1)
                pygame.draw.line(image, (194, 147, 91), (6, 4), (6, 11), 1)
                pygame.draw.line(image, (194, 147, 91), (10, 4), (10, 11), 1)
            elif kind == "crate":
                pygame.draw.rect(image, (74, 45, 30), (2, 3, 12, 11))
                pygame.draw.rect(image, (151, 94, 51), (3, 4, 10, 9))
                pygame.draw.rect(image, (183, 126, 72), (3, 4, 10, 2))
                pygame.draw.line(image, (91, 56, 35), (4, 5), (11, 12), 2)
                pygame.draw.line(image, (91, 56, 35), (11, 5), (4, 12), 2)
                pygame.draw.rect(image, (188, 174, 140), (2, 3, 12, 1))
                pygame.draw.rect(image, (188, 174, 140), (2, 13, 12, 1))
            elif kind == "well":
                pygame.draw.ellipse(image, (34, 39, 37), (1, 4, 14, 11))
                pygame.draw.ellipse(image, (112, 112, 104), (2, 4, 12, 10))
                pygame.draw.ellipse(image, (38, 86, 113), (4, 6, 8, 6))
                pygame.draw.arc(image, (193, 185, 159), (2, 4, 12, 10), 0, 3.14, 2)
                pygame.draw.rect(image, (100, 63, 39), (3, 1, 2, 5))
                pygame.draw.rect(image, (100, 63, 39), (11, 1, 2, 5))
                pygame.draw.line(image, (169, 116, 68), (4, 2), (12, 2), 2)
                pygame.draw.line(image, (177, 132, 85), (8, 2), (8, 5), 1)
            elif kind == "cart":
                pygame.draw.ellipse(image, (62, 43, 31), (1, 8, 6, 6))
                pygame.draw.ellipse(image, (62, 43, 31), (10, 8, 6, 6))
                pygame.draw.ellipse(image, (161, 115, 67), (2, 9, 4, 4), 1)
                pygame.draw.ellipse(image, (161, 115, 67), (11, 9, 4, 4), 1)
                pygame.draw.rect(image, (102, 61, 37), (3, 4, 10, 6))
                pygame.draw.rect(image, (160, 100, 53), (4, 3, 8, 6))
                pygame.draw.line(image, (204, 153, 89), (4, 4), (11, 4), 1)
                pygame.draw.line(image, (107, 68, 43), (12, 6), (15, 8), 2)
                pygame.draw.rect(image, (180, 131, 75), (6, 2, 4, 2))
            elif kind == "woodpile":
                for offset, shade in ((0, (99, 59, 36)), (3, (145, 88, 49)), (6, (111, 68, 42))):
                    pygame.draw.ellipse(image, (66, 43, 29), (2, 3 + offset, 12, 5))
                    pygame.draw.rect(image, shade, (3, 4 + offset, 10, 3))
                    pygame.draw.ellipse(image, (202, 155, 98), (3, 4 + offset, 3, 3))
                    pygame.draw.line(image, (75, 48, 34), (7, 4 + offset), (12, 6 + offset), 1)
            elif kind == "flower_bed":
                pygame.draw.rect(image, (91, 57, 39), (1, 6, 14, 8))
                pygame.draw.rect(image, (125, 80, 49), (2, 7, 12, 6))
                for px, py, petal in (
                    (4, 8, (224, 181, 101)), (8, 10, (174, 101, 121)),
                    (12, 8, (226, 217, 168)), (6, 12, (180, 110, 132)),
                ):
                    pygame.draw.line(image, (54, 104, 57), (px, py + 2), (px, py), 1)
                    pygame.draw.circle(image, petal, (px, py), 2)
            elif kind == "lamp_post":
                pygame.draw.ellipse(image, (24, 27, 24, 100), (2, 11, 12, 4))
                pygame.draw.line(image, (69, 54, 42), (8, 6), (8, 14), 2)
                pygame.draw.rect(image, (75, 62, 48), (5, 3, 6, 4))
                pygame.draw.rect(image, (213, 174, 96), (6, 4, 4, 3))
                pygame.draw.rect(image, (99, 74, 48), (4, 2, 8, 1))
                pygame.draw.polygon(image, (177, 140, 77), [(4, 3), (8, 0), (12, 3)])
                pygame.draw.line(image, (184, 153, 99), (5, 14), (11, 14), 1)
            elif kind == "notice_board":
                pygame.draw.rect(image, (74, 47, 32), (2, 2, 12, 10))
                pygame.draw.rect(image, (173, 128, 77), (3, 3, 10, 8))
                pygame.draw.rect(image, (220, 198, 151), (4, 4, 8, 6))
                pygame.draw.line(image, (121, 75, 43), (8, 12), (8, 15), 2)
                pygame.draw.line(image, (121, 75, 43), (4, 14), (12, 14), 1)
                for px, py in ((5, 5), (8, 7), (10, 5)):
                    image.set_at((px, py), (148, 65, 53))
            elif kind == "market_cross":
                pygame.draw.ellipse(image, (24, 27, 24, 100), (2, 11, 12, 4))
                pygame.draw.rect(image, (93, 67, 45), (6, 10, 4, 5))
                pygame.draw.line(image, (138, 96, 57), (8, 1), (8, 12), 2)
                pygame.draw.line(image, (138, 96, 57), (4, 4), (12, 4), 2)
                pygame.draw.circle(image, (216, 183, 113), (8, 4), 1)
            elif kind == "pillory":
                pygame.draw.ellipse(image, (24, 27, 24, 100), (1, 12, 14, 3))
                pygame.draw.rect(image, (96, 57, 35), (2, 2, 3, 12))
                pygame.draw.rect(image, (96, 57, 35), (11, 2, 3, 12))
                pygame.draw.rect(image, (151, 96, 54), (3, 3, 10, 3))
                pygame.draw.rect(image, (112, 70, 42), (3, 7, 10, 2))
                pygame.draw.circle(image, (67, 48, 35), (6, 8), 2)
                pygame.draw.circle(image, (67, 48, 35), (10, 8), 2)
                pygame.draw.line(image, (195, 147, 85), (3, 3), (12, 3), 1)
            elif kind == "windmill":
                pygame.draw.ellipse(image, (24, 27, 24, 100), (2, 12, 12, 3))
                pygame.draw.polygon(image, (153, 119, 78), [(5, 7), (11, 7), (12, 14), (4, 14)])
                pygame.draw.polygon(image, (93, 63, 43), [(4, 7), (8, 2), (12, 7)])
                pygame.draw.circle(image, (221, 190, 133), (8, 5), 2)
                pygame.draw.line(image, (212, 196, 158), (8, 0), (8, 10), 1)
                pygame.draw.line(image, (212, 196, 158), (3, 5), (13, 5), 1)
                pygame.draw.line(image, (212, 196, 158), (4, 1), (12, 9), 1)
                pygame.draw.line(image, (212, 196, 158), (12, 1), (4, 9), 1)
            elif kind == "bridge":
                pygame.draw.ellipse(image, (24, 27, 24, 105), (1, 11, 14, 4))
                pygame.draw.rect(image, (96, 58, 36), (1, 4, 14, 8))
                pygame.draw.rect(image, (166, 111, 62), (2, 4, 12, 7))
                for y in (5, 7, 9):
                    pygame.draw.line(image, (93, 58, 37), (3, y), (12, y), 1)
                pygame.draw.line(image, (207, 159, 99), (1, 3), (14, 3), 1)
            else:  # sturdy wooden bench
                pygame.draw.rect(image, (72, 43, 29), (1, 4, 14, 8))
                pygame.draw.rect(image, (161, 101, 54), (2, 4, 12, 5))
                pygame.draw.line(image, (215, 157, 85), (2, 5), (13, 5), 1)
                pygame.draw.rect(image, (77, 47, 32), (3, 10, 2, 4))
                pygame.draw.rect(image, (77, 47, 32), (11, 10, 2, 4))
    elif kind in ("campfire", "workbench", "forge"):
        _draw_forest_ground(image, variant)
        pygame.draw.ellipse(image, (25, 44, 32, 130), (1, 11, 15, 5))
        if kind == "campfire":
            # Charred crossed logs inside an irregular ring of pale field stones.
            for x, y in ((3, 8), (11, 7), (4, 12), (12, 11), (7, 3), (8, 13)):
                pygame.draw.rect(image, (126, 119, 99), (x, y, 2, 2))
                image.set_at((x, y), (169, 161, 133))
            pygame.draw.line(image, (81, 52, 36), (4, 11), (12, 7), 2)
            pygame.draw.line(image, (81, 52, 36), (5, 7), (11, 12), 2)
            flame_y = 5 if int(frame) % 2 == 0 else 4
            pygame.draw.polygon(image, (192, 71, 34), [
                (5, 10), (5, flame_y + 2), (8, flame_y - 2),
                (11, flame_y + 1), (11, 10), (8, 12),
            ])
            pygame.draw.polygon(image, (244, 143, 48), [
                (7, 10), (7, flame_y + 1), (9, flame_y),
                (10, 9), (8, 11),
            ])
            image.set_at((8, flame_y + 1), (255, 218, 104))
        elif kind == "workbench":
            # Top-down carpenter's bench with a plank top, legs and hand tools.
            pygame.draw.rect(image, (75, 47, 32), (2, 3, 12, 11))
            pygame.draw.rect(image, (139, 83, 48), (3, 3, 10, 10))
            for y in (5, 8, 11):
                pygame.draw.line(image, (101, 59, 38), (3, y), (12, y), 1)
                pygame.draw.line(image, (187, 128, 73), (4, y - 1), (11, y - 1), 1)
            # A small steel hammer and a square of unfinished timber.
            pygame.draw.line(image, (68, 57, 46), (6, 5), (9, 9), 1)
            pygame.draw.rect(image, (158, 164, 153), (5, 4, 3, 2))
            pygame.draw.rect(image, (213, 165, 91), (9, 9, 3, 2))
            pygame.draw.rect(image, (76, 47, 32), (2, 3, 12, 1))
            pygame.draw.line(image, (213, 165, 91), (3, 4), (12, 4), 1)
        else:
            # Compact stone forge: masonry body, iron rim and glowing firebox.
            pygame.draw.rect(image, (44, 49, 51), (2, 3, 12, 12))
            pygame.draw.rect(image, (111, 107, 93), (3, 3, 10, 2))
            pygame.draw.rect(image, (76, 81, 79), (3, 5, 10, 8))
            pygame.draw.rect(image, (35, 34, 33), (5, 7, 6, 5))
            pygame.draw.line(image, (166, 157, 132), (3, 6), (12, 6), 1)
            pygame.draw.polygon(image, (205, 83, 40), [
                (6, 11), (6, 9), (8, 7), (10, 9), (10, 11),
            ])
            pygame.draw.polygon(image, (246, 168, 65), [
                (7, 10), (8, 8), (9, 10), (8, 11),
            ])
            image.set_at((4, 4), (139, 135, 117))
            image.set_at((11, 4), (139, 135, 117))
    elif kind.startswith("crop_"):
        _draw_grass(image, variant)
        pygame.draw.ellipse(image, (48, 83, 47, 90), (3, 12, 10, 3))
        if kind == "crop_young":
            pygame.draw.line(image, (71, 103, 49), (8, 14), (8, 10), 2)
            pygame.draw.polygon(image, (91, 158, 73), [
                (8, 12), (4, 9), (5, 7), (9, 10),
            ])
        else:
            pygame.draw.line(image, (71, 103, 49), (8, 14), (8, 7), 2)
            pygame.draw.polygon(image, (72, 136, 63), [(8, 10), (3, 7), (4, 5), (8, 8)])
            pygame.draw.polygon(image, (91, 158, 73), [(8, 8), (11, 3), (14, 4), (10, 9)])
            pygame.draw.polygon(image, (115, 175, 77), [(7, 12), (3, 11), (4, 9), (8, 10)])
            if kind == "crop_mature":
                pygame.draw.ellipse(image, (226, 183, 73), (6, 2, 4, 5))
                image.set_at((7, 3), (255, 220, 115))
                image.set_at((10, 5), (167, 112, 49))
    else:
        image.fill((83, 145, 75))
    animated_actor = (
        kind == "player" or kind in NPC_SPRITES.values()
        or kind.startswith("entity_")
    )
    if int(frame) % 2 and animated_actor:
        # Shift only the lower silhouette by one pixel: a crisp, pixel-art
        # step pose that works for humanoids and quadrupeds alike.
        lower_body = image.subsurface((0, 10, 16, 6)).copy()
        image.fill((0, 0, 0, 0), (0, 10, 16, 6))
        image.blit(lower_body, (1, 10))
    return image

_CHATTER_BG = (24, 20, 18, 214)
_CHATTER_BORDER = (196, 176, 138)
_CHATTER_TEXT = (243, 232, 207)
CHATTER_MAX_CHARS = 28


def draw_chatter_bubble(surface, font, text, center_x, bottom_y, clip_rect=None):
    """Draw a small speech bubble above a citizen and return its rect.

    The bubble is deliberately tiny: the map is busy, and a single short line
    reads better than a paragraph.  Long lines are truncated instead of
    overflowing the viewport.
    """
    if font is None:
        return None
    text = str(text or "").strip()
    if not text:
        return None
    if len(text) > CHATTER_MAX_CHARS:
        text = text[:CHATTER_MAX_CHARS - 1].rstrip() + "…"
    label = font.render(text, True, _CHATTER_TEXT)
    if clip_rect is not None:
        # A narrow viewport must never clip a line into unreadable fragments.
        while label.get_width() + 10 > clip_rect.width and len(text) > 4:
            text = text[:-2]
            label = font.render(text.rstrip() + "…", True, _CHATTER_TEXT)
    width, height = label.get_width() + 10, label.get_height() + 6
    bubble = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.rect(bubble, _CHATTER_BG, bubble.get_rect(), border_radius=5)
    pygame.draw.rect(
        bubble, _CHATTER_BORDER, bubble.get_rect(), 1, border_radius=5,
    )
    bubble.blit(label, (5, 3))

    x = int(center_x) - width // 2
    y = int(bottom_y) - height
    if clip_rect is not None:
        # Slide the bubble back inside the map viewport instead of clipping it.
        if x < clip_rect.left:
            x = clip_rect.left
        if x + width > clip_rect.right:
            x = clip_rect.right - width
        if y < clip_rect.top:
            y = clip_rect.top
    surface.blit(bubble, (x, y))
    return pygame.Rect(x, y, width, height)
