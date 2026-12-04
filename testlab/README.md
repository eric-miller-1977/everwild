# Everwild Test Lab

Test Lab is a separate black-box test client. It connects through the same TCP/JSONL
protocol as a normal player; it is not an NPC and does not modify the game server.

## Quick start

Start a local server in one terminal from the repository root:

~~~sh
cd server
./server.py --host 127.0.0.1 --port 7777 --seed 12345
~~~

Run one virtual player from the repository root in another terminal:

~~~sh
./testlab.py --agents 1 --duration 120 --seed 67890 --world-seed 12345
~~~

Each run prints a human-readable report and automatically writes a detailed JSONL event
log into `testlab-results/`. Every run gets a unique timestamped filename, so existing
logs are never overwritten. The directory is created automatically when needed. The
world seed is configured when starting the server; `--world-seed` is recorded as run
metadata only. The `--seed` option controls the test agents' deterministic random choices.

After a run, the terminal prints the exact log path. You can inspect it locally or commit
selected logs to the repository when you want to share a diagnostic run.

Once a single-agent run is clean, increase concurrency:

~~~sh
./testlab.py --agents 10 --duration 300 --seed 67890 --world-seed 12345
~~~

Run the target-driven combat workload separately:

~~~sh
./testlab.py --scenario combat --agents 5 --duration 300 --seed 67890 --world-seed 12345
~~~

The default `random` scenario remains unchanged. The `combat` scenario uses the normal
new-player loadout, pursues the nearest visible hostile with pathfinding over known terrain,
attacks when in weapon range, heals with the starting potion, and respawns after death.
Combat hit/miss and damage metrics are inferred from successive visible entity HP snapshots;
the player's kill counter is used to account for defeated entities that disappear from view.

The first version allows 1–100 simultaneous virtual players. Start small: a large
agent count is a load test and can materially affect a development server.

## What it does

- Performs the normal hello handshake and checks the protocol version.
- Chooses constrained, seeded actions: movement into currently visible walkable
  cells, attacks against nearby hostile entities, nearby interactions, healing
  with an available potion, dialogue choices, waiting, and respawning.
- Waits for each matching request acknowledgement before sending the next action.
- Checks every received state snapshot for basic invariants: player HP bounds,
  map coordinates, non-negative gold, inventory entry shape/counts, and visible
  entity/player coordinates and HP.
- Prints attempted action counts separately from observed outcomes. Movement progress,
  unique visible hostile/NPC sightings, NPC dialogue packets, kill-counter changes,
  minimum HP, and action acknowledgement round-trip latency are summarized per agent.
- Records run metadata, agent actions, compact state snapshots, server/protocol errors,
  invariant violations, and per-agent/run summaries as JSON Lines.
- In the combat scenario, reports attacks with observed HP loss, attacks with no observed
  HP loss, rejected attack commands, visible damage, and time to first hostile contact.

## Current limits

This is intentionally a first-stage black-box harness. It can only verify data
visible in a normal player's state packets. It cannot prove that hidden server
state is correct, that an item was not created from nowhere, or that an unseen
entity is not stuck. It does not yet include an authoritative server-side oracle,
authoritative server performance metrics, automated replay, or specialized farming/economy
scenarios. The latency numbers are client-observed acknowledgement round trips, not isolated
server processing time. Movement-stalled is a deliberately conservative heuristic, not a
pathfinding diagnosis. Those can be added after the first real runs show which checks and
workloads are most useful.

To reproduce a run as closely as possible, start the server with the same world seed
and rerun Test Lab with the same agent seed, agent count, duration, and interval.
Game tick timing and other players can still make a run diverge.
