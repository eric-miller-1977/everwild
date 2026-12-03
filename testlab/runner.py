"""CLI runner for seeded black-box Everwild test sessions."""
from __future__ import annotations

import argparse
import asyncio
import time
from typing import Any

from .agent import RandomAgent
from .checks import check_state
from .protocol import GameConnection
from .report import AgentMetrics, format_report


def _state_summary(state: dict[str, Any]) -> dict[str, Any]:
    me = state.get("me") or {}
    level = state.get("level") or {}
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
        "entities": len(state.get("entities") or []),
    }


async def run_agent(index: int, args: argparse.Namespace) -> dict[str, Any]:
    name = f"{args.name_prefix}{index:03d}"
    agent = RandomAgent(args.seed + index)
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
        metrics.observe_state(connection.state or {})
        for _violation in check_state(connection.state or {}):
            result["violations"] += 1

        deadline = time.monotonic() + args.duration
        while time.monotonic() < deadline:
            if connection.state is None or connection.welcome is None:
                raise RuntimeError("connection has no initial state")
            action = agent.choose_action(connection.state, connection.welcome)
            metrics.observe_action(action)
            req_id = connection.next_request_id()

            try:
                started = time.perf_counter()
                messages = await connection.perform(action, req_id)
                metrics.observe_response((time.perf_counter() - started) * 1000)
            except (OSError, ConnectionError, TimeoutError, RuntimeError):
                result["errors"] += 1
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
                    if code not in ("cooldown", "player_dead"):
                        result["errors"] += 1
                elif kind == "state":
                    result["states"] += 1
                    metrics.observe_state(message)
                    result["violations"] += len(check_state(message))

            await asyncio.sleep(args.interval)
    except Exception:
        result["errors"] += 1
    finally:
        result["metrics"] = metrics.summary()
        await connection.close()

    return result


async def run_testlab(args: argparse.Namespace) -> int:
    results = await asyncio.gather(
        *(run_agent(index, args) for index in range(1, args.agents + 1))
    )
    totals = {
        key: sum(result[key] for result in results)
        for key in ("actions", "states", "errors", "violations")
    }

    print(format_report(results, args.duration))
    return 1 if totals["errors"] or totals["violations"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Everwild Test Lab — seeded black-box network test clients"
    )
    parser.add_argument("--host", default="127.0.0.1", help="server address")
    parser.add_argument("--port", type=int, default=7777, help="server TCP port")
    parser.add_argument("--agents", type=int, default=1, help="number of virtual players (1..100)")
    parser.add_argument("--duration", type=float, default=60.0, help="test duration per agent, seconds")
    parser.add_argument("--interval", type=float, default=0.5, help="delay between actions, seconds")
    parser.add_argument("--seed", type=int, default=12345, help="deterministic agent RNG seed")
    parser.add_argument(
        "--world-seed",
        default=None,
        help="optional server world seed, shown in run configuration (does not configure the server)",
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
        print("\\nTest Lab interrupted.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
