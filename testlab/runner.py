"""CLI runner for seeded black-box Everwild test sessions."""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .agent import CombatAgent, RandomAgent
from .checks import check_state
from .protocol import GameConnection
from .report import AgentMetrics, format_report


class JsonlRecorder:
    """Append structured run events to one JSONL file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("w", encoding="utf-8")
        self._lock = asyncio.Lock()

    async def write(self, event: str, **payload: Any) -> None:
        record = {
            "time": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **payload,
        }
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"), default=str)
        async with self._lock:
            self._file.write(line + "\n")
            self._file.flush()

    def close(self) -> None:
        self._file.close()


def _new_log_path() -> Path:
    timestamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    return Path("testlab-results") / f"run-{timestamp}.jsonl"


def _state_summary(state: dict[str, Any]) -> dict[str, Any]:
    me = state.get("me") or {}
    level = state.get("level") or {}
    entities = state.get("entities") or []
    visible_entities = [
        {
            "name": entity.get("name"),
            "kind": entity.get("kind"),
            "x": entity.get("x"),
            "y": entity.get("y"),
            "hp": entity.get("hp"),
            "maxhp": entity.get("maxhp"),
            "attitude": entity.get("att"),
            "angry": entity.get("angry"),
        }
        for entity in entities
        if isinstance(entity, dict)
    ]
    return {
        "tick": state.get("tick"),
        "level": level.get("name"),
        "depth": level.get("depth"),
        "x": me.get("x"),
        "y": me.get("y"),
        "hp": me.get("hp"),
        "maxhp": me.get("maxhp"),
        "gold": me.get("gold"),
        "kills": me.get("kills"),
        "entities": len(entities),
        "visible_entities": visible_entities[:100],
        "visible_entities_truncated": max(0, len(visible_entities) - 100),
    }


async def run_agent(
    index: int,
    args: argparse.Namespace,
    recorder: JsonlRecorder,
) -> dict[str, Any]:
    name = f"{args.name_prefix}{index:03d}"
    agent_seed = args.seed + index
    agent_class = CombatAgent if args.scenario == "combat" else RandomAgent
    agent = agent_class(agent_seed)
    agent_started_at = time.monotonic()
    connection = GameConnection(args.host, args.port, name)
    metrics = AgentMetrics()
    result: dict[str, Any] = {
        "name": name,
        "actions": 0,
        "states": 0,
        "errors": 0,
        "violations": 0,
        "connected": False,
    }

    try:
        await connection.connect()
        result["connected"] = True
        initial_state = connection.state or {}
        metrics.observe_state(
            initial_state,
            elapsed_seconds=time.monotonic() - agent_started_at,
        )
        await recorder.write(
            "agent_connected",
            agent=name,
            protocol=connection.welcome.get("version") if connection.welcome else None,
            agent_seed=agent_seed,
            initial_state=_state_summary(initial_state),
        )
        for violation in check_state(initial_state):
            result["violations"] += 1
            await recorder.write("violation", agent=name, action=0, message=violation)

        deadline = time.monotonic() + args.duration
        while time.monotonic() < deadline:
            if connection.state is None or connection.welcome is None:
                raise RuntimeError("connection has no initial state")
            action = agent.choose_action(connection.state, connection.welcome)
            metrics.observe_action(action, connection.state)
            req_id = connection.next_request_id()
            await recorder.write(
                "action",
                agent=name,
                req_id=req_id,
                payload=action,
            )

            try:
                started = time.perf_counter()
                messages = await connection.perform(action, req_id)
                metrics.observe_response((time.perf_counter() - started) * 1000)
            except (OSError, ConnectionError, TimeoutError, RuntimeError) as exc:
                result["errors"] += 1
                await recorder.write(
                    "agent_error",
                    agent=name,
                    req_id=req_id,
                    message=f"{type(exc).__name__}: {exc}",
                )
                break

            result["actions"] += 1
            for message in messages:
                kind = message.get("t")
                if kind == "dialog":
                    metrics.observe_dialogue(message)
                    agent.dialogue = message if message.get("kind") == "npc" else None
                elif kind == "dialog_end":
                    agent.dialogue = None
                elif kind == "error":
                    code = message.get("code")
                    if (
                        action.get("t") == "attack"
                        and code in ("cooldown", "player_dead")
                        and message.get("req_id") == req_id
                    ):
                        metrics.reject_pending_attack()
                    if code not in ("cooldown", "player_dead"):
                        result["errors"] += 1
                        await recorder.write(
                            "server_error",
                            agent=name,
                            req_id=message.get("req_id"),
                            code=code,
                            message=message.get("text"),
                        )
                elif kind == "state":
                    result["states"] += 1
                    metrics.observe_state(
                        message,
                        elapsed_seconds=time.monotonic() - agent_started_at,
                    )
                    violations = check_state(message)
                    for violation in violations:
                        result["violations"] += 1
                        await recorder.write(
                            "violation",
                            agent=name,
                            req_id=req_id,
                            message=violation,
                            state=_state_summary(message),
                        )
                    await recorder.write(
                        "state",
                        agent=name,
                        req_id=req_id,
                        snapshot=_state_summary(message),
                        violations=violations,
                    )

            await asyncio.sleep(args.interval)
    except Exception as exc:
        result["errors"] += 1
        await recorder.write(
            "agent_error",
            agent=name,
            message=f"{type(exc).__name__}: {exc}",
        )
    finally:
        result["metrics"] = metrics.summary()
        await connection.close()
        await recorder.write("agent_summary", **result)

    return result


async def run_testlab(args: argparse.Namespace) -> int:
    log_path = _new_log_path()
    recorder = JsonlRecorder(log_path)
    try:
        await recorder.write(
            "run_start",
            host=args.host,
            port=args.port,
            scenario=args.scenario,
            agents=args.agents,
            duration=args.duration,
            interval=args.interval,
            agent_seed=args.seed,
            world_seed=args.world_seed,
            name_prefix=args.name_prefix,
        )
        results = await asyncio.gather(
            *(run_agent(index, args, recorder) for index in range(1, args.agents + 1))
        )
        totals = {
            key: sum(result[key] for result in results)
            for key in ("actions", "states", "errors", "violations")
        }
        await recorder.write("run_summary", agents=results, totals=totals)
    finally:
        recorder.close()

    print(format_report(results, args.duration, args.scenario))
    print(f"\nLog: {log_path}")
    return 1 if totals["errors"] or totals["violations"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Everwild Test Lab — seeded black-box network test clients"
    )
    parser.add_argument("--host", default="127.0.0.1", help="server address")
    parser.add_argument("--port", type=int, default=7777, help="server TCP port")
    parser.add_argument("--agents", type=int, default=1, help="number of virtual players (1..100)")
    parser.add_argument(
        "--scenario",
        choices=("random", "combat"),
        default="random",
        help="agent workload: random exploration or target-driven combat",
    )
    parser.add_argument("--duration", type=float, default=60.0, help="test duration per agent, seconds")
    parser.add_argument("--interval", type=float, default=0.5, help="delay between actions, seconds")
    parser.add_argument("--seed", type=int, default=12345, help="deterministic agent RNG seed")
    parser.add_argument(
        "--world-seed",
        default=None,
        help="optional server world seed, recorded as run metadata; configure the world seed on the server",
    )
    parser.add_argument("--name-prefix", default="Lab", help="prefix for virtual player names")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not 1 <= args.agents <= 100:
        parser.error("--agents must be between 1 and 100")
    if args.duration <= 0:
        parser.error("--duration must be greater than zero")
    if args.interval < 0.1:
        parser.error("--interval must be at least 0.1 seconds")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not args.name_prefix or len(args.name_prefix) + 3 > 20:
        parser.error("--name-prefix must be non-empty and leave room for a 3-digit suffix")
    if not args.name_prefix.isprintable():
        parser.error("--name-prefix must contain printable characters")
    try:
        return asyncio.run(run_testlab(args))
    except KeyboardInterrupt:
        print()
        print("Test Lab interrupted.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
