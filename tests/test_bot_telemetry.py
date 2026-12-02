"""Tests for compact JSONL bot telemetry."""
import json

from bot.telemetry import JsonlRecorder


def test_recorder_writes_timestamped_events(tmp_path):
    path = tmp_path / "run.jsonl"
    with JsonlRecorder(path) as recorder:
        recorder.record("decision", action={"t": "move", "dx": 1, "dy": 0})

    row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert row["event"] == "decision"
    assert row["action"]["t"] == "move"
    assert row["time"]


def test_state_packet_is_recorded_as_compact_summary(tmp_path):
    path = tmp_path / "run.jsonl"
    recorder = JsonlRecorder(path)
    recorder.record_packet("in", {
        "t": "state", "tick": 42, "dead": False,
        "level": {"name": "Surface"},
        "me": {"x": 8, "y": 9, "hp": 17, "maxhp": 20},
        "entities": [{"name": "Wolf"}, {"name": "Snake"}],
        "view": {"rows": ["a" * 80] * 80},
    })
    recorder.close()

    row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert row["event"] == "packet"
    assert row["state"] == {
        "tick": 42, "dead": False, "level": "Surface",
        "position": [8, 9], "hp": 17, "maxhp": 20, "entity_count": 2,
    }
    assert "view" not in row
