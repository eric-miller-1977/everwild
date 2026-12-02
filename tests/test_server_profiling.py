"""Tests for opt-in server performance instrumentation."""

import logging
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER_DIR))

import server as server_module  # noqa: E402


class FakeTransport:
    def get_write_buffer_size(self):
        return 0


class FakeWriter:
    def __init__(self):
        self.transport = FakeTransport()
        self.payloads = []
        self.closed = False

    def write(self, data):
        self.payloads.append(data)

    def close(self):
        self.closed = True


def test_profiler_reports_average_p95_and_max(caplog):
    profiler = server_module.ServerProfiler(interval=1)
    profiler.last_report = 100.0
    profiler.observe("tick_total", 0.010)
    profiler.observe("tick_total", 0.030)
    profiler.increment("ticks", 2)

    with caplog.at_level(logging.INFO, logger="server"):
        assert profiler.report_if_due(now=101.0)

    assert "PROFILE window=1.0s" in caplog.text
    assert "tick_total[n=2,avg=20.00" in caplog.text
    assert "p95=30.00" in caplog.text
    assert "ticks=2" in caplog.text
    assert profiler.samples == {}
    assert profiler.counters == {}


def test_session_send_records_serialization_and_queued_bytes():
    profiler = server_module.ServerProfiler(interval=60)
    writer = FakeWriter()
    session = server_module.Session(
        sid=1, name="ProfilerTest", writer=writer, view={},
        half_w=5, half_h=5,
    )
    session.profiler = profiler

    session.send({"t": "test", "text": "hello"})

    assert len(writer.payloads) == 1
    assert profiler.counters["messages"] == 1
    assert profiler.counters["bytes_queued"] == len(writer.payloads[0])
    assert len(profiler.samples["serialize_encode"]) == 1
    assert len(profiler.samples["writer_write"]) == 1


def test_game_tick_records_simulation_snapshot_and_network_metrics():
    game = server_module.GameServer(tick=0.01, profile=True)
    game.join("ProfilerTest", FakeWriter(), half_w=10, half_h=8)

    game.tick()

    expected = {
        "day_clock", "crops", "livestock", "villagers",
        "village_production", "step_level", "snapshot_build",
        "serialize_encode", "writer_write", "tick_total",
    }
    assert expected.issubset(game.profiler.samples.keys())
    assert game.profiler.counters["ticks"] == 1
    assert game.profiler.counters["sessions_ticked"] == 1
    assert game.profiler.counters["snapshots"] == 1
