"""Опыт и уровни игрока."""
from data import LEVEL_HP_BONUS, LEVEL_SKILL_POINTS, XP_BASE, XP_STEP


def xp_to_next(level):
    """Сколько опыта нужно, чтобы с уровня `level` перейти на следующий."""
    return XP_BASE + XP_STEP * (level - 1)


def gain_xp(state, amount):
    """Начисляет опыт и повышает уровень (если нужно).

    Возвращает, на сколько уровней вырос игрок. О повышении пишет в журнал.
    """
    if amount <= 0:
        return 0
    player = state['player']
    player.xp += amount
    gained = 0
    while player.xp >= xp_to_next(player.level):
        player.xp -= xp_to_next(player.level)
        player.level += 1
        gained += 1
        player.maxhp += LEVEL_HP_BONUS
        player.hp = min(player.maxhp, player.hp + LEVEL_HP_BONUS)
        player.skill_points += LEVEL_SKILL_POINTS
        state['log'].append(f'Новый уровень: {player.level}! '
                            f'Макс. HP +{LEVEL_HP_BONUS}, очки навыков +{LEVEL_SKILL_POINTS}.')
    return gained
