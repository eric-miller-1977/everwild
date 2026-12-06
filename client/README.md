# Клиент Everwild

Клиент содержит сетевую оболочку и облегчённый пакет `client_ui/` с исходными модулями интерфейса. Полная папка игровой симуляции `server/game/` клиенту не нужна.

Клиент отвечает за ввод, отрисовку и работу экранов. Игровые действия отправляются серверу; сервер рассчитывает результат и присылает обновлённое состояние.

## Требования

- Python 3.10 или новее.
- На Windows для `curses` может потребоваться `windows-curses`:

~~~bash
python -m pip install windows-curses
~~~

## Запуск

Из каталога `client/`:

~~~bash
python3 client.py 192.168.1.10 7777 --name Player1
~~~

Замени `192.168.1.10` на IP-адрес сервера. Для сервера на том же компьютере используй `127.0.0.1`.

Аргументы подключения:

- `HOST` — адрес сервера; по умолчанию `127.0.0.1`.
- `PORT` — TCP-порт; по умолчанию `7777`.
- `--name NAME` — имя персонажа. Если параметр не задан, клиент запросит имя в терминале.

Пример запуска с UI-пакетом в другом каталоге:

~~~bash
python3 client.py 192.168.1.10 7777 --name Player1 --ui-dir /path/to/client_ui
~~~


Для указания папки интерфейса также доступны алиас `--game-dir` и переменная окружения `CLIENT_UI_DIR`. В указанной папке должны находиться все обязательные модули: `config.py`, `data.py`, `entities.py`, `inventory.py`, `leveling.py`, `logic.py`, `mechanics.py`, `render.py`, `screens.py`, `theme.py`, `ui.py`, `village_sim.py` и `actions.py`. Клиент проверяет полный набор до подключения к серверу.

По умолчанию клиент ищет `client_ui/` рядом с `client.py`.

## Управление

| Клавиша | Действие |
|---|---|
| Стрелки, `WASD`, `HJKL` | Перемещение |
| Shift + направление (`WASD` / `HJKL`) | Атака в направлении |
| `t` | Взаимодействие с ближайшим объектом или NPC |
| `.` | Пропустить ход |
| `p` / `e` | Использовать зелье / мясо |
| `r` | Возрождение |
| `i` | Инвентарь |
| `c` | Готовка |
| `b` | Навыки |
| `m` | Управление домашними животными |
| `f` | Войти в режим прицеливания |
| Стрелки влево/вправо в режиме прицеливания | Изменить угол |
| Enter, пробел или `f` в режиме прицеливания | Выполнить атаку |
| `v` | Включить или выключить отображение радиуса атаки |
| `g` + направление | Применить инструмент |
| `z` + направление | Посадить или собрать урожай |
| `n` + направление | Удобрить грядку |
| Enter | Открыть чат |
| `q` | Выйти из клиента |

## Состав пакета

- `client.py` — соединение с сервером, ввод и главный цикл интерфейса.
- `network_render.py`, `network_screens.py` — адаптеры, преобразующие сетевое состояние в формат, который ожидают оригинальные UI-модули.
- `client_ui/render.py`, `theme.py`, `ui.py`, `screens.py` — оригинальная отрисовка и экраны.
- Остальные файлы `client_ui/` — справочники и облегчённые вспомогательные модели, нужные интерфейсу.

`client_ui/logic.py` используется для локального визуального preview прицеливания. Попадания, изменения мира, AI и игровая симуляция остаются на сервере.

Если терминал отображает эмодзи существ с неверной шириной и из-за этого смещает карту, можно отключить их, установив `EMOJI_ENTITIES = False` в `client_ui/render.py`.

При добавлении предметов, культур, рецептов или навыков в серверную игру проверь, нужно ли синхронизировать соответствующие справочники в `client/client_ui/data.py`: оригинальные экраны используют их для названий и описаний.

Описание сетевого обмена находится в [PROTOCOL.md](PROTOCOL.md).

## Experimental graphical client (Pygame)

The original curses client remains unchanged. To try the optional pixel-art
prototype, install its separate dependency set and start the same game server:

```bash
python3 -m pip install -r requirements-graphics.txt
python3 pixel_client.py 127.0.0.1 7777 --name PixelPlayer
```

The prototype uses the existing v3 network protocol and server-authoritative
movement/world state. It currently provides a camera-following tile map,
original placeholder pixel sprites, basic character/NPC/station rendering,
a compact status HUD, and keyboard movement/actions. It is intentionally
separate from the curses client while the graphical UI is developed.
