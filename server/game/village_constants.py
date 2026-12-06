"""Shared constants for the village simulation subsystems."""

# One full game day lasts 300 world ticks (3 minutes at WORLD_TICK=0.6s).
DAY_LENGTH_TICKS = 300
TICKS_PER_GAME_MINUTE = 1440 / DAY_LENGTH_TICKS
START_MINUTES = 5 * 60

PHASES = (
    (0, 30, 'dawn', 'Рассвет'),
    (30, 180, 'day', 'День'),
    (180, 225, 'evening', 'Вечер'),
    (225, DAY_LENGTH_TICKS, 'night', 'Ночь'),
)
PHASE_LABELS = {phase: label for _start, _end, phase, label in PHASES}
PHASE_MESSAGES = {
    'dawn': 'Наступил рассвет. Жители выходят из домов.',
    'day': 'Наступил день. Деревни работают и торгуют.',
    'evening': 'Наступил вечер. Большинство жителей возвращается домой.',
    'night': 'Наступила ночь. Жители отдыхают, стража продолжает дежурство.',
}

PROFESSION_NAMES = {
    'elder': 'Старейшина',
    'guard': 'Стражник',
    'crop_farmer': 'Земледелец',
    'herder': 'Скотник',
    'trader': 'Торговец',
    'resident': 'Житель',
}
CITY_GUARD_PROFESSIONS = frozenset({
    'city_guard', 'city_captain', 'city_gate_guard',
})

PROFESSION_TASKS = {
    'elder': 'управляет деревней',
    'guard': 'охраняет деревню',
    'crop_farmer': 'работает на полях',
    'herder': 'ухаживает за скотом',
    'trader': 'работает на рынке',
    'resident': 'занимается повседневными делами',
}

MOVE_CHANCE = 0.75
GUARD_PATROL_TICKS = 12
MAX_PATH_LENGTH = 28
FARMER_SOW_INTERVAL = 36
NPC_CROP_GROWTH_MULTIPLIER = 4
NPC_CROP_MATURE_DELAY = 4
VILLAGE_PRODUCT_TIME_MULTIPLIER = 4
HERD_BREED_INTERVAL_DAYS = 3
HERD_MATURITY_DAYS = 2
TRADER_LOAD_INTERVAL = 45
TRADER_LOAD_LIMIT = 3
