#!/usr/bin/env python3
"""Сетевой клиент игры (curses) с оригинальной отрисовкой игры.

Запуск: python3 client.py [host] [port] [--name Имя] [--game-dir ПАПКА]
Карта, HUD, меню и диалоги используют оригинальные render.py, theme.py, ui.py и screens.py.
"""
import argparse
import curses
import json
import os
import importlib
from pathlib import Path
import queue
import socket
import sys
import threading
import time

os.environ.setdefault('ESCDELAY', '25')

MIN_H, MIN_W = 18, 60
LOG_KEEP = 80
PROTOCOL_VERSION = 1

MOVES = {
    curses.KEY_UP: (0, -1), ord('w'): (0, -1), ord('k'): (0, -1),
    curses.KEY_DOWN: (0, 1), ord('s'): (0, 1), ord('j'): (0, 1),
    curses.KEY_LEFT: (-1, 0), ord('a'): (-1, 0), ord('h'): (-1, 0),
    curses.KEY_RIGHT: (1, 0), ord('d'): (1, 0), ord('l'): (1, 0),
}
ATTACKS = {
    ord('W'): (0, -1), ord('K'): (0, -1), ord('S'): (0, 1), ord('J'): (0, 1),
    ord('A'): (-1, 0), ord('H'): (-1, 0), ord('D'): (1, 0), ord('L'): (1, 0),
}
KEYS_OK = (10, 13, curses.KEY_ENTER, ord(' '))

HELP = ('Стрелки/wasd ход · Shift+направление атака · t взаимодействие · '
        'f прицел · i рюкзак · b навыки · m ферма · c готовка · Enter чат · q выход')

def load_visual_runtime(ui_dir_arg=None):
    """Loads the self-contained client UI package (not the full game source)."""
    candidates = []
    if ui_dir_arg:
        candidates.append(Path(ui_dir_arg).expanduser())
    if os.environ.get('CLIENT_UI_DIR'):
        candidates.append(Path(os.environ['CLIENT_UI_DIR']).expanduser())
    here = Path(__file__).resolve().parent
    candidates.extend((here / 'client_ui', here / 'game', Path.cwd()))
    ui_dir = next((p.resolve() for p in candidates
                   if (p / 'config.py').is_file()
                   and (p / 'render.py').is_file()
                   and (p / 'theme.py').is_file()
                   and (p / 'ui.py').is_file()
                   and (p / 'screens.py').is_file()
                   and (p / 'entities.py').is_file()
                   and (p / 'data.py').is_file()
                   and (p / 'logic.py').is_file()), None)
    if ui_dir is None:
        raise FileNotFoundError(
            'Не найден пакет client_ui с модулями интерфейса. '
            'Распакуй его рядом с client.py или укажи --ui-dir.')
    ui_dir_text = str(ui_dir)
    if ui_dir_text in sys.path:
        sys.path.remove(ui_dir_text)
    sys.path.insert(0, ui_dir_text)
    importlib.invalidate_caches()
    config = importlib.import_module('config')
    config.setup_locale()
    return importlib.import_module('network_render')



class Net:
    """Сокет + поток чтения; сообщения сервера попадают в очередь."""

    def __init__(self, host, port):
        self.sock = socket.create_connection((host, port), timeout=10)
        self.sock.settimeout(None)
        self.inbox = queue.Queue()
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for line in self.sock.makefile('r', encoding='utf-8'):
                try:
                    self.inbox.put(json.loads(line))
                except json.JSONDecodeError:
                    pass
        except OSError:
            pass
        self.inbox.put({'t': '_closed'})

    def send(self, **msg):
        data = (json.dumps(msg, ensure_ascii=False) + '\n').encode()
        try:
            with self.lock:
                self.sock.sendall(data)
        except OSError:
            self.inbox.put({'t': '_closed'})


