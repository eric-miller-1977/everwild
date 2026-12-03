# Everwild bot

Standalone autonomous player and black-box game-testing tool. It communicates
with the game server only through the public TCP JSON-lines protocol and never
imports server gameplay code. By default it runs headless; optional `--watch`
reuses the game's network renderer for a live spectator screen.

## Run

From the repository root:

```bash
python bot.py
python bot.py --host 127.0.0.1 --port 7777 --name Bot01
python bot.py --watch --brain ~/.local/state/everwild/experiment.json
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
- `--brain PATH`: persistent neural model (default:
  `~/.local/state/everwild/bot-brain.json`). The model is loaded at startup
  and saved as it learns; use a different path to start an independent brain.
- `--max-actions N`: stop after N actions; zero means unlimited.
- `--report-interval SEC`: status report interval (default 30).
- `--action-delay SEC`: delay between actions (default 0.5).
- `--debug CATEGORIES`: comma-separated diagnostic categories or `all`.
- `--events PATH`: append telemetry to a JSONL file.
- `--watch`: display the live game view instead of periodic console reports.
- `--ui-dir PATH`: alternate `client_ui` directory for watch mode.

## Architecture

- `agent.py`: public-state features, feasible action candidates, reward
  calculation, behavior state, and action journal.
- `brain.py`: small pure-Python neural network, epsilon-greedy intent selection,
  online Q-learning, replay samples, and atomic model persistence.
- `navigation.py`: accumulated world maps, known-map pathfinding, a bounded
  LRU cache of independent goal routes, route validation, and house exits.
- `connection.py`: TCP JSON-lines transport.
- `telemetry.py`: compact JSONL event recorder.
- `cli.py`: command-line interface.
- `view.py`: optional curses spectator view using `client/network_render.py`
  and the self-contained `client/client_ui/` renderer package.

The agent consumes the same `welcome`, `state`, and event packets as a normal
client, and sends ordinary player commands. Watch mode is a passive display
layer over those same state packets; it does not control the bot or inspect the
server directly. Navigation plans only through known
walkable cells, keeps independent routes for competing goals, and revalidates
the remaining path against current goals, map passability, and occupancy before
reuse. Rejected movement invalidates only affected routes. Navigation avoids
diagonal corner cutting and has a dedicated `escape_interior` behavior state
for leaving generated houses. Status reports and JSONL run summaries include
navigation cache, invalidation, and replan counters.
## Learning model

The bot has no profession or fixed activity profile. Every character uses the
same normal server starter inventory. At each decision the network ranks the
intentions that are currently possible: escape, survive, combat, gather, hunt,
explore, prepare, and wait. Deterministic helpers still validate actions and
plan routes; the network chooses between those available intentions.

The model is a small 16-16-8 multilayer perceptron written with the Python
standard library. It is updated online with Q-learning and a short replay
buffer. Feedback is based on observed outcomes such as newly mapped cells,
first-time movement into a cell, health changes, acquired items, failed moves,
and deaths. Exploration is controlled by an epsilon value that gradually
decreases but never reaches zero.

Weights and the exploration rate are persisted to the brain file. Training is
therefore incremental across runs, but it is not instant: early behavior can
be inconsistent, and the reward design and learning rate will need tuning
from real gameplay telemetry. At this stage the network chooses high-level
intentions; route planning and the concrete action for a chosen intention are
still handled by the existing deterministic code.

The bot no longer sends a profession in its initial `hello` message. Older
server-side role support is left in place for compatibility with existing
saved characters and older clients.
