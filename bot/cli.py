"""Command-line entry point for the standalone Everwild bot."""
from __future__ import annotations
import argparse
import sys
from .agent import AutoPlayer, parse_debug_categories, random_bot_name
from .brain import NeuralBrain, default_brain_path
from .connection import Connection
from .telemetry import JsonlRecorder

def build_parser():
    parser = argparse.ArgumentParser(description="Everwild autonomous player and black-box game tester")
    parser.add_argument("--host", default="127.0.0.1", help="game server host")
    parser.add_argument("--port", type=int, default=7777, help="game server TCP port")
    parser.add_argument("--name", default=None, help="character name (random by default)")
    parser.add_argument(
        "--brain", default=str(default_brain_path()), metavar="PATH",
        help="path for the persistent learning model",
    )
    parser.add_argument("--max-actions", type=int, default=0, help="stop after N actions; 0 means unlimited")
    parser.add_argument("--report-interval", type=float, default=30.0, help="local status report interval in seconds")
    parser.add_argument("--action-delay", type=float, default=0.5, help="delay between actions in seconds")
    parser.add_argument("--debug", default="", metavar="CATEGORIES",
                        help="goal,movement,combat,survival,exploration,inventory or all")
    parser.add_argument("--events", metavar="PATH", help="append compact JSONL telemetry to PATH")
    parser.add_argument("--watch", action="store_true",
                        help="show the bot playing in the game's curses renderer")
    parser.add_argument("--ui-dir", default=None, metavar="PATH",
                        help="client_ui directory for --watch (defaults to client/client_ui)")
    return parser

def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        debug_categories = parse_debug_categories(args.debug)
    except ValueError as exc:
        parser.error(str(exc))
    viewer = None
    if args.watch:
        try:
            from .view import BotViewer
            viewer = BotViewer(ui_dir=args.ui_dir)
        except (FileNotFoundError, ImportError, OSError) as exc:
            print(f"[bot] cannot start spectator view: {exc}", file=sys.stderr)
            return 2

    name = args.name or random_bot_name()
    try:
        brain = NeuralBrain(args.brain)
    except (OSError, ValueError) as exc:
        print(f"[bot] cannot load brain model {args.brain}: {exc}", file=sys.stderr)
        return 2
    recorder = JsonlRecorder(args.events) if args.events else None
    connection = None
    try:
        connection = Connection(args.host, args.port, recorder=recorder)
        connection.send(t="hello", name=name, half_w=40, half_h=40)
        if not viewer:
            print(f"[bot] connecting to {args.host}:{args.port} as {name}", flush=True)
        agent = AutoPlayer(connection, name, max_actions=args.max_actions,
                           brain=brain,
                           report_interval=args.report_interval,
                           action_delay=args.action_delay,
                           debug_categories=debug_categories,
                           event_recorder=recorder,
                           viewer=viewer)
        return viewer.run(agent) if viewer else agent.run()
    except OSError as exc:
        print(f"[bot] connection failed: {exc}", file=sys.stderr, flush=True)
        return 2
    finally:
        if connection is not None:
            connection.close()
        if recorder is not None:
            recorder.close()
