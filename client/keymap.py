"""Shared physical-key layout and direction mappings for both clients."""

KEYBOARD_LAYOUT = {
    "ё": "`", "й": "q", "ц": "w", "у": "e", "к": "r", "е": "t",
    "н": "y", "г": "u", "ш": "i", "щ": "o", "з": "p", "х": "[",
    "ъ": "]", "ф": "a", "ы": "s", "в": "d", "а": "f", "п": "g",
    "р": "h", "о": "j", "л": "k", "д": "l", "ж": ";", "э": "'",
    "я": "z", "ч": "x", "с": "c", "м": "v", "и": "b", "т": "n",
    "ь": "m", "б": ",", "ю": ".",
}

CARDINAL_DIRECTIONS = {
    "w": (0, -1), "k": (0, -1),
    "s": (0, 1), "j": (0, 1),
    "a": (-1, 0), "h": (-1, 0),
    "d": (1, 0), "l": (1, 0),
}
MOVE_DIRECTIONS = CARDINAL_DIRECTIONS
DIAGONAL_DIRECTIONS = {
    "y": (-1, -1), "u": (1, -1),
    "b": (-1, 1), "n": (1, 1),
}
PENDING_DIRECTIONS = {**MOVE_DIRECTIONS, **DIAGONAL_DIRECTIONS}
ATTACK_DIRECTIONS = {
    key.upper(): direction
    for key, direction in PENDING_DIRECTIONS.items()
}

HOTKEYS = {
    "move": "WASD/HJKL",
    "interact": "T",
    "wait": ".",
    "potion": "P",
    "meat": "E",
    "respawn": "R",
    "inventory": "I",
    "crafting": "C",
    "skills": "B",
    "livestock": "M",
    "manual_aim": "Shift+F",
    "pending_actions": "G/Z/N + направление",
    "chat": "Enter",
    "pause": "Esc/Space",
    "side_panels": "Tab/1/2",
    "journal": "O",
    "quit": "Q",
}


def normalize_char(char):
    """Translate one printable character by physical key position, preserving case."""
    if not isinstance(char, str) or len(char) != 1:
        return char
    mapped = KEYBOARD_LAYOUT.get(char.lower())
    if mapped is None:
        return char
    return mapped.upper() if char.isupper() else mapped


def normalize_curses_key(key, key_max=511):
    """Normalize curses getch/get_wch output without touching special key codes."""
    if isinstance(key, int):
        if key <= key_max or key > 0x10FFFF:
            return key
        try:
            key = chr(key)
        except ValueError:
            return key
    if isinstance(key, str) and len(key) == 1:
        return ord(normalize_char(key))
    return key


def normalize_pygame_event(event):
    """Return physical keycode/character without requiring Pygame initialization."""
    raw_char = getattr(event, "unicode", "") or ""
    char = normalize_char(raw_char)
    key = getattr(event, "key", None)
    if len(raw_char) == 1 and char != raw_char:
        # SDL printable keycodes use ASCII values, so a translated physical
        # character can be mapped without calling pygame.key.key_code().
        key = ord(char.lower())
    return key, char


def direction_for_char(char, include_diagonals=False):
    """Resolve a physical movement character using the shared key tables."""
    if not isinstance(char, str) or len(char) != 1:
        return None
    char = normalize_char(char).lower()
    direction = MOVE_DIRECTIONS.get(char)
    if direction is not None or not include_diagonals:
        return direction
    return DIAGONAL_DIRECTIONS.get(char)


def pygame_hud_controls():
    """Build Pygame hints from the same hotkey labels used by input handling."""
    return (
        f"{HOTKEYS['move']}: ход · {HOTKEYS['interact']}: взаимодействие · "
        f"{HOTKEYS['manual_aim']}: ручной прицел · {HOTKEYS['inventory']}: рюкзак · "
        f"{HOTKEYS['crafting']}: ремесло · {HOTKEYS['skills']}: навыки · "
        f"{HOTKEYS['livestock']}: ферма",
        f"{HOTKEYS['pending_actions']}: инструмент/посев/удобрение · "
        f"{HOTKEYS['potion']}/{HOTKEYS['meat']}: зелье/мясо · "
        f"{HOTKEYS['chat']}: чат · {HOTKEYS['pause']}: меню · "
        f"{HOTKEYS['side_panels']}: панели · {HOTKEYS['journal']}: журнал · "
        f"{HOTKEYS['quit']}: выход",
    )
