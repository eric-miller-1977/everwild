"""Command-line tests for the autonomous neural bot."""
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from bot.cli import build_parser  # noqa: E402


def test_bot_cli_uses_a_persistent_brain_path_and_has_no_profession_option():
    args = build_parser().parse_args(["--brain", "/tmp/everwild-brain.json"])

    assert args.brain == "/tmp/everwild-brain.json"
    assert not hasattr(args, "role")
