# Everwild bot

Standalone autonomous player and black-box game-testing tool. It communicates
with the game server only through the public TCP JSON-lines protocol and never
imports server gameplay code. By default it runs headless; optional `--watch`
reuses the game's network renderer for a live spectator screen.

## Run

From the repository root:

```bash
python bot.py
python bot.py --host 127.0.0.1 --port 7777 --name Bot01 --role explorer
python bot.py --role miner --watch
python bot.py --max-actions 500 --report-interval 15
python bot.py --debug combat,movement,goal
python bot.py --watch
python bot.py --watch --name Observer01 --events logs/observed-run.jsonl
```

Watch mode opens the same map, entity graphics, world clock, and HP/XP HUD as
the interactive client. The bot still makes every decision and sends every
action autonomously. Press `q` to stop the bot or `l` to toggle recent server
messages over the map. The normal headless mode does not load curses or the
client UI package. When deploying the bot separately, include
`client/network_render.py` and the `client/client_ui/` files as well;
`--ui-dir` changes the location of the UI package but not the network adapter.

Without `--name`, a random one-word bot name is generated. Use Ctrl+C to stop
an unlimited run.

## Telemetry

Record a compact event stream in JSON Lines format:

```bash
python bot.py --events logs/run-01.jsonl --max-actions 1000
```

The file records outgoing commands, incoming protocol events, compact state
summaries, and the agent's decisions. Full map snapshots are intentionally not
duplicated into the event log, keeping long runs manageable.

## Options

- `--host HOST`, `--port PORT`: server endpoint.
- `--name NAME`: character name; random by default.
- `--role ROLE`: profession; one of `explorer`, `hunter`,
  `lumberjack`, or `miner`. Randomly selected when omitted. The server
  stores the profession with the character, so reconnecting by the same name
  restores the original role and inventory.
- `--max-actions N`: stop after N actions; zero means unlimited.
- `--report-interval SEC`: status report interval (default 30).
- `--action-delay SEC`: minimum pause between actions outside combat (default 0.5). While a hostile is visible, the bot uses the server's action cooldowns instead: 0.12 s for movement and 0.45 s for attacks.
- `--debug CATEGORIES`: comma-separated diagnostic categories or `all`.
- `--events PATH`: append telemetry to a JSONL file.
- `--watch`: display the live game view instead of periodic console reports.
- `--ui-dir PATH`: alternate `client_ui` directory for watch mode.

## Architecture

- `agent.py`: utility-based decisions, behavior state, and action journal.
- `navigation.py`: known-map pathfinding, a bounded LRU cache of independent
  goal routes, route validation, and house exits.
- `connection.py`: TCP JSON-lines transport.
- `telemetry.py`: compact JSONL event recorder.
- `cli.py`: command-line interface.
- `view.py`: optional curses spectator view using `client/network_render.py`
  and the self-contained `client/client_ui/` renderer package.

The agent consumes the same `welcome`, `state`, and event packets as a normal
client, and sends ordinary player commands. Watch mode is a passive display
layer over those same state packets; it does not control the bot or inspect the
server directly. Bot sessions request the complete static terrain map once per level, then
choose distant reachable destinations. Ordinary game clients keep viewport-based
exploration and do not receive the full map. Navigation keeps independent routes
for competing goals and revalidates
the remaining path against current goals, map passability, and occupancy before
reuse. Rejected movement invalidates only affected routes. Diagonal movement
follows the server rule: the destination must be open; corner cells do not block
a move. A dedicated `escape_interior` behavior state handles generated houses. Status reports and JSONL run summaries include
navigation cache, invalidation, and replan counters.
## Professions

New bot characters receive profession-specific starter kits:
- Explorer: sword, bow, arrows, and healing potions; prioritizes map frontiers.
- Hunter: bow, a larger arrow supply, and healing potions; pursues wild
  rabbits, deer, and foxes. Hostile combat is shared with every profession.
- Lumberjack: hatchet, sword, and healing potions; seeks visible trees and
  chops them, exploring when no known tree is available.
- Miner: pickaxe, sword, and healing potions; seeks visible rocks and mines
  them, exploring when no known rock is available.

Ordinary game clients that do not send a `role` in their initial `hello`
message keep the normal starter kit.

The bot is intentionally a black-box test participant, not a privileged
server-side test harness.
