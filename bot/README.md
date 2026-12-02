# Everwild bot

Standalone autonomous player and black-box game-testing tool. It communicates
with the game server only through the public TCP JSON-lines protocol; it does
not import server code or depend on the curses client.

## Run

From the repository root:

```bash
python bot.py
python bot.py --host 127.0.0.1 --port 7777 --name Bot01
python bot.py --max-actions 500 --report-interval 15
python bot.py --debug combat,movement,goal
```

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
- `--max-actions N`: stop after N actions; zero means unlimited.
- `--report-interval SEC`: status report interval (default 30).
- `--action-delay SEC`: delay between actions (default 0.5).
- `--debug CATEGORIES`: comma-separated diagnostic categories or `all`.
- `--events PATH`: append telemetry to a JSONL file.

## Architecture

- `agent.py`: utility-based goal selection and action journal.
- `navigation.py`: cached grid routes, corner-safe movement, and house-exit behavior.
- `connection.py`: TCP JSON-lines transport.
- `telemetry.py`: compact JSONL event recorder.
- `cli.py`: command-line interface.

The agent consumes the same `welcome`, `state`, and event packets as a normal
client, and sends ordinary player commands. It is intentionally a black-box
test participant, not a privileged server-side test harness.
