"""Короткие фоновые реплики существ, не связанные с конкретным поселением."""

import random

_CHATTER_RNG = random.Random(0xE7E2D)

CHATTER_AUDIENCE_RADIUS = 9
CHATTER_BUBBLE_TICKS = (5, 8)
CHATTER_SPEAKER_COOLDOWN = (90, 150)
CHATTER_LEVEL_INTERVAL = (14, 22)
CHATTER_RETRY_TICKS = (3, 5)


_PROFESSION_LINES = {
    "elder": (
        "Главное, чтобы в деревне был порядок.",
        "У каждой проблемы есть решение. Иногда не одно.",
        "Нужно подумать, что оставить будущим поколениям.",
        "Хороший день начинается с добрых вестей.",
    ),
    "guard": (
        "Пока я на посту, всё будет спокойно.",
        "Что-то сегодня подозрительно тихо.",
        "Следи за дорогой, а не за облаками.",
        "Ночью лучше без дела за ворота не выходить.",
    ),
    "crop_farmer": (
        "Земля нынче просит дождя.",
        "Если погода не подведёт, урожай будет славный.",
        "Надо бы проверить грядки до заката.",
        "Хорошая почва дороже золота.",
    ),
    "herder": (
        "Тише, не пугай скотину.",
        "У этих упрямцев всегда свой маршрут.",
        "Главное — вовремя накормить стадо.",
        "Похоже, одна овца опять отбилась.",
    ),
    "trader": (
        "На хорошем товаре далеко уедешь.",
        "Сегодня цены удивительно спокойные.",
        "С дороги привезли кое-что интересное.",
        "Не всякая дешёвая вещь — выгодная покупка.",
    ),
    "resident": (
        "Надо бы закончить дела до вечера.",
        "В последнее время мир стал беспокойнее.",
        "Хорошо, когда день проходит без происшествий.",
    ),
    "north_hunter": (
        "На снегу следы видны лучше, чем на земле.",
        "Ветер меняется. Скоро будет метель.",
        "Не ходи по насту без нужды — хрустит на весь лес.",
        "Зверьё чует непогоду раньше нас.",
    ),
    "north_trader": (
        "Меха нынче в цене.",
        "На северном тракте опять перемёты.",
        "В такую стужу хороший плащ — половина удачи.",
    ),
    "desert_guide": (
        "Воду береги. В пустыне она дороже монет.",
        "Не сходи с тропы у барханов.",
        "Днём песок обжигает, ночью пробирает холод.",
        "Смотри на гряду впереди — ветер уже меняет её.",
    ),
    "desert_trader": (
        "Свежие товары прямо из каравана!",
        "У колодца сегодня людно.",
        "На этом тракте слухи расходятся быстрее караванов.",
    ),
    "swamp_herbalist": (
        "Не всякая светящаяся трава ядовита. Но пробовать не советую.",
        "У болота свои лекарства и свои ловушки.",
        "После дождя здесь можно найти редкие коренья.",
        "Не трогай синие ягоды. Просто не трогай.",
    ),
    "swamp_fisher": (
        "Сегодня вода подозрительно тихая.",
        "В камышах кто-то опять плескался.",
        "Рыба здесь хитрая, но я хитрее.",
        "На рассвете клёв лучше.",
    ),
    "quarry_guide": (
        "Камень здесь крепкий. Хорошая порода.",
        "Не стой под уступом — осыпается без предупреждения.",
        "Старый штрек уходит глубже, чем кажется.",
        "Ищи жилы в тёмной породе.",
        "Эх, когда-то я знал каждую стену этих каменоломен.",
        "В глубине ещё осталось железо. И кое-что поинтереснее.",
    ),
}

