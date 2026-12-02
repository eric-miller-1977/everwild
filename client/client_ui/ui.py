"""Интерфейс: вывод текста, клавиши движения и боковые панели."""
import textwrap
import curses

from config import BIOME_NAME, CAVE, DIRT, DOOR, FARMLAND, FLOOR, ROAD, STAIRS_DOWN, STAIRS_UP
from data import CROPS, ITEMS, QUEST_ORDER, QUESTS
from leveling import xp_to_next


def put(scr, y, x, s, attr=0):
    h, w = scr.getmaxyx()
    if 0 <= y < h and 0 <= x < w - 1:
        try:
            scr.addstr(y, x, s[:w - x - 1], attr)
        except curses.error:
            pass


MOVES = {
    curses.KEY_UP: (0, -1), ord('w'): (0, -1), ord('k'): (0, -1),
    curses.KEY_DOWN: (0, 1), ord('s'): (0, 1), ord('j'): (0, 1),
    curses.KEY_LEFT: (-1, 0), ord('a'): (-1, 0), ord('h'): (-1, 0),
    curses.KEY_RIGHT: (1, 0), ord('d'): (1, 0), ord('l'): (1, 0),
}

FORCE_MOVES = {
    ord('W'): (0, -1), ord('A'): (-1, 0), ord('S'): (0, 1), ord('D'): (1, 0),
    ord('K'): (0, -1), ord('H'): (-1, 0), ord('J'): (0, 1), ord('L'): (1, 0),
}


def bar_text(ratio, width=10, fill='█', empty='░'):
    ratio = max(0.0, min(1.0, ratio))
    n = int(round(ratio * width))
    return fill * n + empty * (width - n)


def draw_corner_panels(scr, state, top_x, top_y, max_w, max_h, pal):
    """Две панели по углам карты. pal — объект theme.Palette."""
    P = pal.panel
    player = state['player']
    box_w = 28
    inner = box_w - 2
    limit = max_h - 3
    if max_w < box_w * 2 + 2 or max_h < 10:
        return

    def box(y0, x0, rows):
        if y0 >= limit:
            return
        put(scr, y0, x0, '╭' + '─' * inner + '╮', P['border'])
        for i, (text, attr) in enumerate(rows, 1):
            y = y0 + i
            if y >= limit:
                return
            put(scr, y, x0, '│' + text[:inner].ljust(inner) + '│', attr)
            put(scr, y, x0, '│', P['border'])
            put(scr, y, x0 + box_w - 1, '│', P['border'])
        yb = y0 + len(rows) + 1
        if yb < limit:
            put(scr, yb, x0, '╰' + '─' * inner + '╯', P['border'])

    # ---------- Левая панель: задания ----------
    left = [(' Активные задания', P['title'])]
    if player.quest:
        q = QUESTS[player.quest]
        target = max(1, q['target'])
        prog = min(player.quest_progress, q['target'])
        for line in textwrap.wrap(q['text'], inner - 1):
            left.append((' ' + line, P['text']))
        left.append((f' Прогресс: {prog}/{q["target"]}', P['gold']))
        left.append((' ' + bar_text(prog / target, 12), P['gold']))
        if prog >= q['target']:
            left.append((' >> Сдай Старейшине! <<', P['warn']))
        else:
            left.append((f' Награда: {q["reward"]} зол.', P['dim']))
            left.append((f' Опыт: +{q.get("xp", 0)}', P['dim']))
    else:
        rest = [qk for qk in QUEST_ORDER if qk not in player.quests_done]
        if rest:
            left.append((' Нет активного задания.', P['dim']))
            left.append((' Найдите Старейшину', P['dim']))
            left.append((' в стартовой деревне.', P['dim']))
            left.append((f' Осталось заданий: {len(rest)}', P['dim']))
        else:
            left.append((' Все задания выполнены!', P['good']))
    box(top_y, top_x, left)

    # ---------- Правая панель: статистика ----------
    hp = max(player.hp, 0)
    ratio = hp / max(1, player.maxhp)
    kind = pal.hp_kind(ratio)
    need = max(1, xp_to_next(player.level))
    weapon_name = (ITEMS[player.equipped_weapon]['name']
                   if player.equipped_weapon else 'Без оружия')
    tool_name = (ITEMS[player.equipped_tool]['name']
                 if player.equipped_tool else 'нет')
    if player.equipped_tool == 'watering_can':
        tool_name += f' {player.watering_can_uses}/5'
    right = [
        (f' HP {hp}/{player.maxhp}   Ур. {player.level}', P[kind]),
        (' ' + bar_text(ratio, 12), P[kind]),
        (f' Золото {player.gold}', P['gold']),
        (f' З {player.potions}  М {player.meat}  Удобр {player.inventory.count("fertilizer")}', P['good']),
        (f' Посев: {CROPS.get(getattr(player, "selected_crop", "wheat"), CROPS["wheat"])["name"]}', P['good']),
        (f' Убито {player.kills}   Опыт {player.xp}/{need}', P['text']),
        (' ' + bar_text(player.xp / need, 12, '▓'), P['title']),
        (f' {weapon_name}', P['gold']),
        (f' Инструмент: {tool_name}', P['title']),
        (f' Урон +{player.weapon}   Защита +{player.armor}', P['text']),
        (f' {place_name(state)}', P['title']),
    ]
    x_right = top_x + max_w - box_w
    box(top_y, x_right, right)

    # ---------- Управление ----------
    ctrl = [
        (' Стрелки/wasd: ход', P['text']),
        (' Shift+буква: атака', P['text']),
        (' t: взаимодействие', P['text']),
        (' f: прицел   v: радиус', P['text']),
        (' g: инструмент + направление', P['text']),
        (' z: посадить / собрать урожай', P['text']),
        (' n: удобрить   c: приготовить еду', P['text']),
        (' i:рюкзак b:навыки m:ферма', P['text']),
        (' p/e: зелье/мясо', P['text']),
        (' Пробел: пауза  .: ждать', P['dim']),
        (' r: новый мир   q: выход', P['dim']),
    ]
    box(top_y + len(right) + 3, x_right, ctrl)


def place_name(state):
    lvl = state['current']
    p = state['player']
    if lvl.is_dungeon:
        return lvl.name
    for cx, cy, x0, y0, x1, y1 in lvl.villages:
        if x0 <= p.x <= x1 and y0 <= p.y <= y1:
            return 'Деревня'
    t = lvl.grid[p.y][p.x]
    if t == CAVE:
        return 'Пещера'
    if t == STAIRS_DOWN:
        return 'Вход в пещеры'
    if t == STAIRS_UP:
        return 'Выход'
    if t == DOOR or t == FLOOR:
        return 'Дом'
    if t == ROAD:
        return 'Дорога'
    if t == DIRT:
        return 'Вскопанная земля'
    if t == FARMLAND:
        return 'Грядка'
    return BIOME_NAME[lvl.biomes[p.y][p.x]]
