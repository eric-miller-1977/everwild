"""Tests for configurable server world simulation speed."""

import math
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

import server as server_module  # noqa: E402


def test_world_speed_scales_tick_interval():
    assert server_module.scaled_tick_interval(0.6, 1.0) == 0.6
    assert math.isclose(server_module.scaled_tick_interval(0.6, 2.0), 0.3)
    assert math.isclose(server_module.scaled_tick_interval(0.6, 5.0), 0.12)


def test_world_speed_rejects_non_positive_or_non_finite_values():
    for tick, speed in ((0, 1), (-1, 1), (0.6, 0), (0.6, -2),
                        (math.inf, 1), (0.6, math.nan)):
        try:
            server_module.scaled_tick_interval(tick, speed)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid tick or speed should be rejected")
