"""Общие механики: видимость, поиск пути, бой."""
import math
from collections import deque

from config import OPAQUE, RNG, WALKABLE
from data import ITEMS


def walkable(grid, x, y):
    return 0 <= x < len(grid[0]) and 0 <= y < len(grid) and grid[y][x] in WALKABLE


def entity_at(entities, x, y):
    for e in entities:
        if getattr(e, 'hp', 1) > 0 and e.x == x and e.y == y:
            return e
    return None


def hit(attacker, defender):
    # Игрок использует характеристики экипированного оружия.
    # Для остальных существ сохраняется прежний диапазон атаки.
    weapon_info = ITEMS.get(getattr(attacker, 'equipped_weapon', None)) or {}
    attack_range = weapon_info.get('atk', attacker.atk)
    upgrade = getattr(attacker, 'weapon', 0)
    dmg = RNG.randint(*attack_range) + upgrade
    if hasattr(attacker, 'skills'):
        dmg += attacker.skills.get('power_strike', 0)
    armor_info = ITEMS.get(getattr(defender, 'equipped_armor', None)) or {}
    armor_rating = getattr(defender, 'armor', 0) + armor_info.get('defense', 0)
    dmg = max(1, dmg - armor_rating)
    if hasattr(defender, 'skills'):
        dmg = max(1, dmg - defender.skills.get('thick_skin', 0))
    # Dead entities cannot receive further damage. Keep HP in the valid range
    # and report only the damage that was actually applied.
    current_hp = max(0, defender.hp)
    applied_damage = min(current_hp, dmg)
    defender.hp = current_hp - applied_damage
    return applied_damage


def has_los(grid, x0, y0, x1, y1):
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    x, y = x0, y0
    while True:
        if (x, y) == (x1, y1):
            return True
        if (x, y) != (x0, y0) and grid[y][x] in OPAQUE:
            return False
        e2 = 2 * err
        if e2 > -dy:
            err -= dy; x += sx
        if e2 < dx:
            err += dx; y += sy


def compute_visible(grid, px, py, radius):
    vis = set()
    y0, y1 = max(0, py - radius), min(len(grid), py + radius + 1)
    x0, x1 = max(0, px - radius), min(len(grid[0]), px + radius + 1)
    r2 = radius * radius
    for y in range(y0, y1):
        for x in range(x0, x1):
            if (x - px) ** 2 + (y - py) ** 2 <= r2 and has_los(grid, px, py, x, y):
                vis.add((x, y))
    return vis


def bfs_path(grid, start, goal, blocked, max_dist=12):
    """Return a shortest local cardinal path, or an empty list.

    BFS is intentionally used for short NPC steps with uniform movement costs.
    Long caravan routes use A* in caravans.py because roads have a lower
    traversal cost and the route may end at any one of several market cells.
    """
    if max(abs(goal[0] - start[0]), abs(goal[1] - start[1])) > max_dist:
        return []
    q = deque([(start, 0)])
    parent = {start: None}
    while q:
        cur, d = q.popleft()
        if cur == goal:
            path = []
            cell = cur
            while parent[cell] is not None:
                path.append(cell)
                cell = parent[cell]
            path.reverse()
            return path
        if d >= max_dist:
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cur[0] + dx, cur[1] + dy
            if (nx, ny) in parent:
                continue
            if not (0 <= nx < len(grid[0]) and 0 <= ny < len(grid)):
                continue
            if (nx, ny) != goal and (grid[ny][nx] not in WALKABLE or (nx, ny) in blocked):
                continue
            parent[(nx, ny)] = cur
            q.append(((nx, ny), d + 1))
    return []


def bfs_step(grid, start, goal, blocked, max_dist=12):
    path = bfs_path(grid, start, goal, blocked, max_dist=max_dist)
    return (path[0][0] - start[0], path[0][1] - start[1]) if path else None


