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
        "В деревне нужен порядок.",
        "Слово держать важнее злата.",
        "Думаю о завтрашнем дне.",
        "Добрые вести — к добру.",
    ),
    "guard": (
        "На посту всё спокойно.",
        "Что-то слишком тихо.",
        "Гляди в оба, путник.",
        "Ночью держись ближе к свету.",
    ),
    "crop_farmer": (
        "Земля нынче просит дождя.",
        "Урожай будет славный!",
        "Пора проверить грядки.",
        "Хорошая почва дороже золота.",
    ),
    "herder": (
        "Тише, не пугай скотину.",
        "Опять овца отбилась.",
        "Надо накормить стадо.",
        "Упрямые сегодня коровы.",
    ),
    "trader": (
        "Товар нынче что надо!",
        "Цены сегодня спокойные.",
        "Есть кое-что с тракта.",
        "Покупай с умом, путник.",
    ),
    "resident": (
        "Пора закончить все дела.",
        "Мир нынче беспокойный.",
        "Хорошо, когда тихо.",
    ),
    "north_hunter": (
        "На снегу следы виднее.",
        "Скоро будет метель.",
        "Наст сегодня хрустит.",
        "Зверьё чует непогоду.",
    ),
    "north_trader": (
        "Меха нынче в цене.",
        "Тракт снова замело.",
        "Хороший плащ — удача.",
    ),
    "desert_guide": (
        "Воду береги, путник.",
        "Не сходи с тропы у барханов.",
        "Днём песок жжёт ноги.",
        "Ветер снова меняет дюны.",
    ),
    "desert_trader": (
        "Товар прямо с каравана!",
        "У колодца сегодня людно.",
        "Слухи бегут быстрее нас.",
    ),
    "swamp_herbalist": (
        "Трава не всегда безвредна.",
        "У болота свои секреты.",
        "После дождя ищи коренья.",
        "Не трогай синие ягоды!",
    ),
    "swamp_fisher": (
        "Вода сегодня подозрительна.",
        "В камышах кто-то есть.",
        "Рыба здесь хитрая.",
        "На рассвете клёв лучше.",
    ),
    "quarry_guide": (
        "Камень здесь крепкий.",
        "Не стой под уступом!",
        "Старый штрек уходит вглубь.",
        "Ищи жилы в тёмной породе.",
        "Я знал здесь каждый камень.",
        "В глубине есть железо.",
    ),
}

_REGION_LINES = {
    "heartlands": (
        "У ручья сегодня тихо.",
        "За полями легко сбиться.",
        "На тракте видели разбой.",
    ),
    "frostlands": (
        "Здесь даже мысли мёрзнут.",
        "Снег заметёт старый путь.",
        "Ветер с ледника злой.",
    ),
    "desert": (
        "Вокруг один песок и солнце.",
        "После заката мир меняется.",
        "Следы быстро заметает.",
    ),
    "swamp": (
        "Не нравится мне этот туман.",
        "В камышах лучше не шуметь.",
        "Болото многое скрывает.",
    ),
    "quarry": (
        "Стены всё ещё гудят.",
        "В штреках слышны голоса.",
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
    "Эй, кошелёк, гони злато!",
    "Проваливай, пока цел!",
    "Чего уставился, доходяга?",
    "С дороги, здесь мы главные!",
    "Думаешь, пройдёшь мимо?",
    "Шаг в сторону — пожалеешь!",
    "Эй, стой! Мы не закончили!",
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