_REGION_LINES = {
    "heartlands": (
        "У ручья сегодня тихо.",
        "Главное — не заблудиться за полями.",
        "Говорят, на тракте опять видели разбойников.",
    ),
    "frostlands": (
        "Здесь даже мысли замерзают.",
        "Снег скоро заметёт старую тропу.",
        "Ветер с ледника сегодня особенно злой.",
    ),
    "desert": (
        "Весь день один песок да солнце.",
        "После заката здесь совсем другой мир.",
        "Следы на песке долго не держатся.",
    ),
    "swamp": (
        "Не нравится мне этот туман.",
        "В камышах лучше не шуметь.",
        "Болото многое скрывает.",
    ),
    "quarry": (
        "От этих стен до сих пор отдаёт гулом.",
        "Ветер в старых выработках звучит как голоса.",
        "Здесь лучше смотреть под ноги.",
    ),
}

_ANIMAL_LINES = {
    "m": ("Мяу.", "Мр-р-р...", "Мяу?", "Фр-р!"),
    "j": ("Гав!", "Ав!", "Р-р-гав!", "Тяв!"),
    "c": ("Мууу...", "М-муу.", "Муу?"),
    "o": ("Беее...", "Бе-е!", "Ме-е-е."),
    "h": ("Ко-ко-ко!", "Кудах!", "Кудах-тах-тах!"),
    "k": ("Фр-р!", "Шурх...", "Прыг!"),
    "d": ("Фр-р-р!", "Топ-топ...", "Ф-ф-ф!"),
    "R": ("Фр-р-р!", "Топ-топ...", "Ф-ф-ф!"),
    "e": ("Тяв!", "Фыр-р!", "Тяв-тяв!"),
    "F": ("Тяв!", "Фыр-р!", "Тяв-тяв!"),
}

_LIVESTOCK_LINES = {
    "hen": ("Ко-ко-ко!", "Кудах!", "Кудах-тах-тах!"),
    "chicken": ("Ко-ко-ко!", "Кудах!", "Кудах-тах-тах!"),
    "cow": ("Мууу...", "М-муу.", "Муу?"),
    "sheep": ("Беее...", "Бе-е!", "Ме-е-е."),
}

_WOLF_LINES = ("Ауу-у!", "У-у-у-у!", "Гав!", "Р-р-р...", "Ауф!")
_GOBLIN_LINES = ("Грк-ва!", "Урр-гх!", "Кха-бру!", "Шка-ба-дум!", "Гоб-гоб!")
_BANDIT_LINES = (
    "Эй, кошелёк, сам не отдашь — заберём!",
    "Проваливай, пока цел!",
    "Чего уставился, доходяга?",
    "С дороги! Здесь хозяйничаем мы.",
    "Ха! Думаешь, пройдёшь мимо нас?",
    "Шаг в сторону — и пожалеешь!",
    "Эй, стой! Мы ещё не закончили!",
)
_RAT_LINES = ("Пи-и!", "Ш-ш-ш!", "Шурх-шурх...", "Писк!")
_BOAR_LINES = ("Хр-р-р!", "Фр-р-р!", "Хрю-у!", "Топ-топ!")
_MONSTER_LINES = ("Р-р-р...", "Гр-р!", "Ш-ш-ш...", "Кха-а!", "У-у-р!")

_SNAKE_NAMES = ("зме", "скорпион")
_BEAR_NAMES = ("медвед",)
_CROCODILE_NAMES = ("крокодил", "черепах", "ужас", "ящер", "гиен")


def _contains_any(value, fragments):
    return any(fragment in value for fragment in fragments)