def provoke(entities, victim):
    """Злит мирных жителей рядом с нападением, но не животных и скот."""
    alarmed = False
    for e in entities:
        if e.kind == 'peaceful' and max(abs(e.x - victim.x), abs(e.y - victim.y)) <= 8:
            if e is not victim and not e.angry:
                alarmed = True
            e.angry = True
    return alarmed


def reachable_from(grid, start):
    seen = {start}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if ((nx, ny) not in seen and 0 <= nx < len(grid[0]) and 0 <= ny < len(grid)
                    and grid[ny][nx] in WALKABLE):
                seen.add((nx, ny))
                q.append((nx, ny))
    return seen

# ---------- Круговая атака ----------
# Угол в градусах: 0 = вправо, дальше по часовой стрелке на экране (90 = вниз).

def angle_of(dx, dy):
    return math.degrees(math.atan2(dy, dx)) % 360


def angle_diff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


# Клетки терминала выше, чем шире. Чтобы круг на экране выглядел круглее,
# поставьте X_SCALE около 0.5 (тогда по горизонтали оружие бьёт дальше).
X_SCALE = 1.0


def cell_dist(dx, dy):
    return math.hypot(dx * X_SCALE, dy)


def in_reach(dx, dy, reach=1):
    """Клетка в круглом радиусе удара/выстрела (диагонали тоже считаются)."""
    return bool(dx or dy) and cell_dist(dx, dy) <= reach + 0.5


def ring_cells(cells, px, py, reach):
    """Внешняя кромка круглой зоны: клетки из cells, рядом с которыми зона заканчивается."""
    return {(x, y) for x, y in cells
            if any((x + dx, y + dy) != (px, py)
                   and not in_reach(x + dx - px, y + dy - py, reach)
                   for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}


def melee_cells(grid, x, y, angle, reach=1, spread=45):
    """Клетки сектора ближнего удара: радиус reach, угол angle ± spread."""
    cells = set()
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            if not in_reach(dx, dy, reach):
                continue
            nx, ny = x + dx, y + dy
            if not (0 <= ny < len(grid) and 0 <= nx < len(grid[0])):
                continue
            if grid[ny][nx] in OPAQUE:
                continue
            if angle_diff(angle_of(dx, dy), angle) > spread:
                continue
            if has_los(grid, x, y, nx, ny):
                cells.add((nx, ny))
    return cells


def melee_target(grid, entities, x, y, angle, reach=1, spread=45):
    """Ближайший к игроку противник в секторе; при равенстве — тот, что ближе к направлению."""
    best, best_key = None, None
    for e in entities:
        dx, dy = e.x - x, e.y - y
        if e.kind == 'chest' or not in_reach(dx, dy, reach):
            continue
        diff = angle_diff(angle_of(dx, dy), angle)
        if diff > spread or not has_los(grid, x, y, e.x, e.y):
            continue
        key = (max(abs(dx), abs(dy)), diff)
        if best_key is None or key < best_key:
            best, best_key = e, key
    return best


def ray_path(grid, entities, x, y, angle, max_range):
    """Траектория выстрела под произвольным углом: (клетки, пораженная цель или None).
    Луч останавливается на стене и на первом существе."""
    r = math.radians(angle)
    c, s = math.cos(r), math.sin(r)
    t_max = (max_range + 0.5) / math.hypot(c * X_SCALE, s)
    cells, seen = [], {(x, y)}
    t = 0.25
    while t <= t_max + 1e-9:
        cx = x + math.floor(c * t + 0.5)
        cy = y + math.floor(s * t + 0.5)
        t += 0.25
        if (cx, cy) in seen:
            continue
        seen.add((cx, cy))
        if not in_reach(cx - x, cy - y, max_range):
            break
        if not (0 <= cy < len(grid) and 0 <= cx < len(grid[0])):
            break
        if grid[cy][cx] in OPAQUE:
            break
        cells.append((cx, cy))
        target = entity_at(entities, cx, cy)
        if target and target.kind != 'chest':
            return cells, target
    return cells, None