class Client:
    def __init__(self, net, name, visual):
        self.net, self.name = net, name
        self.visual = visual
        self.palette = None
        self.welcome = None
        self.protocol_error = None
        self.state = None
        self.render_state = None
        self.log = ['Добро пожаловать!']
        self.pending = None      # 'tool' | 'farm' | 'fertilize' — ждём направление
        self.aim_angle = None
        self.last_angle = 0
        self.show_range = True
        self.chat = None         # строка ввода чата или None
        self.farm = None
        self.village_data = None
        self.closed = False
        self.colors = {}
        self._request_seq = 0
        self._acked_requests = set()
        self._action_events = None
        from network_screens import NetworkScreens
        self.screen_ui = NetworkScreens(self)

    # ---------- Сообщения сервера ----------
    def add_log(self, line):
        self.log.append(line)
        del self.log[:-LOG_KEEP]
        if self.render_state is not None:
            self.render_state['log'] = self.log[-LOG_KEEP:]

    def get_render_state(self):
        if self.render_state is None and self.state is not None:
            self.render_state = self.visual.build_render_state(self.state, self.log)
        elif self.render_state is not None:
            self.render_state['log'] = self.log[-LOG_KEEP:]
        return self.render_state

    def on_message(self, m):
        t = m.get('t')
        if t == 'welcome':
            version = m.get('version')
            if version != PROTOCOL_VERSION:
                self.protocol_error = (
                    f'Несовместимая версия протокола: сервер v{version}, '
                    f'клиент поддерживает v{PROTOCOL_VERSION}.'
                )
                self.add_log('! ' + self.protocol_error)
                self.closed = True
                return
            self.welcome = m
        elif t == 'state':
            self.state = m
            self.render_state = None
            if m.get('ack') is not None:
                self._acked_requests.add(m['ack'])
            if self.screen_ui is not None:
                self.screen_ui.refresh()
        elif t == 'ack':
            if m.get('req_id') is not None:
                self._acked_requests.add(m['req_id'])
        elif t == 'log':
            for line in m['lines']:
                self.add_log(line)
        elif t == 'chat':
            self.add_log(f'<{m["from"]}> {m["text"]}')
        elif t == 'info':
            self.add_log(m['text'])
        elif t == 'error':
            self.add_log('! ' + m['text'])
            if self._action_events is not None and m.get('req_id') is not None:
                self._action_events.append(m)
        elif t == 'entity':
            if self._action_events is not None:
                self._action_events.append(m)
            bits = [m['name'], f'HP {m["hp"]}/{m["maxhp"]}']
            if m.get('job'):
                bits.append(m['job'])
            if m.get('task'):
                bits.append(m['task'])
            if m.get('cargo'):
                bits.append('груз: ' + ', '.join(f'{self.item_name(k)} x{v}'
                                                 for k, v in m['cargo'].items()))
            self.add_log(' · '.join(bits))
        elif t == 'shop':
            if self._action_events is not None:
                self._action_events.append(m)
        elif t == 'livestock':
            self.farm = m
            if self.screen_ui is not None:
                self.screen_ui.refresh()
            if self._action_events is not None:
                self._action_events.append(m)
        elif t == 'village':
            self.village_data = m
            if self.screen_ui is not None:
                self.screen_ui.refresh()
            if self._action_events is not None:
                self._action_events.append(m)
        elif t == 'dialog':
            if self._action_events is not None:
                self._action_events.append(m)
            if m.get('text'):
                self.add_log(f'{m.get("name", "Житель")}: «{m["text"]}»')
        elif t == 'dialog_end':
            if self._action_events is not None:
                self._action_events.append(m)
        elif t == '_closed':
            self.closed = True

    def pump_messages(self):
        """Consume all currently queued server messages on the UI thread."""
        while True:
            try:
                message = self.net.inbox.get_nowait()
            except queue.Empty:
                break
            self.on_message(message)

    def perform_action(self, kind, **payload):
        """Send one modal-screen action and wait for its matching server ack."""
        self._request_seq += 1
        req_id = f'{self.name}:{self._request_seq}'
        self._acked_requests.discard(req_id)
        self._action_events = []
        self.net.send(t=kind, req_id=req_id, **payload)
        deadline = time.monotonic() + 2.5
        while req_id not in self._acked_requests and not self.closed:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.add_log('! Сервер не подтвердил действие. Проверь соединение.')
                break
            try:
                message = self.net.inbox.get(timeout=min(0.10, remaining))
            except queue.Empty:
                continue
            self.on_message(message)
        self._acked_requests.discard(req_id)
        events = self._action_events or []
        self._action_events = None
        if self.screen_ui is not None:
            self.screen_ui.refresh()
        return events

    def item_name(self, item_id):
        return self.welcome['items'].get(item_id, {}).get('name', item_id)

    # ---------- Ввод ----------
    def key(self, key, scr=None):
        send = self.net.send
        if self.chat is not None:
            if key in (10, 13, curses.KEY_ENTER, '\n', '\r'):
                if self.chat.strip():
                    send(t='chat', text=self.chat)
                self.chat = None
            elif key in (27, '\x1b'):
                self.chat = None
            elif key in (curses.KEY_BACKSPACE, 127, 8, '\b', '\x7f'):
                self.chat = self.chat[:-1]
            elif isinstance(key, str) and len(key) == 1 and key.isprintable() and len(self.chat) < 150:
                self.chat += key
            elif isinstance(key, int) and 32 <= key < 0x110000 and len(self.chat) < 150:
                try:
                    self.chat += chr(key)
                except ValueError:
                    pass
            return
        if isinstance(key, str):
            if len(key) != 1:
                return
            key = ord(key)
        if self.aim_angle is not None:
            state = self.get_render_state()
            step = 15 if self.visual.is_ranged(state['player']) else 45
            if key in (27, ord('q'), ord('x')):
                self.aim_angle = None
            elif key in (curses.KEY_LEFT, ord('a'), ord('h')):
                self.aim_angle = (self.aim_angle - step) % 360
            elif key in (curses.KEY_RIGHT, ord('d'), ord('l')):
                self.aim_angle = (self.aim_angle + step) % 360
            elif key in (*KEYS_OK, ord('f')):
                self.last_angle = self.aim_angle
                send(t='attack', angle=self.aim_angle)
                self.aim_angle = None
            return
        if self.pending:
            action, self.pending = self.pending, None
            if key in MOVES:
                send(t=action, dx=MOVES[key][0], dy=MOVES[key][1])
            return
        if key in MOVES:
            send(t='move', dx=MOVES[key][0], dy=MOVES[key][1])
        elif key in ATTACKS:
            send(t='attack', dx=ATTACKS[key][0], dy=ATTACKS[key][1])
        elif key == ord('t') and scr is not None:
            self.screen_ui.run(scr, 'interact')
        elif key == ord('.'):
            send(t='wait')
        elif key == ord('p'):
            send(t='use', item='potion')
        elif key == ord('e'):
            send(t='use', item='meat')
        elif key == ord('r'):
            send(t='respawn')
        elif key == ord('i') and scr is not None:
            self.screen_ui.run(scr, 'inventory')
        elif key == ord('c') and scr is not None:
            self.screen_ui.run(scr, 'cooking')
        elif key == ord('b') and scr is not None:
            self.screen_ui.run(scr, 'skills')
        elif key == ord('m') and scr is not None:
            self.screen_ui.run(scr, 'livestock')
        elif key == ord('f'):
            state = self.get_render_state()
            angle = self.visual.auto_aim_angle(state, self.last_angle)
            if not self.visual.is_ranged(state['player']):
                angle = (round(angle / 45) * 45) % 360
            self.aim_angle = angle
        elif key == ord('v'):
            self.show_range = not self.show_range
            self.add_log('Радиус атаки: ' + ('вкл.' if self.show_range else 'выкл.'))
        elif key == ord('g'):
            self.pending = 'tool'
        elif key == ord('z'):
            self.pending = 'farm'
        elif key == ord('n'):
            self.pending = 'fertilize'
        elif key == ord(' '):
            self.add_log('В сетевой игре паузу может устанавливать только сервер.')
        elif key in (10, 13, curses.KEY_ENTER):
            self.chat = ''

    # ---------- Отрисовка ----------
    def put(self, scr, y, x, text, attr=0):
        h, w = scr.getmaxyx()
        if 0 <= y < h and 0 <= x < w - 1:
            try:
                scr.addstr(y, x, text[:w - x - 1], attr)
            except curses.error:
                pass

    def draw(self, scr):
        scr.erase()
        h, w = scr.getmaxyx()
        if h < MIN_H or w < MIN_W:
            self.put(scr, 0, 0, f'Увеличь окно терминала (минимум {MIN_W}x{MIN_H}).')
            scr.refresh()
            return
        if not self.state or not self.welcome:
            self.put(scr, 0, 0, 'Подключение к игровому серверу...')
            for i, line in enumerate(self.log[-4:], 2):
                self.put(scr, i, 0, line)
            scr.refresh()
            return

        state = self.get_render_state()
        overlay = self.visual.make_overlay(
            state, aim_angle=self.aim_angle, show_range=self.show_range,
            tool_mode=self.pending == 'tool',
            farm_mode=self.pending == 'farm',
            fertilize_mode=self.pending == 'fertilize',
        )
        self.visual.draw_network_frame(scr, state, self.palette, overlay)

        # Чат и сетевые меню остаются поверх оригинального игрового экрана.
        if self.chat is not None:
            self.put(scr, h - 1, 0, '> ' + self.chat + '_', curses.A_BOLD)
        scr.refresh()

    # ---------- Главный цикл ----------
    def run(self, scr):
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        scr.timeout(50)
        scr.keypad(True)
        self.palette = self.visual.Palette()
        while not self.closed:
            self.pump_messages()
            self.draw(scr)
            try:
                key = scr.get_wch()
            except curses.error:
                key = -1
            if key == curses.KEY_RESIZE:
                continue
            if (key in (ord('q'), 'q') and self.chat is None
                    and not self.pending and self.aim_angle is None):
                break
            if key in (27, '\x1b') and self.pending:
                self.pending = None
            elif key != -1 and self.state:
                self.key(key, scr)
        return self.closed


