"""Physical keyboard layout and hotkey mappings for the Pygame client."""

KEYBOARD_LAYOUT = {
    "ё": "`", "й": "q", "ц": "w", "у": "e", "к": "r", "е": "t",
    "н": "y", "г": "u", "ш": "i", "щ": "o", "з": "p", "х": "[",
    "ъ": "]", "ф": "a", "ы": "s", "в": "d", "а": "f", "п": "g",
    "р": "h", "о": "j", "л": "k", "д": "l", "ж": ";", "э": "'",
    "я": "z", "ч": "x", "с": "c", "м": "v", "и": "b", "т": "n",
    "ь": "m", "б": ",", "ю": ".",
}

MOVE_DIRECTIONS = {
    "k": (0, -1),
    "j": (0, 1),
    "h": (-1, 0),
    "l": (1, 0),
}
HOTKEYS = {
    "move": "HJKL",
    "action_directions": "HJKL",
    "interact": "T",
    "wait": ".",
    "respawn": "R",
    "inventory": "I",
    "crafting": "C",
    "skills": "B",
    "livestock": "M",
    "manual_aim": "Shift+F",
    "tool": "G",
    "farm": "Z",
    "fertilize": "N",
    "chat": "Enter",
    "pause": "Esc/Space",
    "side_panels": "Tab/1/2",
    "journal": "O",
}


def normalize_char(char):
    """Translate one printable character by physical key position, preserving case."""
    if not isinstance(char, str) or len(char) != 1:
        return char
    mapped = KEYBOARD_LAYOUT.get(char.lower())
    if mapped is None:
        return char
    return mapped.upper() if char.isupper() else mapped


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


def direction_for_char(char):
    """Resolve one of the four Vim movement keys using physical layout."""
    if not isinstance(char, str) or len(char) != 1:
        return None
    return MOVE_DIRECTIONS.get(normalize_char(char).lower())


def pygame_control_rows():
    """Return the complete keyboard guide from the authoritative hotkey table."""
    return (
        (HOTKEYS["move"], "Перемещение по миру"),
        (HOTKEYS["interact"], "Взаимодействие с объектами и персонажами"),
        (HOTKEYS["manual_aim"], "Ручное прицеливание"),
        (HOTKEYS["action_directions"], "Выбрать направление действия"),
        (HOTKEYS["tool"], "Применить инструмент"),
        (HOTKEYS["farm"], "Посев или сбор урожая"),
        (HOTKEYS["fertilize"], "Удобрить грядку"),
        (HOTKEYS["wait"], "Пропустить ход"),
        (HOTKEYS["respawn"], "Возродиться после гибели"),
        (HOTKEYS["inventory"], "Открыть рюкзак"),
        (HOTKEYS["crafting"], "Открыть ремесло"),
        (HOTKEYS["skills"], "Открыть навыки"),
        (HOTKEYS["livestock"], "Управление скотом"),
        ("H/L", "Переключить категорию в рюкзаке"),
        ("J/K", "Перемещение по спискам и прокрутка"),
        (HOTKEYS["chat"], "Открыть чат; отправить сообщение"),
        (HOTKEYS["pause"], "Открыть игровое меню"),
        (HOTKEYS["side_panels"], "Статистика и задания"),
        (HOTKEYS["journal"], "Открыть журнал событий"),
        ("Enter", "Подтвердить выбор в окнах"),
        ("Esc", "Назад или закрыть окно"),
    )
