# NPC AI performance

The shared AI controller is intentionally kept independent of single-player and
multiplayer execution. Performance policy lives in `ai.performance` and is
created once per level update.

## Decision scheduling

- NPCs within `SIGHT` of a player are evaluated every simulation tick.
- NPCs in `CHASE`, `INVESTIGATE`, or `RETURN` outside that radius are evaluated
  every second tick.
- Medium-distance routine NPCs are evaluated every second tick; low-urgency distant NPCs every fourth tick.
- `ATTACK` and `FLEE` remain every-tick states.
- Each entity receives a deterministic scheduling seed at spawn. This spreads
  work across ticks without random-number coupling or mode-specific behavior.
- Entity processing order rotates deterministically each tick so a path budget
  cannot permanently favor the same actors.

## Pathfinding budget and route reuse

Each level update has a bounded number of fresh BFS searches:

- Single-player: `clamp(8 + population // 8, 16, 64)`.
- Multiplayer: `clamp(8 + population // 8 + 4 * alive_players, 16, 64)`.

A cached route tail is reused for an NPC while its goal, expected position,
map identity, and path length limit still match. The next cell is checked
against current occupancy and terrain before reuse. If the target moves, the
NPC is displaced, the next cell becomes blocked, or the level changes, the
route is discarded and recalculated.

Failed paths are not cached between ticks because occupancy and terrain may
change. Identical path queries within one tick are deduplicated using a key
that includes the full dynamic obstacle set.

When the budget is exhausted, non-urgent NPCs wait for a later decision tick
rather than starting another expensive search. Between decision ticks, they may
continue along an already selected route after validating the next cell. Nearby
threats are still perceived and handled every tick.