def main():
    ap = argparse.ArgumentParser(description='Сетевой клиент игры')
    ap.add_argument('host', nargs='?', default='127.0.0.1')
    ap.add_argument('port', nargs='?', type=int, default=7777)
    ap.add_argument('--name', default=None)
    ap.add_argument('--ui-dir', '--game-dir', dest='ui_dir', default=None,
                    help='папка client_ui с оригинальными UI-модулями (по умолчанию рядом с client.py)')
    ap.add_argument('--autoplay', action='store_true',
                    help='запустить автономного тестового игрока без curses-интерфейса')
    ap.add_argument('--autoplay-max-actions', type=int, default=0,
                    help='остановиться после N действий (0 = без ограничения)')
    ap.add_argument('--autoplay-report-interval', type=float, default=30.0,
                    help='интервал локального отчёта autoplay в секундах')
    ap.add_argument('--autoplay-logs', default='combat,network,stats',
                    help='категории логов autoplay через запятую: '
                         'combat,goals,movement,network,stats; all или none')
    ap.add_argument('--combat-debug', action='store_true',
                    help='подробная трассировка атак (совместимый флаг)')
    args = ap.parse_args()
    log_names = {'combat', 'goals', 'movement', 'network', 'stats'}
    if args.autoplay_logs.strip().lower() == 'all':
        log_categories = set(log_names)
    elif args.autoplay_logs.strip().lower() == 'none':
        log_categories = set()
    else:
        log_categories = {
            part.strip().lower() for part in args.autoplay_logs.split(',')
            if part.strip()
        }
        unknown = log_categories - log_names
        if unknown:
            ap.error('неизвестные категории --autoplay-logs: '
                     + ', '.join(sorted(unknown)))

    name = args.name or input('Имя персонажа: ').strip()
    if not name:
        sys.exit('Имя не может быть пустым.')
    try:
        net = Net(args.host, args.port)
    except OSError as exc:
        sys.exit(f'Не удалось подключиться к {args.host}:{args.port}: {exc}')

    rows, cols = 40, 120
    try:
        size = os.get_terminal_size()
        rows, cols = size.lines, size.columns
    except OSError:
        pass
    # Оригинальная карта: две колонки на клетку и без правой боковой панели.
    view_w = max(1, (cols - 1) // 2)
    view_h = max(1, rows - 3)
    half_w = max(5, min(40, (view_w + 1) // 2))
    half_h = max(5, min(40, (view_h + 1) // 2))
    net.send(t='hello', name=name, half_w=half_w, half_h=half_h)

    if args.autoplay:
        from autoplay import AutoPlayer
        return AutoPlayer(
            net, name,
            max_actions=args.autoplay_max_actions,
            report_interval=args.autoplay_report_interval,
            combat_debug=args.combat_debug,
            log_categories=log_categories,
        ).run()

    try:
        visual = load_visual_runtime(args.ui_dir)
    except (FileNotFoundError, ImportError) as exc:
        net.sock.close()
        sys.exit(f'Не удалось загрузить клиентский UI-пакет: {exc}')

    client = Client(net, name, visual)
    lost = curses.wrapper(client.run)
    if lost:
        print(client.protocol_error or 'Соединение с сервером потеряно.')


if __name__ == '__main__':
    main()
