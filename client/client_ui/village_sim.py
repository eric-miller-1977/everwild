"""Presentation-only day/time labels (no NPC or village simulation)."""
DAY_LENGTH_TICKS = 300
TICKS_PER_GAME_MINUTE = 1440 / DAY_LENGTH_TICKS
START_MINUTES = 5 * 60
PHASES = ((0, 30, 'dawn', 'Рассвет'), (30, 180, 'day', 'День'),
          (180, 225, 'evening', 'Вечер'), (225, DAY_LENGTH_TICKS, 'night', 'Ночь'))
PHASE_LABELS = {phase: label for _a, _b, phase, label in PHASES}
PROFESSION_NAMES = {
    'elder': 'Старейшина', 'guard': 'Стражник', 'crop_farmer': 'Земледелец',
    'herder': 'Скотник', 'trader': 'Торговец', 'resident': 'Житель',
}
def phase_for_tick(day_tick):
    tick = int(day_tick) % DAY_LENGTH_TICKS
    for start, end, phase, _label in PHASES:
        if start <= tick < end: return phase
    return 'night'
def clock_minutes(state):
    tick = int(state.get('day_tick', 0)) % DAY_LENGTH_TICKS
    return int((START_MINUTES + tick * TICKS_PER_GAME_MINUTE) % 1440)
def clock_text(state):
    minutes = clock_minutes(state)
    return f'{minutes // 60:02d}:{minutes % 60:02d}'
def phase_label(state):
    phase = state.get('day_phase') or phase_for_tick(state.get('day_tick', 0))
    return PHASE_LABELS.get(phase, 'День')
def phase_tint(phase):
    if phase == 'night': return 'dark'
    if phase in ('dawn', 'evening'): return 'dim'
    return 'bright'
