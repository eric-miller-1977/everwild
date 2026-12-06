"""Client-only targeting preview helpers. Actual combat is server-authoritative."""
from .data import ITEMS
from .mechanics import (angle_of, has_los, in_reach, melee_cells, melee_target,
                       ray_path, ring_cells)

def weapon_info(player): return ITEMS.get(getattr(player,'equipped_weapon',None), {})
def weapon_reach(player): return weapon_info(player).get('range',1)
def is_ranged(player): return bool(weapon_info(player).get('ammo'))
def aim_preview(state,angle):
    player,lvl=state['player'],state['current']; reach=weapon_reach(player)
    if is_ranged(player):
        cells,target=ray_path(lvl.grid,lvl.entities,player.x,player.y,angle,reach)
    else:
        cells=melee_cells(lvl.grid,player.x,player.y,angle,reach)
        target=melee_target(lvl.grid,lvl.entities,player.x,player.y,angle,reach)
    if target and (target.kind=='livestock' or getattr(target,'owner',None)=='player'): target=None
    return set(cells),target
def reach_cells(state):
    p,lvl=state['player'],state['current']
    return melee_cells(lvl.grid,p.x,p.y,0,weapon_reach(p),spread=180)
def auto_aim_angle(state, default=0):
    """Choose the closest living hostile that can be attacked with this weapon."""
    player, level = state['player'], state['current']
    reach = weapon_reach(player)
    best = None
    best_distance = None
    for entity in level.entities:
        dx, dy = entity.x - player.x, entity.y - player.y
        if (entity.kind in ('chest', 'livestock')
                or entity.attitude != 'hostile'
                or getattr(entity, 'owner', None) == 'player'
                or getattr(entity, 'hp', 1) <= 0):
            continue
        if (not in_reach(dx, dy, reach)
                or not has_los(level.grid, player.x, player.y,
                               entity.x, entity.y)):
            continue
        distance = max(abs(dx), abs(dy))
        if best_distance is None or distance < best_distance:
            best = angle_of(dx, dy)
            best_distance = distance
    return default if best is None else best
def reach_ring(state):
    p=state['player']
    return ring_cells(reach_cells(state),p.x,p.y,weapon_reach(p))