def _speaker_lines(entity, region_id):
    """Return a short phrase pool appropriate for an entity and its surroundings."""
    kind = getattr(entity, "kind", None)
    char = str(getattr(entity, "char", ""))
    name = str(getattr(entity, "name", "")).lower()

    # Wolves are hostile in the combat model, but should still sound like wolves.
    if kind == "enemy":
        if char in {"w", "W"} or "волк" in name:
            return _WOLF_LINES
        if char in {"g", "G"} or "гоблин" in name:
            return _GOBLIN_LINES
        if char in {"b", "A", "I", "U", "H"} or _contains_any(
            name, ("разбой", "налёт", "налет", "головорез", "главарь"),
        ):
            return _BANDIT_LINES
        if char == "r" or "крыс" in name:
            return _RAT_LINES
        if char == "p" or "кабан" in name:
            return _BOAR_LINES
        if char in {"z", "B"} or _contains_any(name, _BEAR_NAMES):
            return ("Р-р-р-р!", "Гр-ру-у!", "Хр-р-р...")
        if _contains_any(name, _SNAKE_NAMES):
            return ("Ш-ш-ш!", "С-с-с...", "Ш-ш-ш-ш!")
        if _contains_any(name, _CROCODILE_NAMES):
            return ("Р-р-р...", "Хр-р-р!", "Плюх...")
        return _MONSTER_LINES

    if kind in {"animal", "livestock"}:
        livestock_type = str(getattr(entity, "livestock_type", "") or "").lower()
        if livestock_type in _LIVESTOCK_LINES:
            return _LIVESTOCK_LINES[livestock_type]
        if char in _ANIMAL_LINES:
            return _ANIMAL_LINES[char]
        if "кош" in name:
            return _ANIMAL_LINES["m"]
        if "собак" in name:
            return _ANIMAL_LINES["j"]
        if "коров" in name:
            return _ANIMAL_LINES["c"]
        if "овц" in name:
            return _ANIMAL_LINES["o"]
        if "куриц" in name:
            return _ANIMAL_LINES["h"]
        return ("Фр-р...", "Шурх-шурх...", "Пи-и!", "Топ-топ...")

    if kind == "peaceful" or getattr(entity, "profession", None):
        profession = getattr(entity, "profession", None)
        role_lines = _PROFESSION_LINES.get(profession, ())
        region_lines = _REGION_LINES.get(region_id, ())
        if getattr(entity, "angry", False):
            role_lines = ("Назад! Не подходи!", "Я предупредил!",) + tuple(role_lines)
        combined = tuple(role_lines) + tuple(region_lines)
        return combined or _PROFESSION_LINES["resident"]

    return ()


def _has_audience(entity, players):
    x, y = entity.x, entity.y
    return any(
        getattr(player, "hp", 1) > 0
        and max(abs(x - player.x), abs(y - player.y)) <= CHATTER_AUDIENCE_RADIUS
        for player in players
    )


def update_ambient_chatter(level, players, tick, rng=None):
    """Expire old bubbles and occasionally let one nearby creature speak.

    The level-wide interval prevents crowds from talking over one another.
    Per-entity cooldowns keep the same speaker from repeating too often.
    """
    if rng is None:
        rng = _CHATTER_RNG

    entities = getattr(level, "entities", ())
    for entity in entities:
        if (getattr(entity, "chatter", None)
                and tick >= getattr(entity, "chatter_until_tick", 0)):
            entity.chatter = None
            entity.chatter_until_tick = 0

    audience = tuple(
        player for player in players if getattr(player, "hp", 1) > 0
    )
    if not audience:
        return None

    next_level_chatter = getattr(level, "_ambient_chatter_next_tick", None)
    if next_level_chatter is None:
        next_level_chatter = tick
    if tick < next_level_chatter:
        return None

    region_id = getattr(level, "region_id", None)
    candidates = []
    for entity in entities:
        if (getattr(entity, "hp", 1) <= 0
                or getattr(entity, "kind", None) in {"player", "chest"}
                or tick < getattr(entity, "chatter_next_tick", 0)
                or not _has_audience(entity, audience)):
            continue
        lines = _speaker_lines(entity, region_id)
        if lines:
            candidates.append((entity, lines))

    if not candidates:
        level._ambient_chatter_next_tick = (
            tick + rng.randint(*CHATTER_RETRY_TICKS)
        )
        return None

    speaker, lines = rng.choice(candidates)
    speaker.chatter = rng.choice(lines)
    speaker.chatter_until_tick = tick + rng.randint(*CHATTER_BUBBLE_TICKS)
    speaker.chatter_next_tick = (
        tick + rng.randint(*CHATTER_SPEAKER_COOLDOWN)
    )
    level._ambient_chatter_next_tick = (
        tick + rng.randint(*CHATTER_LEVEL_INTERVAL)
    )
    return speaker
