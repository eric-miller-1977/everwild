#!/usr/bin/env python3
"""Сетевой сервер игры.

Запуск: python3 server.py [--host 0.0.0.0] [--port 7777]
                          [--seed N] [--tick 0.6]

Сервер хранит единый мир и всю игровую логику; клиенты только отправляют
команды и рисуют присланное состояние. Протокол — JSON, одно сообщение на строку
(описание в PROTOCOL.md). Сервер подключает игровые подсистемы через PlayerView —
«личный» словарь состояния игрока, который подмешивает общие данные мира.
"""
import argparse
import asyncio
import json
import logging
import math
import os
import random
import sys
import time
from collections.abc import MutableMapping


# Структура проекта фиксирована: игровые модули лежат в server/game/.
SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
GAME_MODULES_DIR = os.path.join(SERVER_DIR, 'game')
if not os.path.isfile(os.path.join(GAME_MODULES_DIR, 'config.py')):
    sys.exit(f'Не найдены игровые модули: {GAME_MODULES_DIR}')
sys.path.insert(0, GAME_MODULES_DIR)

import config
from ambient_chatter import update_ambient_chatter
from config import (BIOME_NAME, GLYPH, GRASS, OPAQUE, RNG, SIGHT,
                    STAIRS_DOWN, STAIRS_UP, WALKABLE)
from data import (CRAFTING_STATIONS, CROP_SEED_TO_ID, CROPS, ITEMS,
                  MAX_WEAPON_UPGRADE, QUESTS, QUEST_ORDER, RECIPES, SKILLS)
from crafting import craft_recipe, place_station
import entities
from entities import Player
from leveling import gain_xp, xp_to_next
from logic import (MODE_EXPLORE, _advance_crops, _ambient_step, threats_near,
                   _livestock_ai_step, _normalize_crop_state, _share_wildlife_alarm,
                   _penned_animal_ai_step, aim_preview, ascend, descend,
                   farm_plot, fertilize_plot, handle_kill, new_game,
                   open_chest, player_attack, use_item, use_tool,
                   PATROL_CHANCE)
import husbandry
from regions import OPPOSITE_SIDE, REGIONS, generate_region
import dialogue_engine
from ai.controller import decide_npc_action, perceive_target
from ai.performance import (
    PathfindingBudget, VersionedSet, rotated_entities, should_update_npc,
)
from data import LIVESTOCK, MAX_LIVESTOCK, WILDLIFE_PROFILES
from husbandry import advance_livestock, livestock_status
from mechanics import angle_of, bfs_path, bfs_step, entity_at, has_los, hit, in_reach, \
    compute_visible, provoke, walkable
from skills import spend_skill_point
from trading import (buy_potion, next_quest, quest_action,
                     sell_item, sell_meat, sync_quest_progress,
                     upgrade_weapon, weapon_upgrade_cost)
from village_sim import (PROFESSION_NAMES, advance_day_clock,
                         advance_village_production, update_villagers)

PROTOCOL_VERSION = 4
MAX_LINE = 64 * 1024
MAX_NAME = 20
MAX_HALF_W, MAX_HALF_H = 48, 40
RESPAWN_SECONDS = 5.0

# Тестовый инвентарь творческого режима: количество каждого предмета.
CREATIVE_ITEM_COUNT = 999

# Минимальная пауза между действиями одного игрока (сек).
COOLDOWN = {'move': 0.12, 'attack': 0.45, 'tool': 0.3, 'farm': 0.3,
            'fertilize': 0.3, 'use': 0.3, 'interact': 0.3, 'pet': 0.3,
            'craft': 0.3, 'cook': 0.3, 'build': 0.3, 'dialogue': 0.0}
DEFAULT_COOLDOWN = 0.2

# Состояние, которое у каждого игрока своё. Всё остальное — общее для мира.
PER_PLAYER_KEYS = ('player', 'current', 'overworld_return', 'mode',
                   'combat_turn', 'calm_turns', 'log')

log = logging.getLogger('server')


class PlayerView(MutableMapping):
    """state-словарь для игровой логики: личные ключи свои, остальные общие.

    Функции игры принимают `state` и читают/пишут state['player'],
    state['current'], state['log'], state['clock'] и т. д. Через этот класс
    они работают с конкретным игроком, но с общим миром.
    """

    def __init__(self, shared, **own):
        self._shared = shared
        self._own = own

    def __getitem__(self, key):
        return self._own[key] if key in self._own else self._shared[key]

    def __setitem__(self, key, value):
        if key in PER_PLAYER_KEYS:
            self._own[key] = value
        else:
            self._shared[key] = value

    def __delitem__(self, key):
        if key in self._own:
            del self._own[key]
        else:
            del self._shared[key]

    def __iter__(self):
        yield from self._shared
        yield from (key for key in self._own if key not in self._shared)

    def __len__(self):
        return len(self._shared) + sum(key not in self._shared for key in self._own)


class Session:
    def __init__(self, sid, name, writer, view, half_w, half_h):
        self.id = sid
        self.name = name
        self.writer = writer
        self.view = view
        self.half_w, self.half_h = half_w, half_h
        self.facing_angle = 45.0
        self.seen = {}           # ключ уровня -> клетки, которые игрок видел
        self.vis_cache = None    # (уровень, x, y, множество видимых клеток)
        self.last_action = {}
        # Movement recovery is tied to the shared world clock, not wall time.
        self.move_locked_until_tick = 0
        self.dead_at = None
        self.dirty = True
        self.closed = False
        self.dialogue_id = None
        self.dialogue_node = None
        self.dialogue_npc = None
        self.creative = False
        self.message_window = time.monotonic()
        self.message_count = 0

    @property
    def player(self):
        return self.view['player']

    @property
    def level(self):
        return self.view['current']

    def say(self, text):
        self.view['log'].append(text)

    def _close_writer(self):
        """Mark the session closed and release its transport immediately."""
        self.closed = True
        try:
            self.writer.close()
        except (OSError, RuntimeError):
            log.debug('%s: writer.close() failed during shutdown', self.name,
                      exc_info=True)

    def send(self, obj):
        if self.closed:
            return
        try:
            payload = (json.dumps(obj, ensure_ascii=False) + '\n').encode()
            self.writer.write(payload)
            if self.writer.transport.get_write_buffer_size() > 4 * 1024 * 1024:
                log.warning('%s: клиент не успевает читать, отключаю', self.name)
                self._close_writer()
        except (ConnectionError, RuntimeError):
            self._close_writer()


