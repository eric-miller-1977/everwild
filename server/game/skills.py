"""Система навыков игрока."""
from data import SKILLS


def spend_skill_point(state, skill_id):
    """Тратит одно очко навыков. Возвращает (успех, сообщение)."""
    player = state['player']
    sk = SKILLS.get(skill_id)
    if not sk:
        return False, 'Неизвестный навык.'

    rank = player.skills.get(skill_id, 0)
    max_rank = sk.get('max_rank', 1)
    unlock_level = sk.get('unlock_level', 1)

    if player.level < unlock_level:
        return False, f'{sk["name"]}: откроется на уровне {unlock_level}.'
    if rank >= max_rank:
        return False, f'{sk["name"]}: уже изучён максимально.'
    if player.skill_points <= 0:
        return False, 'Нет очков навыков.'

    player.skill_points -= 1
    player.skills[skill_id] = rank + 1

    if skill_id == 'vitality':
        player.maxhp += 4
        player.hp = min(player.maxhp, player.hp + 4)

    msg = f'{sk["name"]}: ранг {rank + 1}/{max_rank}.'
    state['log'].append(f'Навык улучшен: {msg}')
    return True, msg
