# NPC TestLab

`tools/npc_testlab.py` is a standalone headless TCP client for repeatable NPC
observation and basic agent-driven scenarios. It uses the normal Everwild
JSON Lines protocol and does not import server code or install a test loop in
the server process.

## Start an isolated test server

From the repository root:

```bash
python3 server/server.py --host 127.0.0.1 --port 7777 --seed 12345 --tick 0.6 --profile
```

Use a dedicated test instance rather than a public or shared game server. A
connected client participates in the normal world simulation, just like a
human player; TestLab adds no server-side workers or AI instrumentation, but
the ordinary server tick still runs while a player session is connected.

## Run the client

From the repository root:

```bash
python3 tools/npc_testlab.py --host 127.0.0.1 --port 7777 \
  --name NPC-TestLab --duration 180 --policy observe \
  --seed 12345 --output artifacts/npc-observe.jsonl
```

Policies:

- `observe` connects without issuing gameplay actions.
- `wander` explores using a seeded deterministic choice among known walkable
  neighboring cells.
- `engage` approaches the nearest visible hostile and attacks when adjacent.
- `survive` uses the same approach policy, but retreats when health is at or
  below `--retreat-threshold` (default `0.35`).

The server seed controls world generation. The TestLab seed controls the
`wander` policy; `engage` and `survive` are deterministic from each observed
state. Keep the server seed, tick interval, policy, and (for `wander`) agent
seed fixed when comparing runs.

## Output and current measurement boundary

The JSONL file records each inbound server message and outbound client command,
followed by a summary. The summary includes snapshot cadence, player HP,
visible entity observations, observed entity movement, and visible HP loss.

These are **observable outcomes**, not hidden AI diagnostics. The current
network protocol does not expose an NPC's internal FSM state, transition reason,
memory confidence, or decision duration, so TestLab deliberately does not
invent those metrics. A later diagnostics design can add opt-in, access-controlled
telemetry without putting the test agent inside the simulation loop.

The first version does not render a heatmap or claim exact FSM transition counts.
It provides the deterministic connection, observation log, basic policies, and
metrics foundation for those next iterations.