class GameServer:
    def __init__(self, tick=0.6, start_region=None):
        self.tick_seconds = tick
        self.shared = new_game()
        # В общем состоянии «игрок» нужен только как заглушка для старых функций
        # (village_sim и др.). Убираем его за пределы карты.
        ghost = self.shared['player']
        ghost.x = ghost.y = -999
        self.ghost = ghost
        self.shared['log'] = []
        self.world = self.shared['world']
        self.region_layout = dict(getattr(self.world, 'region_layout', {}))
        self.region_sides = {
            region_id: side for side, region_id in self.region_layout.items()
        }
        self.regions = {'heartlands': self.world}
        self.start_region_id = config.START_REGION if start_region is None else start_region
        if self.start_region_id == 'heartlands':
            self.start_level = self.world
        elif self.start_region_id in REGIONS:
            self.start_level = self.get_region(self.start_region_id)
        else:
            raise ValueError(f'Неизвестная начальная локация: {self.start_region_id!r}')
        self.sessions = {}       # имя -> Session
        self.offline = {}        # имя -> (Player, уровень, overworld_return, seen, creative)
        self.next_id = 1

    # ---------- Утилиты ----------
    def level_key(self, lvl):
        if lvl is self.world:
            return 'world'
        if lvl.is_dungeon:
            return lvl.depth
        return getattr(lvl, 'region_id', 'heartlands')

    def get_region(self, region_id):
        """Return a cached region, generating it only on first visit."""
        if region_id not in self.regions:
            world_side = self.region_sides.get(region_id)
            home_side = (
                OPPOSITE_SIDE[world_side]
                if world_side is not None
                else REGIONS[region_id]["home_side"]
            )
            self.regions[region_id] = generate_region(
                region_id, home_side=home_side,
            )
        return self.regions[region_id]

    def _use_region_exit(self, s, position):
        """Transfer a player between connected surface regions."""
        destination = getattr(s.level, 'exits', {}).get(position)
        if destination is None:
            return False
        region_id, entry = destination
        target = self.get_region(region_id)
        s.view['current'] = target
        s.player.x, s.player.y = self.free_cell_near(
            target, entry[0], entry[1], exclude=s,
        )
        s.vis_cache = None
        s.dirty = True
        s.say(f'Ты переходишь в регион: {target.region_name}.')
        return True

    def entity_target_id(self, lvl, entity):
        """Stable identity for a level entity, independent of its current cell."""
        home = getattr(entity, 'home', None) or (entity.x, entity.y)
        return (f"{self.level_key(lvl)}:{entity.kind}:{entity.char}:"
                f"{entity.name}:{home[0]}:{home[1]}")

    def players_on(self, lvl):
        return [s for s in self.sessions.values() if s.level is lvl]

    def occupied(self, lvl, exclude=None):
        cells = VersionedSet((e.x, e.y) for e in lvl.entities if e.hp > 0)
        cells.update((s.player.x, s.player.y) for s in self.players_on(lvl)
                     if s.player.hp > 0 and s is not exclude)
        return cells

    def free_cell_near(self, lvl, x, y, exclude=None):
        """Ближайшая свободная проходимая клетка (саму (x, y), если она свободна)."""
        taken = self.occupied(lvl, exclude)
        for r in range(0, 8):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    nx, ny = x + dx, y + dy
                    if max(abs(dx), abs(dy)) == r and walkable(lvl.grid, nx, ny) \
                            and (nx, ny) not in taken:
                        return nx, ny
        return x, y

    def visible(self, s):
        p, lvl = s.player, s.level
        c = s.vis_cache
        if c and c[0] is lvl and c[1] == p.x and c[2] == p.y:
            return c[3]
        vis = compute_visible(lvl.grid, p.x, p.y, lvl.view_radius)
        s.vis_cache = (lvl, p.x, p.y, vis)
        return vis

    # ---------- Подключение ----------
    @staticmethod
    def _grant_creative_inventory(player):
        """Ensure the player has every catalog item for crafting tests."""
        inventory = player.inventory
        for item_id in ITEMS:
            if inventory.count(item_id) < CREATIVE_ITEM_COUNT:
                inventory.set(item_id, CREATIVE_ITEM_COUNT)

    def join(self, name, writer, half_w, half_h):
        sid = self.next_id
        self.next_id += 1
        creative = False
        if name in self.offline:
            saved = self.offline.pop(name)
            player, lvl, ret = saved[:3]
            seen = saved[3] if len(saved) > 3 else {}
            creative = bool(saved[4]) if len(saved) > 4 else False
        else:
            start_level = self.start_level
            player, lvl, ret = Player(*start_level.player_start), start_level, None
            seen = {}
        view = PlayerView(self.shared, player=player, current=lvl,
                          overworld_return=ret, mode=MODE_EXPLORE,
                          combat_turn=0, calm_turns=0, log=[])
        player.account = name
        s = Session(sid, name, writer, view, half_w, half_h)
        s.seen = seen
        s.creative = creative
        if s.creative:
            self._grant_creative_inventory(player)
        player.x, player.y = self.free_cell_near(lvl, player.x, player.y)
        self.sessions[name] = s
        return s

    def leave(self, s):
        if self.sessions.get(s.name) is s:
            del self.sessions[s.name]
            # The network simulation does not maintain the single-player
            # MODE_COMBAT state. Determine combat logout from the authoritative
            # world state: a living hostile NPC is close enough and has line of
            # sight to threaten this player.
            if s.player.hp > 0 and threats_near(s.view):
                s.player.hp = 0
            # Preserve dead characters as dead while offline. Reconnecting
            # must not silently bypass the regular respawn flow.
            self.offline[s.name] = (
                s.player, s.level, s.view['overworld_return'], s.seen, s.creative,
            )
            self.broadcast({'t': 'info', 'text': f'{s.name} вышел из игры.'})

    def respawn(self, s):
        p = s.player
        p.hp = p.maxhp
        s.view['current'] = self.start_level
        p.x, p.y = self.free_cell_near(
            self.start_level, *self.start_level.player_start, exclude=s,
        )
        s.dead_at = None
        s.say(f'Ты приходишь в себя в начальной локации: {self.start_level.name}.')
        s.dirty = True

    # ---------- Рассылка ----------
    def broadcast(self, obj):
        for s in self.sessions.values():
            s.send(obj)

    def build_state(self, s):
        p, lvl = s.player, s.level
        vis = self.visible(s)
        key = self.level_key(lvl)
        seen = s.seen.setdefault(key, set())
        seen |= vis
        x0, x1 = max(0, p.x - s.half_w), min(lvl.w - 1, p.x + s.half_w)
        y0, y1 = max(0, p.y - s.half_h), min(lvl.h - 1, p.y + s.half_h)
        rows = []
        for y in range(y0, y1 + 1):
            row = []
            for x in range(x0, x1 + 1):
                if (x, y) in vis:
                    row.append(chr(97 + lvl.grid[y][x]))
                elif (x, y) in seen:
                    row.append(chr(65 + lvl.grid[y][x]))
                else:
                    row.append(' ')
            rows.append(''.join(row))

        def in_window(e):
            if getattr(e, 'concealed', False):
                distance = max(abs(e.x - p.x), abs(e.y - p.y))
                if distance > 2:
                    return False
            return x0 <= e.x <= x1 and y0 <= e.y <= y1 and (e.x, e.y) in vis

        ents = [{
            'id': self.entity_target_id(lvl, e),
            'x': e.x, 'y': e.y, 'ch': e.char, 'name': e.name,
            'hp': e.hp, 'maxhp': e.maxhp, 'kind': e.kind,
            'coat_variant': int(getattr(e, 'coat_variant', 0)),
            'pet_affection': int(getattr(e, 'pet_affection', 0)),
            'att': ('owned' if e.kind == 'livestock' and getattr(e, 'owner_account', None) == s.name
                    else 'neutral' if e.kind == 'livestock' else e.attitude),
            'mine': bool(e.kind == 'livestock' and getattr(e, 'owner_account', None) == s.name),
            'job': getattr(e, 'profession', None),
            'profession_name': getattr(e, 'profession_name', None),
            'shop_category': getattr(e, 'shop_category', None),
            'current_task': getattr(e, 'current_task', None),
            'chatter': getattr(e, 'chatter', None),
            'elder': bool(getattr(e, 'elder', False)),
            'angry': bool(getattr(e, 'angry', False)),
            'owner': getattr(e, 'owner', None),
            'owner_name': getattr(e, 'owner_name', None),
            'owner_account': getattr(e, 'owner_account', None),
            'livestock_type': getattr(e, 'livestock_type', None),
            'fed': bool(getattr(e, 'fed', False)),
            'product_ready': bool(getattr(e, 'product_ready', False)),
            'product_progress': int(getattr(e, 'product_progress', 0)),
            'village': getattr(e, 'village', -1),
            'settlement_id': getattr(e, 'settlement_id', None),
            'caravan_active': bool(getattr(e, 'caravan_active', False)),
            'caravan_status': getattr(e, 'caravan_status', None),
            'caravan_destination': getattr(e, 'caravan_destination', None),
            'cargo': dict(getattr(e, 'cargo', {}) or {}),
            'work_pos': list(getattr(e, 'work_pos', (e.x, e.y))),
            'schedule_target': list(getattr(e, 'schedule_target', (e.x, e.y))),
            'status': (livestock_status(e) if e.kind == 'livestock' else None),
        } for e in lvl.entities if e.hp > 0 and in_window(e)]
        crops = []
        # Передаём и запомненные грядки: оригинальный рендер сохраняет их
        # внешний вид в тумане войны после ухода игрока.
        for (cx, cy), value in lvl.crops.items():
            if (cx, cy) in seen and x0 <= cx <= x1 and y0 <= cy <= y1:
                c = _normalize_crop_state(value)
                limit = c.get('grow_ticks_override', CROPS[c['crop_id']]['grow_ticks'])
                crops.append({'x': cx, 'y': cy, 'crop': c['crop_id'],
                              'growth': c['growth'], 'limit': limit,
                              'ready': c['growth'] >= limit})
        structures = []
        for structure in getattr(lvl, 'structures', ()) or ():
            if isinstance(structure, dict):
                station_id, sx, sy = structure.get('type'), structure.get('x'), structure.get('y')
            else:
                station_id = getattr(structure, 'type', None)
                sx, sy = getattr(structure, 'x', None), getattr(structure, 'y', None)
            station = CRAFTING_STATIONS.get(station_id)
            if (not isinstance(station, dict) or type(sx) is not int
                    or type(sy) is not int or (sx, sy) not in seen
                    or not (x0 <= sx <= x1 and y0 <= sy <= y1)):
                continue
            structures.append({
                'type': station_id, 'x': sx, 'y': sy,
                'name': station['name'],
                'glyph': station.get('glyph', '?'),
            })
        furniture = []
        for item in getattr(lvl, 'city_furniture', ()) or ():
            sx, sy = item.get('x'), item.get('y')
            if (type(sx) is not int or type(sy) is not int
                    or (sx, sy) not in seen
                    or not (x0 <= sx <= x1 and y0 <= sy <= y1)):
                continue
            furniture.append({'type': item['type'], 'x': sx, 'y': sy})
        others = [{
            'id': o.id, 'name': o.name, 'x': o.player.x, 'y': o.player.y,
            'hp': o.player.hp, 'maxhp': o.player.maxhp,
            'level': o.player.level,
            'weapon': o.player.equipped_weapon,
            'armor': o.player.equipped_armor,
            'tool': o.player.equipped_tool,
            'facing_angle': round(getattr(o, 'facing_angle', 45.0), 2),
        } for o in self.players_on(lvl)
                  if o is not s and (o.player.x, o.player.y) in vis]
        biome = lvl.biomes[p.y][p.x] if lvl.biomes else None
        settlement = next((
            village for village in getattr(lvl, "settlements", ())
            if (village.bounds[0] <= p.x <= village.bounds[2]
                and village.bounds[1] <= p.y <= village.bounds[3])
        ), None)
        if lvl.is_dungeon:
            place_name = f"{lvl.name} · глубина {lvl.depth}"
        elif getattr(lvl, 'region_id', 'heartlands') != 'heartlands':
            place_name = getattr(lvl, 'region_name', lvl.name)
        elif settlement is not None:
            place_name = settlement.name
        elif isinstance(biome, int) and 0 <= biome < len(BIOME_NAME):
            place_name = BIOME_NAME[biome]
        else:
            place_name = lvl.name

        quest = None
        if p.quest in QUESTS:
            sync_quest_progress(p)
            q = QUESTS[p.quest]
            quest = {'id': p.quest, 'text': q['text'], 'target': q['target'],
                     'progress': min(p.quest_progress, q['target'])}
        # Story progress has its own wire field below. Never encode a story
        # quest ID in the ordinary QUESTS-backed "quest" field.
        return {
            't': 'state',
            'tick': self.shared.get('clock', 0),
            'mode': s.view['mode'],
            'combat_turn': s.view['combat_turn'],
            'day': {'number': self.shared['day_number'],
                    'tick': self.shared['day_tick'],
                    'phase': self.shared['day_phase']},
            'level': {'name': lvl.name, 'place_name': place_name,
                      'region_id': getattr(lvl, 'region_id', 'heartlands'),
                      'region_name': getattr(lvl, 'region_name', lvl.name),
                      'depth': lvl.depth, 'dungeon': lvl.is_dungeon,
                      'w': lvl.w, 'h': lvl.h,
                      'view_radius': lvl.view_radius,
                      'biome': (lvl.biomes[p.y][p.x] if lvl.biomes else 0),
                      'villages': [list(v) for v in lvl.villages],
                      'structures': structures, 'furniture': furniture},
            'view': {'x0': x0, 'y0': y0, 'rows': rows},
            'entities': ents,
            'crops': crops,
            'players': others,
            'dead': p.hp <= 0,
            'me': {
                'id': s.id, 'name': s.name, 'creative': s.creative,
                'x': p.x, 'y': p.y,
                'hp': p.hp, 'maxhp': p.maxhp,
                'level': p.level, 'xp': p.xp, 'xp_next': xp_to_next(p.level),
                'skill_points': p.skill_points, 'skills': dict(p.skills),
                'gold': p.gold, 'kills': p.kills,
                'weapon_bonus': p.weapon,
                'weapon': p.equipped_weapon, 'armor': p.equipped_armor,
                'armor_defense': (ITEMS.get(p.equipped_armor) or {}).get('defense', 0),
                'tool': p.equipped_tool,
                'move_locked_until_tick': s.move_locked_until_tick,
                'crop': p.selected_crop, 'water': p.watering_can_uses,
                'quest': quest,
                'quests_done': sorted(p.quests_done),
                'story_quest': (
                    {'id': p.story_quest['id'], 'stage': p.story_quest['stage'],
                     'text': ('Поговорить с торговцем' if p.story_quest['stage'] == 'find_trader'
                              else 'Вернуться к Старейшине')}
                    if p.story_quest else None
                ),
                'story_quests_done': sorted(p.story_quests_done),
                'inventory': [[i, n] for i, n in p.inventory.stacks()],
            },
        }

    def flush(self, s, ack=None, result_text=None):
        """Отправляет журнал/состояние и request-correlated результат действия."""
        lines = s.view['log']
        if lines:
            s.send({'t': 'log', 'lines': lines[:]})
            lines.clear()
        if ack is not None and result_text:
            s.send({'t': 'result', 'req_id': ack, 'text': str(result_text)})
        if s.dirty:
            packet = self.build_state(s)
            if ack is not None:
                packet['ack'] = ack
            s.send(packet)
            s.dirty = False
        elif ack is not None:
            s.send({'t': 'ack', 'req_id': ack})

    # ---------- Действия игроков ----------
    def handle(self, s, msg):
        kind = msg.get('t')
        handler = getattr(self, f'act_{kind}', None) if isinstance(kind, str) else None
        req_id = msg.get('req_id')
        now = time.monotonic()
        if now - s.message_window >= 1.0:
            s.message_window = now
            s.message_count = 0
        s.message_count += 1
        if s.message_count > 40:
            if req_id is not None:
                s.send({'t': 'error', 'code': 'rate_limit', 'req_id': req_id,
                        'text': 'Слишком много команд. Подожди секунду.'})
                s.send({'t': 'ack', 'req_id': req_id})
            return
        if handler is None:
            s.send({'t': 'error', 'code': 'unknown_command', 'req_id': req_id,
                    'text': f'Неизвестная команда: {kind!r}'})
            if req_id is not None:
                s.send({'t': 'ack', 'req_id': req_id})
            return
        if s.player.hp <= 0 and kind not in ('chat', 'respawn', 'ping', 'resize'):
            if req_id is not None:
                s.send({'t': 'error', 'code': 'player_dead', 'req_id': req_id,
                        'text': 'Нельзя выполнить действие, пока персонаж погиб.'})
                s.send({'t': 'ack', 'req_id': req_id})
            return
        wait = COOLDOWN.get(kind, DEFAULT_COOLDOWN)
        elapsed = now - s.last_action.get(kind, 0)
        if kind not in ('chat', 'ping', 'resize') and elapsed < wait:
            if req_id is not None:
                retry_after = round(wait - elapsed, 2)
                s.send({
                    't': 'error', 'code': 'cooldown', 'req_id': req_id,
                    'retry_after': retry_after,
                    'text': f'Подожди ещё {retry_after:.2f} с. перед следующим действием.',
                })
                s.send({'t': 'ack', 'req_id': req_id})
            return
        s.last_action[kind] = now
        log_start = len(s.view['log'])
        handler(s, msg)
        action_lines = s.view['log'][log_start:]
        result_text = action_lines[-1] if action_lines else None
        if kind not in ('ping', 'chat'):
            s.dirty = True
            self.flush(s, ack=req_id, result_text=result_text)
        elif req_id is not None:
            s.send({'t': 'ack', 'req_id': req_id})

    @staticmethod
    def _dir(msg):
        dx, dy = msg.get('dx'), msg.get('dy')
        if (isinstance(dx, int) and isinstance(dy, int)
                and not isinstance(dx, bool) and not isinstance(dy, bool)
                and max(abs(dx), abs(dy)) == 1):
            return dx, dy
        return None

    def act_ping(self, s, msg):
        s.send({'t': 'pong'})

    def act_resize(self, s, msg):
        """Update the per-session map window after a terminal resize."""
        half_w = msg.get('half_w')
        half_h = msg.get('half_h')
        if type(half_w) is int:
            s.half_w = max(5, min(MAX_HALF_W, half_w))
        if type(half_h) is int:
            s.half_h = max(5, min(MAX_HALF_H, half_h))

    def act_chat(self, s, msg):
        text = ''.join(ch for ch in str(msg.get('text', ''))
                       if ch.isprintable()).strip()[:200]
        if not text:
            return

        parts = text.split()
        command = parts[0].casefold()
        if command == ':creative':
            self._handle_creative_chat_command(s, parts[1:])
            return
        if command == ':tp':
            self._handle_teleport_chat_command(s, parts[1:])
            return

        self.broadcast({'t': 'chat', 'from': s.name, 'text': text})

    def _handle_creative_chat_command(self, s, arguments):
        """Toggle creative mode for this player only."""
        if len(arguments) != 1 or arguments[0].casefold() not in ('on', 'off'):
            s.say('Использование: :creative on|off')
        elif arguments[0].casefold() == 'on':
            if s.creative:
                s.say('Творческий режим уже включён.')
            else:
                s.creative = True
                self._grant_creative_inventory(s.player)
                s.say('Творческий режим включён. Все предметы пополнены до 999 шт.')
        else:
            if s.creative:
                s.creative = False
                s.say('Творческий режим выключен. Выданные предметы остаются в рюкзаке.')
            else:
                s.say('Творческий режим уже выключен.')

        # Creative mode and its inventory are part of the player's state.
        s.dirty = True
        self.flush(s)

    def _handle_teleport_chat_command(self, s, arguments):
        """Handle private :tp commands without broadcasting them to other players."""
        if not s.creative:
            s.say('Телепортация доступна в творческом режиме. Включи его: :creative on.')
        elif s.player.hp <= 0:
            s.say('Сначала возродись, затем используй телепорт.')
        elif len(arguments) != 1:
            s.say('Использование: :tp snow|swamp|sand|quarry|forest')
        else:
            aliases = {
                'snow': 'frostlands',
                'swamp': 'swamp',
                'sand': 'desert',
                'quarry': 'quarry',
                'forest': 'heartlands',
            }
            alias = arguments[0].casefold()
            region_id = aliases.get(alias)
            if region_id is None:
                s.say('Неизвестная локация. Используй: :tp snow|swamp|sand|forest')
            else:
                self._teleport_region(s, region_id)

        # Chat normally does not emit a state snapshot. A teleport command may
        # change both the current level and coordinates, so flush its private result.
        self.flush(s)

    def act_respawn(self, s, msg):
        if s.player.hp <= 0:
            self.respawn(s)

    def _teleport_region(self, s, region_id):
        """Move a creative-mode player to a cached surface region."""
        if region_id == "heartlands":
            target = self.world
        elif region_id in REGIONS:
            target = self.get_region(region_id)
        else:
            s.say("Неизвестная локация.")
            return

        if target is s.level:
            s.say(f"Ты уже находишься в локации: {getattr(target, 'region_name', target.name)}.")
            return

        entry = getattr(target, "player_start", None)
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            s.say("У этой локации не настроена точка появления.")
            return

        x, y = self.free_cell_near(
            target, int(entry[0]), int(entry[1]), exclude=s,
        )
        if (not walkable(target.grid, x, y)
                or (x, y) in self.occupied(target, exclude=s)):
            s.say("Не удалось найти свободную точку появления.")
            return

        s.view["current"] = target
        s.player.x, s.player.y = x, y
        s.view["overworld_return"] = None
        s.view["mode"] = MODE_EXPLORE
        s.view["combat_turn"] = 0
        s.view["calm_turns"] = 0
        s.dialogue_id = None
        s.dialogue_node = None
        s.dialogue_npc = None
        s.vis_cache = None
        s.facing_angle = 45.0
        s.dirty = True
        location_name = getattr(target, "region_name", target.name)
        s.say(f"Ты телепортируешься в локацию: {location_name}.")

    def _apply_melee_recovery(self, s, target):
        """Give a living hostile hit in melee one chance to answer before retreat."""
        weapon = ITEMS.get(s.player.equipped_weapon) or {}
        if weapon.get('ammo') or weapon.get('range', 1) > 2:
            return
        if (target.hp <= 0 or getattr(target, 'stunned', 0) > 0
                or not (target.kind == 'enemy'
                        or (target.kind == 'peaceful' and target.angry))):
            return

        can_answer_now = in_reach(
            s.player.x - target.x, s.player.y - target.y,
            getattr(target, 'reach', 1),
        )
        # An in-reach enemy attacks on the next world tick. A target hit by
        # the spear from outside its own reach first needs one tick to close,
        # then another to take its attack decision.
        response_ticks = 1 if can_answer_now else 2
        s.move_locked_until_tick = max(
            s.move_locked_until_tick,
            self.shared.get('clock', 0) + response_ticks,
        )

    def act_move(self, s, msg):
        if self.shared.get('clock', 0) < s.move_locked_until_tick:
            return
        d = self._dir(msg)
        if not d:
            return
        s.facing_angle = math.degrees(math.atan2(d[1], d[0])) % 360
        p, lvl = s.player, s.level
        nx, ny = p.x + d[0], p.y + d[1]
        target = entity_at(lvl.entities, nx, ny)
        if target:
            if target.kind == 'chest':
                if open_chest(s.view, target):
                    self.invalidate_visibility(lvl)
                    if walkable(lvl.grid, nx, ny):
                        p.x, p.y = nx, ny
            elif target.kind == 'peaceful' and target.attitude == 'friendly':
                # Столкновение с дружественным жителем — обычное взаимодействие
                # именно с этой целью, не с произвольным ближайшим NPC.
                self._interact_with_entity(s, target)
            else:
                s.say(f'Путь занят: {target.name}.')
            return
        if any(o is not s and o.player.hp > 0 and (o.player.x, o.player.y) == (nx, ny)
               for o in self.players_on(lvl)):
            return
        # При попытке войти на ресурсную клетку автоматически используем
        # подходящий экипированный инструмент. Сама добыча остаётся серверной.
        if 0 <= nx < lvl.w and 0 <= ny < lvl.h:
            tile = lvl.grid[ny][nx]
            tool_action = ITEMS.get(p.equipped_tool, {}).get('tool_action')
            required_action = {
                config.ROCK: 'mine',
                config.TREE: 'chop',
            }.get(tile)
            if required_action and tool_action == required_action:
                if not use_tool(s.view, *d):
                    return
                self.invalidate_visibility(lvl)

        if not walkable(lvl.grid, nx, ny):
            return
        p.x, p.y = nx, ny
        tile = lvl.grid[ny][nx]
        if self._use_stairs(s, tile):
            return
        self._use_region_exit(s, (nx, ny))

    def _use_stairs(self, s, tile):
        """Activate a staircase immediately when the player enters its tile."""
        player, level = s.player, s.level
        if tile == STAIRS_DOWN:
            if level.is_dungeon and level.depth >= config.DUNGEON_DEPTH:
                s.say('Ниже лестницы нет.')
                return True
            descend(s.view)
        elif tile == STAIRS_UP:
            ascend(s.view)
        else:
            return False

        # Some staircase tiles can be present where no transition is possible
        # (for example, an up-stair tile on the surface). Do not relocate the
        # player unless the level actually changed.
        if s.level is level:
            return True

        player.x, player.y = self.free_cell_near(
            s.level, player.x, player.y, exclude=s,
        )
        return True

    def act_attack(self, s, msg):
        if 'angle' in msg:
            raw_angle = msg['angle']
            if (isinstance(raw_angle, bool)
                    or not isinstance(raw_angle, (int, float))):
                return
            try:
                angle = float(raw_angle)
                if not math.isfinite(angle):
                    return
                angle %= 360
            except (TypeError, ValueError, OverflowError):
                return
        else:
            d = self._dir(msg)
            if not d:
                return
            angle = angle_of(*d)
        s.facing_angle = angle
        target = aim_preview(s.view, angle)[1]
        if target is None:
            s.say('В той стороне никого.')
            return
        locked_target_id = msg.get('target_id')
        if (locked_target_id is not None
                and self.entity_target_id(s.level, target) != str(locked_target_id)):
            s.say('Захваченная цель больше не находится на линии атаки.')
            return
        if target.kind == 'livestock' or getattr(target, 'owner', None) == 'player':
            s.say('Это домашнее животное — его нельзя бить.')
            return
        dmg = player_attack(s.view, target)
        if dmg is None:
            return
        s.say(f'Ты бьёшь: {target.name} -{dmg}')
        if target.kind != 'enemy':
            bystanders = [e for e in s.level.entities
                          if e.kind != 'livestock'
                          and getattr(e, 'owner', None) != 'player']
            if provoke(bystanders, target):
                s.say('Окрестные жители встревожены!')
        if target.hp <= 0:
            handle_kill(s.view, target)
        else:
            self._apply_melee_recovery(s, target)

    def act_wait(self, s, msg):
        pass

    def act_use(self, s, msg):
        item = msg.get('item')
        if item in ITEMS:
            use_item(s.view, item)

    def act_equip(self, s, msg):
        item, p = msg.get('item'), s.player
        if item not in ITEMS or not p.inventory.has(item):
            s.say('Такого предмета нет.')
            return
        info = ITEMS[item]
        if info['kind'] == 'weapon':
            p.equipped_weapon = item
            s.say(f'Экипировано оружие: {info["name"]}.')
        elif info['kind'] == 'armor':
            p.equipped_armor = item
            s.say(f'Экипирован доспех: {info["name"]} (+{info["defense"]} к защите).')
        elif info['kind'] == 'tool':
            p.equipped_tool = item
            s.say(f'Экипирован инструмент: {info["name"]}.')
        elif item in CROP_SEED_TO_ID:
            p.selected_crop = CROP_SEED_TO_ID[item]
            s.say(f'Выбрана культура: {CROPS[p.selected_crop]["name"]}.')
        elif info.get('heal'):
            use_item(s.view, item)
        else:
            s.say(f'{info["name"]}: с этим ничего не сделать.')

    def invalidate_visibility(self, lvl):
        for session in self.sessions.values():
            if session.level is lvl:
                session.vis_cache = None

    def act_tool(self, s, msg):
        d = self._dir(msg)
        if d:
            lvl = s.level
            x, y = s.player.x + d[0], s.player.y + d[1]
            before = lvl.grid[y][x] if 0 <= y < lvl.h and 0 <= x < lvl.w else None
            use_tool(s.view, *d)
            after = lvl.grid[y][x] if before is not None else None
            if before != after:
                self.invalidate_visibility(lvl)

    def act_farm(self, s, msg):
        d = self._dir(msg)
        if d:
            farm_plot(s.view, *d)

    def act_fertilize(self, s, msg):
        d = self._dir(msg)
        if d:
            fertilize_plot(s.view, *d)

    def act_craft(self, s, msg):
        """Единая команда изготовления предметов по любому рецепту."""
        s.say(craft_recipe(s.view, msg.get('recipe')))

    def act_cook(self, s, msg):
        """Старая команда остаётся совместимой и делегирует общий крафт."""
        self.act_craft(s, msg)

    def act_build(self, s, msg):
        """Размещает станцию на соседней клетке с серверной проверкой."""
        direction = self._dir(msg)
        if direction is None:
            s.say('Для установки станции укажи соседнее направление.')
            return
        occupied_players = {
            (other.player.x, other.player.y)
            for other in self.players_on(s.level)
            if other is not s and other.player.hp > 0
        }
        s.say(place_station(
            s.view, msg.get('station'), *direction,
            occupied=occupied_players,
        ))

    def act_skill(self, s, msg):
        skill = msg.get('id')
        if skill in SKILLS:
            success, message = spend_skill_point(s.view, skill)
            if not success:
                s.say(message)

    def act_pet(self, s, msg):
        """Server-authoritative actions for one nearby city cat."""
        target_id = msg.get('target_id')
        if not isinstance(target_id, str) or not target_id:
            s.say('Не удалось определить кошку.')
            return
        target = next((
            entity for entity in s.level.entities
            if entity.hp > 0
            and self.entity_target_id(s.level, entity) == target_id
        ), None)
        if (target is None or target.kind != 'animal'
                or target.char != 'm'
                or getattr(target, 'profession', None) != 'city_pet'):
            s.say('Эта кошка больше не рядом.')
            return
        if max(abs(target.x - s.player.x), abs(target.y - s.player.y)) > 1:
            s.say(f'{target.name} уже убежала. Подойди поближе.')
            return

        action = msg.get('action')
        affection = max(0, int(getattr(target, 'pet_affection', 0)))
        if action == 'pet':
            target.pet_affection = min(100, affection + 1)
            s.say(f'Ты гладишь {target.name}. Она довольно мурлычет и трётся о твою руку.')
        elif action == 'feed':
            feed_item = next((
                item for item in ('fish', 'meat', 'milk', 'egg', 'bread',
                                  'vegetable_stew')
                if s.player.inventory.count(item) > 0
            ), None)
            if feed_item is None:
                s.say('У тебя нет подходящей еды. Кошка охотно съест рыбу, мясо, молоко, яйцо или хлеб.')
                return
            s.player.inventory.set(
                feed_item, s.player.inventory.count(feed_item) - 1,
            )
            target.pet_affection = min(100, affection + 3)
            food_name = ITEMS[feed_item]['name'].lower()
            s.say(f'Ты кормишь {target.name}: {food_name}. Кошка довольно урчит.')
        elif action == 'play':
            target.pet_affection = min(100, affection + 2)
            target.play_target = (s.player.x, s.player.y)
            target.play_until_clock = int(self.shared.get('clock', 0)) + 12
            target.current_task = 'играет с тобой'
            s.say(f'Ты играешь с {target.name}. Кошка ловит воображаемую добычу и увязывается следом.')
        else:
            s.say('Неизвестное действие с кошкой.')
            return

        # A tiny easter egg: the cat speaks only after a successful interaction.
        if RNG.random() < 0.005:
            quote = RNG.choice((
                'Миска сама себя не наполнит. Просто напоминаю.',
                'Я не сплю. Я провожу важное исследование подоконника.',
                'Ты опять поставил миску не на ту сторону комнаты.',
                'Скажи кузнецу, что его сапог — отличная лежанка.',
                'Наконец-то кто-то из людей понял правила приличия.',
            ))
            s.say(f'{target.name} неожиданно говорит: «{quote}»')
            s.dialogue_id = 'city_cat_easter_egg'
            s.dialogue_node = 'speech'
            s.dialogue_npc = target
            s.send({
                't': 'dialog', 'kind': 'npc',
                'dialogue_id': 'city_cat_easter_egg',
                'name': target.name, 'node': 'speech',
                'text': quote, 'choices': [],
            })

    def act_interact(self, s, msg):
        """Interact with nearby entities; stairs activate when entered."""
        near = self.adjacent_entities(s)
        if not near:
            s.say('Рядом нет объектов или существ для взаимодействия.')
            return
        index = msg.get('index', 0)
        if isinstance(index, bool) or not isinstance(index, int):
            index = 0
        if not 0 <= index < len(near):
            index = 0
        target = near[index]
        self._interact_with_entity(s, target)

    def _interact_with_entity(self, s, target):
        """Run the normal interaction for one exact nearby entity."""
        job = getattr(target, 'profession', None)
        if target.kind == 'chest':
            open_chest(s.view, target)
        elif (job == 'elder' or getattr(target, 'elder', False)) \
                and target.attitude != 'hostile':
            self.start_npc_dialogue(s, target, 'elder')
        elif target.kind == 'peaceful' and not target.angry and (
                getattr(target, 'shop_category', None)
                or job in ('trader', 'north_trader', 'desert_trader')
        ):
            if self.trader_open(target) and self.shared['day_phase'] == 'day':
                quest = s.player.story_quest
                if (job == 'trader' and quest
                        and quest.get('id') == 'lost_caravan'
                        and quest.get('stage') == 'find_trader'):
                    quest['stage'] = 'report'
                    s.say('Торговец рассказал: караван задержался у разбитого моста к северу от деревни. Вернись к Старейшине.')
                s.send({
                    't': 'dialog', 'kind': 'trader', 'name': target.name,
                    'specialty': getattr(target, 'profession_name', None),
                    'shop_category': getattr(target, 'shop_category', None) or 'general',
                    'npc_id': self.entity_target_id(s.level, target),
                })
            else:
                task = getattr(target, 'current_task', None) or 'отдыхает'
                s.say(f'{target.name} сейчас не принимает посетителей: {task}.')
                self.send_entity_info(s, target)
        elif target.kind == 'peaceful' and not target.angry:
            if job in ('city_guard', 'city_captain', 'city_gate_guard'):
                dialogue_id = 'city_guard'
            elif job in ('city_clerk', 'city_magistrate', 'city_scribe'):
                dialogue_id = 'city_official'
            elif job in ('city_blacksmith', 'city_carpenter',
                         'city_leatherworker', 'city_alchemist'):
                dialogue_id = 'city_craftsman'
            else:
                dialogue_id = job if job in (
                    'guard', 'crop_farmer', 'herder', 'resident',
                    'quarry_guide',
                ) else 'resident'
            self.start_npc_dialogue(s, target, dialogue_id)
        else:
            self.send_entity_info(s, target)

    def start_npc_dialogue(self, s, npc, dialogue_id):
        """Open a server-controlled dialogue with a nearby living NPC."""
        node = dialogue_engine.start(dialogue_id, self.dialogue_context(s))
        s.dialogue_id = dialogue_id
        s.dialogue_node = node['node']
        s.dialogue_npc = npc
        s.send({
            't': 'dialog', 'kind': 'npc', 'dialogue_id': dialogue_id,
            'name': npc.name, 'node': node['node'],
            'text': node['text'], 'choices': node['choices'],
        })

    @staticmethod
    def dialogue_context(s):
        player = s.player
        story_quest = player.story_quest
        ordinary_quest = QUESTS.get(player.quest)
        if ordinary_quest is not None:
            sync_quest_progress(player)
        ordinary_ready = bool(
            ordinary_quest is not None
            and player.quest_progress >= ordinary_quest['target']
        )
        available_quests = (
            [
                quest_id for quest_id in QUEST_ORDER
                if quest_id in QUESTS and quest_id not in player.quests_done
            ]
            if player.quest is None else []
        )
        context = {
            'caravan_available': (
                story_quest is None
                and 'lost_caravan' not in player.story_quests_done
            ),
            'caravan_active': bool(
                story_quest and story_quest['stage'] == 'find_trader'
            ),
            'caravan_ready': bool(
                story_quest and story_quest['stage'] == 'report'
            ),
            'ordinary_quest_available': bool(available_quests),
            'ordinary_quests_finished': (
                player.quest is None and not available_quests
            ),
            'ordinary_quest_active': ordinary_quest is not None,
            'ordinary_quest_ready': ordinary_ready,
            'ordinary_quest_incomplete': (
                ordinary_quest is not None and not ordinary_ready
            ),
        }
        context.update({
            f'ordinary_quest_available_{quest_id}': quest_id in available_quests
            for quest_id in QUEST_ORDER
        })
        return context

    def apply_dialogue_effect(self, s, effect):
        """Apply trusted effects attached to a validated dialogue choice."""
        if isinstance(effect, str) and effect.startswith('accept_ordinary_quest:'):
            quest_id = effect.partition(':')[2]
            if (quest_id not in QUESTS or s.player.quest is not None
                    or quest_id in s.player.quests_done):
                return False
            s.player.quest = quest_id
            s.player.quest_progress = 0
            sync_quest_progress(s.player)
            s.say(f'Новое задание: {QUESTS[quest_id]["text"]}.')
            return True
        if effect == 'accept_ordinary_quest':
            if s.player.quest is not None or next_quest(s.player) is None:
                return False
            s.say(quest_action(s.view))
            return s.player.quest is not None
        if effect == 'ordinary_quest_status':
            quest = QUESTS.get(s.player.quest)
            if quest is None:
                return False
            sync_quest_progress(s.player)
            s.say(
                f'Твоё поручение: {quest["text"]}. '
                f'Прогресс: {s.player.quest_progress}/{quest["target"]}.'
            )
            return True
        if effect == 'complete_ordinary_quest':
            quest = QUESTS.get(s.player.quest)
            if quest is None:
                return False
            sync_quest_progress(s.player)
            if s.player.quest_progress < quest['target']:
                return False
            s.say(quest_action(s.view))
            return True
        if effect == 'cancel_ordinary_quest':
            quest = QUESTS.get(s.player.quest)
            if quest is None:
                return False
            sync_quest_progress(s.player)
            if s.player.quest_progress >= quest['target']:
                return False
            s.player.quest = None
            s.player.quest_progress = 0
            s.say('Поручение отменено.')
            return True
        if effect == 'accept_caravan':
            if s.player.story_quest is not None or 'lost_caravan' in s.player.story_quests_done:
                return False
            s.player.story_quest = {'id': 'lost_caravan', 'stage': 'find_trader'}
            s.say('Сюжетное задание принято: расспроси торговца о пропавшем караване.')
            return True
        if effect == 'complete_caravan':
            quest = s.player.story_quest
            if not quest or quest.get('id') != 'lost_caravan' or quest.get('stage') != 'report':
                return False
            s.player.gold += 50
            levels = gain_xp(s.view, 30)
            s.player.story_quests_done.add('lost_caravan')
            s.player.story_quest = None
            s.say('Сюжетное задание выполнено: +50 золота, +30 опыта.')
            if levels:
                s.say(f'Новый уровень: {s.player.level}!')
            return True
        return True

    def act_dialogue(self, s, msg):
        """Advance or close the active dialogue; choices are validated server-side."""
        npc = s.dialogue_npc
        # Proximity is required to start a conversation, but an active one
        # remains valid if the NPC is displaced by another world event. Normal
        # schedule movement is paused separately while a player is talking.
        if (s.dialogue_id is None or npc is None or npc.hp <= 0
                or npc not in s.level.entities):
            s.dialogue_id = s.dialogue_node = s.dialogue_npc = None
            s.send({'t': 'dialog_end', 'reason': 'conversation_unavailable'})
            return

        choice_id = msg.get('choice')
        if choice_id == '__close__':
            s.dialogue_id = s.dialogue_node = s.dialogue_npc = None
            s.send({'t': 'dialog_end', 'reason': 'closed'})
            return
        if not isinstance(choice_id, str):
            s.send({'t': 'error', 'code': 'invalid_dialogue_choice',
                    'text': 'Некорректный вариант ответа.'})
            return
        context = self.dialogue_context(s)
        try:
            choice = dialogue_engine.get_choice(
                s.dialogue_id, s.dialogue_node, choice_id, context)
            next_node = dialogue_engine.choose(
                s.dialogue_id, s.dialogue_node, choice_id, context)
        except ValueError:
            # A bad choice is a rejected input, not a reason to end the dialogue.
            s.send({'t': 'error', 'code': 'invalid_dialogue_choice',
                    'text': 'Этот вариант ответа недоступен.'})
            return
        except OSError:
            log.exception('failed to load dialogue %s', s.dialogue_id)
            s.dialogue_id = s.dialogue_node = s.dialogue_npc = None
            s.send({'t': 'error', 'code': 'invalid_dialogue_choice',
                    'text': 'Не удалось загрузить диалог.'})
            return
        if not self.apply_dialogue_effect(s, choice.get('effect')):
            s.send({'t': 'error', 'code': 'dialogue_effect_rejected',
                    'text': 'Это действие сейчас недоступно.'})
            return
        if next_node is None:
            s.dialogue_id = s.dialogue_node = s.dialogue_npc = None
            s.send({'t': 'dialog_end', 'reason': 'finished'})
            return
        try:
            node = dialogue_engine.get_node(
                s.dialogue_id, next_node, self.dialogue_context(s))
        except OSError:
            log.exception('failed to load dialogue %s', s.dialogue_id)
            node = None
        except ValueError:
            node = None
        if node is None:
            s.dialogue_id = s.dialogue_node = s.dialogue_npc = None
            s.send({'t': 'error', 'code': 'invalid_dialogue_node',
                    'text': 'Не удалось продолжить разговор.'})
            return
        s.dialogue_node = node['node']
        s.send({
            't': 'dialog', 'kind': 'npc', 'dialogue_id': s.dialogue_id,
            'name': npc.name, 'node': node['node'],
            'text': node['text'], 'choices': node['choices'],
        })

    @staticmethod
    def send_entity_info(s, target):
        s.send({'t': 'entity', 'name': target.name, 'hp': target.hp,
                'maxhp': target.maxhp, 'att': target.attitude,
                'job': getattr(target, 'profession_name', None),
                'task': getattr(target, 'current_task', None),
                'cargo': dict(target.cargo) if target.cargo else None})

    # ---------- Ферма ----------
    def livestock_data(self, s):
        animals = husbandry.owned_livestock(s.view, account=s.name)
        return {'t': 'livestock', 'max': MAX_LIVESTOCK,
                'gold': s.player.gold, 'hay': s.player.inventory.count('hay'),
                'prices': {k: {'name': v['name'], 'price': v['price']}
                           for k, v in LIVESTOCK.items()},
                'animals': [{'kind': a.livestock_type,
                             'name': LIVESTOCK[a.livestock_type]['name'],
                             'x': a.x, 'y': a.y, 'ready': a.product_ready,
                             'fed': a.fed, 'product_progress': a.product_progress,
                             'status': livestock_status(a)} for a in animals]}

    def act_livestock(self, s, msg):
        """Ферма игрока: action = list | buy | feed | feed_all | collect | collect_all."""
        if s.level is not self.world:
            s.say('Животными можно управлять только на поверхности.')
            return
        action = msg.get('action', 'list')
        animals = husbandry.owned_livestock(s.view, account=s.name)
        index = msg.get('index')
        animal = (animals[index] if isinstance(index, int) and not isinstance(index, bool)
                  and 0 <= index < len(animals) else None)
        result = None
        if action == 'buy':
            kind = msg.get('kind')
            if kind in LIVESTOCK:
                other_players = [other.player for other in self.players_on(self.world)
                                 if other is not s and other.player.hp > 0]
                result = husbandry.buy_livestock(
                    s.view, kind, other_players=other_players, account=s.name)
        elif action == 'feed' and animal:
            result = husbandry.feed_livestock(s.view, animal)
        elif action == 'feed_all':
            result = husbandry.feed_all_livestock(s.view, account=s.name)
        elif action == 'collect' and animal:
            result = husbandry.collect_livestock(s.view, animal)
        elif action == 'collect_all':
            result = husbandry.collect_all_livestock(s.view, account=s.name)
        if result:
            s.say(result)
        s.send(self.livestock_data(s))

    # ---------- Деревня ----------
    def act_village(self, s, msg):
        """Обзор деревни — у Старейшины, в любое время суток."""
        elder = next((e for e in self.adjacent_entities(s)
                      if (getattr(e, 'profession', None) == 'elder' or getattr(e, 'elder', False))
                      and e.attitude != 'hostile'), None)
        if elder is None:
            s.say('Обзор деревни доступен рядом со Старейшиной.')
            return
        raw = getattr(elder, 'settlement_id', None)
        if raw is None or raw < 0:
            raw = getattr(elder, 'village', 0)
        village_id = int(raw)
        settlements = getattr(self.world, 'settlements', [])
        if not 0 <= village_id < len(settlements):
            s.say('Для этой деревни пока нет экономических данных.')
            return
        st = settlements[village_id]
        counts = {}
        for e in self.world.entities:
            if (e.kind == 'animal' and getattr(e, 'village', -1) == village_id
                    and getattr(e, 'owner', None) == 'local'):
                species = getattr(e, 'pen_species', None)
                if species in LIVESTOCK:
                    name = LIVESTOCK[species]['name']
                    counts[name] = counts.get(name, 0) + 1
        trader = next((e for e in self.world.entities
                       if getattr(e, 'settlement_id', None) == village_id
                       and getattr(e, 'profession', None) == 'trader'), None)
        trader_text = None
        if trader is not None:
            status = getattr(trader, 'caravan_status', None)
            if status:
                dest = getattr(trader, 'caravan_destination', None)
                dest_name = (settlements[dest].name if isinstance(dest, int)
                             and 0 <= dest < len(settlements) else 'неизвестное поселение')
                trader_text = ('Караван: ' + ('везёт груз' if status == 'outbound'
                                              else 'возвращается') + f' → {dest_name}')
            else:
                trader_text = 'Торговец: ' + str(getattr(trader, 'current_task', None) or 'на рынке')
        items = lambda d: {k: v for k, v in sorted(d.items())}
        trader_details = None
        if trader is not None:
            trader_details = {
                'name': trader.name, 'x': trader.x, 'y': trader.y,
                'profession_name': getattr(trader, 'profession_name', None),
                'current_task': getattr(trader, 'current_task', None),
                'caravan_status': getattr(trader, 'caravan_status', None),
                'caravan_destination': getattr(trader, 'caravan_destination', None),
                'cargo': dict(getattr(trader, 'cargo', {}) or {}),
            }
        s.send({
            't': 'village', 'name': st.name, 'population': st.population,
            'treasury': st.treasury, 'specialty': st.specialty,
            'houses': st.buildings.get('houses', 0), 'fields': len(st.farm_plots),
            'pens': [LIVESTOCK[k]['name'].lower() for k in getattr(st, 'pens', {})
                     if k in LIVESTOCK],
            'animals': counts,
            'professions': {PROFESSION_NAMES.get(r, r): n
                            for r, n in sorted(st.profession_counts.items())},
            'stock': items(st.stockpile), 'cargo': items(st.trader_cargo or {}),
            'trader': trader_text, 'trader_details': trader_details,
            'settlement_names': [settlement.name for settlement in settlements],
        })

    def adjacent_entities(self, s):
        p = s.player
        near = [e for e in s.level.entities if e.hp > 0
                and max(abs(e.x - p.x), abs(e.y - p.y)) <= 1]
        near.sort(key=lambda e: (max(abs(e.x - p.x), abs(e.y - p.y)),
                                 e.y, e.x, e.name))
        return near

    # ---------- Торговля ----------
    @staticmethod
    def trader_open(e):
        return (getattr(e, 'current_task', None) == 'торгует на рынке'
                and (e.x, e.y) == getattr(e, 'schedule_target', (e.x, e.y)))

    @staticmethod
    def merchant_item_allowed(npc, item_id):
        """Check an offer against the selected merchant's specialty."""
        if not isinstance(item_id, str):
            return False
        category = getattr(npc, 'shop_category', None) or 'general'
        if item_id == '__upgrade_weapon__':
            return category == 'weapons'
        info = ITEMS.get(item_id)
        if not isinstance(info, dict) or 'price' not in info:
            return False
        kind = info.get('kind')
        if category == 'weapons':
            return kind == 'weapon' or item_id in {'arrow', 'bolt', 'stone'}
        if category == 'armor':
            return kind == 'armor'
        if category == 'food':
            return kind == 'consumable'
        if category == 'materials':
            return kind == 'material'
        if category == 'tools':
            return kind == 'tool'
        return True

    @staticmethod
    def merchant_offers(npc, player):
        """Build the authoritative catalogue for one specialist merchant."""
        tier = min(max(0, int(getattr(npc, 'village', 0) or 0)), 2)
        offers = [
            {'id': item_id, 'name': info['name'], 'price': info['price']}
            for item_id, info in ITEMS.items()
            if (info.get('shop_tier', 99) <= tier
                and GameServer.merchant_item_allowed(npc, item_id))
        ]
        category = getattr(npc, 'shop_category', None) or 'general'
        if category == 'weapons' and player.weapon < MAX_WEAPON_UPGRADE:
            offers.append({
                'id': '__upgrade_weapon__',
                'name': 'Улучшить оружие (+1 к урону)',
                'price': weapon_upgrade_cost(player),
            })
        return offers

    def trade_partner(self, s, need_elder=False, ignore_time=False,
                      npc_id=None):
        """Find an adjacent merchant, optionally matching the exact interacted NPC."""
        if not ignore_time and self.shared['day_phase'] != 'day':
            s.say('Торговля идёт только днём.')
            return None
        for e in self.adjacent_entities(s):
            job = getattr(e, 'profession', None)
            if npc_id is not None and self.entity_target_id(s.level, e) != npc_id:
                continue
            if e.kind != 'peaceful' or e.angry:
                continue
            is_elder = job == 'elder' or bool(getattr(e, 'elder', False))
            is_merchant = (
                bool(getattr(e, 'shop_category', None))
                or job in ('trader', 'north_trader', 'desert_trader')
            )
            if need_elder:
                if not is_elder:
                    continue
            elif not (is_merchant or is_elder):
                continue
            if not is_elder and not self.trader_open(e):
                continue
            return e
        if need_elder:
            s.say('Рядом нет Старейшины.')
        else:
            s.say('Рядом нет открытого торговца.')
        return None

    def act_trade(self, s, msg):
        action = msg.get('action')
        if not isinstance(action, str):
            s.say('Неизвестное торговое действие.')
            return
        if action == 'quest':
            if self.trade_partner(s, need_elder=True, ignore_time=True):
                s.say(quest_action(s.view))
            return

        npc = self.trade_partner(s, npc_id=msg.get('npc_id'))
        if npc is None:
            return
        category = getattr(npc, 'shop_category', None)
        simple = {
            'buy_potion': buy_potion,
            'upgrade_weapon': upgrade_weapon,
            'sell_meat': sell_meat,
        }
        if action in simple:
            allowed = (
                action == 'sell_meat'
                or category is None
                or category == 'general'
                or (action == 'buy_potion' and category == 'food')
                or (action == 'upgrade_weapon' and category == 'weapons')
            )
            if not allowed:
                s.say('Этот торговец не предоставляет такую услугу.')
            else:
                s.say(simple[action](s.view))
        elif action == 'sell':
            item, amount = msg.get('item'), msg.get('amount', 1)
            if amount == 'all' and item in ITEMS:
                amount = s.player.inventory.count(item)
            if isinstance(amount, int) and not isinstance(amount, bool):
                s.say(sell_item(s.view, item, amount))
        elif action == 'shop_buy':
            item_id = msg.get('item')
            if not self.merchant_item_allowed(npc, item_id):
                s.say('Этого товара нет в ассортименте этой лавки.')
            elif item_id == '__upgrade_weapon__':
                s.say(upgrade_weapon(s.view))
            else:
                tier = min(getattr(npc, 'village', 0), 2)
                info = ITEMS.get(item_id)
                if (not info or 'price' not in info
                        or info.get('shop_tier', 99) > tier):
                    s.say('Этого здесь не продают.')
                elif s.player.gold < info['price']:
                    s.say('Не хватает золота.')
                else:
                    s.player.gold -= info['price']
                    s.player.inventory.add(item_id)
                    s.say(f'Куплено: {info["name"]}.')
        elif action == 'shop':
            title = getattr(npc, 'profession_name', None) or npc.name
            if category == 'weapons':
                title = f'Оружейная лавка · {npc.name}'
            elif category == 'armor':
                title = f'Доспешная лавка · {npc.name}'
            elif category == 'food':
                title = f'Провизия · {npc.name}'
            elif category == 'materials':
                title = f'Материалы · {npc.name}'
            elif category == 'tools':
                title = f'Инструменты · {npc.name}'
            s.send({
                't': 'shop', 'title': title,
                'items': self.merchant_offers(npc, s.player),
            })

    # ---------- Игровой тик ----------
    def tick(self):
        if not self.sessions:
            return
        sh = self.shared
        sh['clock'] = sh.get('clock', 0) + 1
        # Все активные игроки поверхности должны блокировать клетки для NPC.
        sh['player_cells'] = {
            (s.player.x, s.player.y)
            for s in self.sessions.values()
            if s.level is self.world and s.player.hp > 0
        }
        # A villager remains stationary while any player is talking to them.
        sh['dialogue_npc_ids'] = {
            id(session.dialogue_npc)
            for session in self.sessions.values()
            if (session.dialogue_id is not None
                and session.dialogue_npc is not None
                and session.level is self.world)
        }
        try:
            for name, callback, args in (
                ('day_clock', advance_day_clock, (sh,)),
                ('crops', _advance_crops, (sh,)),
                ('livestock', advance_livestock, (sh,)),
                ('villagers', update_villagers, (sh,)),
                ('village_production', advance_village_production, (sh,)),
            ):
                try:
                    callback(*args)
                except Exception:
                    log.exception('ошибка подсистемы игрового тика: %s', name)

            levels = {}
            for session in list(self.sessions.values()):
                levels.setdefault(id(session.level), (session.level, []))[1].append(session)
            for lvl, group in levels.values():
                try:
                    self.step_level(lvl, group)
                except Exception:
                    log.exception('ошибка AI уровня %s', getattr(lvl, 'name', '?'))

            now = time.monotonic()
            for session in list(self.sessions.values()):
                try:
                    if session.player.hp <= 0:
                        if session.dead_at is None:
                            session.dead_at = now
                            session.say(f'Ты погибаешь... Возрождение через {int(RESPAWN_SECONDS)} с.')
                        elif now - session.dead_at >= RESPAWN_SECONDS:
                            self.respawn(session)
                except Exception:
                    log.exception('ошибка обработки смерти игрока %s', session.name)
        finally:
            global_lines, sh['log'] = sh['log'][:], []
            private_livestock = sh.pop('_livestock_notifications', [])
            for owner, message in private_livestock:
                recipient = self.sessions.get(owner)
                if recipient is not None:
                    recipient.view['log'].append(message)
            for session in list(self.sessions.values()):
                try:
                    if global_lines:
                        session.view['log'].extend(global_lines)
                    session.dirty = True
                    self.flush(session)
                except Exception:
                    log.exception('ошибка отправки состояния игроку %s', session.name)

    def step_level(self, lvl, group):
        """Один шаг существ уровня: срочные цели обрабатываются сразу, фоновые — по расписанию."""
        grid = lvl.grid
        alive = [s for s in group if s.player.hp > 0]
        occupied = self.occupied(lvl)
        tick = self.shared.get('clock', 0)
        players = tuple(session.player for session in alive)
        update_ambient_chatter(lvl, players, tick)
        _share_wildlife_alarm(lvl.entities, players, grid, tick)
        path_budget = PathfindingBudget(
            bfs_step,
            max_requests=max(16, min(64, 8 + len(lvl.entities) // 8 + len(alive) * 4)),
            bfs_path=bfs_path,
        )
        actor = lambda session: session.player
        dialogue_npc_ids = self.shared.get('dialogue_npc_ids', ())

        for m in rotated_entities(lvl.entities, tick):
            try:
                if m.hp <= 0 or m.kind == 'chest':
                    continue
                if getattr(m, 'profession', None) and not m.angry:
                    continue   # мирные жители живут по расписанию (update_villagers)
                if getattr(m, 'stunned', 0) > 0:
                    m.stunned -= 1
                    continue

                if m.kind != 'livestock':
                    nearest_distance = min(
                        (max(abs(m.x - s.player.x), abs(m.y - s.player.y))
                         for s in alive),
                        default=10 ** 9,
                    )
                    urgent_alarm = (
                        m.kind == 'animal'
                        and getattr(m, 'wildlife_profile', None) is not None
                        and getattr(m, 'ai_last_seen_tick', None) == tick
                    )
                    if not should_update_npc(
                        m, tick, nearest_distance, SIGHT, urgent=urgent_alarm,
                    ):
                        step = path_budget.cached_step(
                            m, grid, (m.x, m.y), occupied, walkable,
                        )
                        if step and id(m) not in dialogue_npc_ids:
                            occupied.discard((m.x, m.y))
                            m.x += step[0]
                            m.y += step[1]
                            occupied.add((m.x, m.y))
                        continue

                # Perception is shared with the single-player simulation.
                target, _best = perceive_target(
                    m, alive, grid, SIGHT, has_los, actor=actor,
                )
                visible_player = target.player if target else None
                hostile = m.kind == 'enemy' or (m.kind == 'peaceful' and m.angry)
                profile = WILDLIFE_PROFILES.get(getattr(m, 'wildlife_profile', None))

                if m.kind == 'livestock':
                    step = _livestock_ai_step(
                        m, lvl, occupied, players, tick, path_budget,
                    )
                elif (hostile or profile is not None
                      or (getattr(m, 'skittish', False) and visible_player is not None and _best <= 4)
                      or (m.kind == 'animal' and m.angry and visible_player is not None)):
                    decision = decide_npc_action(
                        m, visible_player, grid, occupied, tick,
                        hostile=hostile, wildlife_profile=profile,
                        forage_tiles=(GRASS,), walkable=walkable,
                        bfs_step=path_budget.for_npc(m, walkable),
                        has_los=has_los, in_reach=in_reach,
                        sight=SIGHT, memory_ticks=5,
                        flee_radius=SIGHT if m.kind == 'animal' and m.angry else 4,
                    )
                    if decision.should_attack:
                        dmg = hit(m, decision.target)
                        target.say(f'{m.name} {m.verb} тебя: -{dmg}')
                        continue
                    step = decision.step
                elif m.kind == 'animal' and getattr(m, 'pen_bounds', None):
                    step = _penned_animal_ai_step(m, lvl, occupied, tick, path_budget)
                else:
                    chance = PATROL_CHANCE if m.kind == 'enemy' else PATROL_CHANCE * 1.4
                    if RNG.random() > chance:
                        continue
                    step = _ambient_step(m, grid, occupied)

                if step and id(m) not in dialogue_npc_ids:
                    occupied.discard((m.x, m.y))
                    m.x += step[0]
                    m.y += step[1]
                    occupied.add((m.x, m.y))

            except Exception:
                log.exception('ошибка обновления NPC %s на уровне %s',
                              getattr(m, 'name', '?'), getattr(lvl, 'name', '?'))

    # ---------- Сеть ----------
    def welcome(self, s):
        tiles = [{'id': t, 'glyph': GLYPH[t], 'walkable': t in WALKABLE,
                  'opaque': t in OPAQUE}
                 for t in sorted(GLYPH)]
        s.send({
            't': 'welcome', 'version': PROTOCOL_VERSION, 'id': s.id,
            'name': s.name, 'tick_seconds': self.tick_seconds,
            'tiles': tiles,
            'tile_encoding': 'visible tile = chr(97+id), remembered = chr(65+id), unknown = space',
            'items': {i: {'name': v['name'], 'kind': v['kind']} for i, v in ITEMS.items()},
            'crops': {c: v['name'] for c, v in CROPS.items()},
            'recipes': {
                r: {
                    'name': v['name'],
                    'category': v.get('category', 'general'),
                    'ingredients': dict(v['ingredients']),
                    'result': v['result'],
                    'amount': v.get('amount', 1),
                    'station': v.get('station'),
                }
                for r, v in RECIPES.items()
            },
            'stations': {station_id: cfg['name']
                         for station_id, cfg in CRAFTING_STATIONS.items()},
            'station_details': {
                station_id: {
                    'name': cfg['name'],
                    'range': cfg.get('range', 1),
                    'glyph': cfg.get('glyph', '?'),
                    'cost': dict(cfg.get('cost') or {}),
                }
                for station_id, cfg in CRAFTING_STATIONS.items()
            },
            'skills': {k: v['name'] for k, v in SKILLS.items()},
        })
        self.flush(s)

    async def client(self, reader, writer):
        peer = writer.get_extra_info('peername')
        session = None
        try:
            line = await asyncio.wait_for(reader.readline(), timeout=15)
            hello = json.loads(line)
            if not isinstance(hello, dict):
                raise ValueError('hello должен быть JSON-объектом')
            if hello.get('t') != 'hello':
                raise ValueError('ожидался hello')
            name = ''.join(ch for ch in str(hello.get('name', '')).strip()
                           if ch.isprintable())[:MAX_NAME]
            if not name:
                raise ValueError('пустое имя')
            if name in self.sessions:
                writer.write((json.dumps({'t': 'error', 'text': 'Это имя уже в игре.'},
                                         ensure_ascii=False) + '\n').encode())
                return
            try:
                half_w = max(5, min(MAX_HALF_W, int(hello.get('half_w', 30))))
                half_h = max(5, min(MAX_HALF_H, int(hello.get('half_h', 12))))
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError('некорректный размер окна') from exc
            session = self.join(name, writer, half_w, half_h)
            log.info('%s подключился (%s)', name, peer)
            self.welcome(session)
            self.broadcast({'t': 'info', 'text': f'{name} вошёл в игру.'})
            while not session.closed:
                # The client sends a lightweight ping every 30 seconds.
                # Drop half-open connections that stop sending keepalives.
                line = await asyncio.wait_for(reader.readline(), timeout=90)
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    session.send({'t': 'error', 'text': 'Некорректный JSON.'})
                    continue
                if isinstance(msg, dict):
                    try:
                        self.handle(session, msg)
                    except Exception:
                        log.exception('ошибка в команде %r от %s', msg.get('t'), name)
                        req_id = msg.get('req_id')
                        session.send({'t': 'error', 'req_id': req_id,
                                      'text': 'Ошибка сервера при выполнении команды.'})
                        if req_id is not None:
                            session.send({'t': 'ack', 'req_id': req_id})
        except (asyncio.TimeoutError, ValueError, TypeError, json.JSONDecodeError,
                ConnectionError, asyncio.LimitOverrunError) as exc:
            log.info('отключение %s: %s', peer, exc)
        finally:
            if session:
                session.closed = True
                self.leave(session)
            writer.close()

    async def ticker(self):
        while True:
            await asyncio.sleep(self.tick_seconds)
            try:
                self.tick()
            except Exception:
                log.exception('ошибка в игровом тике')

    async def run(self, host, port):
        server = await asyncio.start_server(self.client, host, port, limit=MAX_LINE)
        log.info('Сервер слушает %s:%s', host, port)
        async with server:
            await asyncio.gather(server.serve_forever(), self.ticker())


def main():
    ap = argparse.ArgumentParser(description='Сервер сетевой игры')
    ap.add_argument('--host', default='0.0.0.0')
    ap.add_argument('--port', type=int, default=7777)
    ap.add_argument('--seed', default=None, help='seed мира (по умолчанию случайный)')
    ap.add_argument('--tick', type=float, default=0.6, help='длина игрового тика, сек')
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    seed = args.seed if args.seed is not None else random.randint(1, 10 ** 9)
    try:
        seed = int(seed)
    except ValueError:
        pass
    RNG.seed(seed)
    log.info('Seed мира: %s', seed)
    game = GameServer(tick=args.tick)
    try:
        asyncio.run(game.run(args.host, args.port))
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    sys.exit(main())
