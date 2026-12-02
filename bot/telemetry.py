"""Compact JSONL event recording for repeatable bot test runs."""
from __future__ import annotations
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

class JsonlRecorder:
    """Write timestamped decisions and compact protocol observations."""
    def __init__(self, path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("a", encoding="utf-8")
        self._lock = threading.Lock()

    def record(self, event: str, **fields) -> None:
        row = {"time": datetime.now(timezone.utc).isoformat(), "event": event, **fields}
        with self._lock:
            self._file.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            self._file.flush()

    def record_packet(self, direction: str, packet: dict) -> None:
        kind = packet.get("t", "unknown")
        if kind == "state":
            me = packet.get("me") or {}
            summary = {
                "tick": packet.get("tick"), "dead": packet.get("dead"),
                "level": (packet.get("level") or {}).get("name"),
                "position": [me.get("x"), me.get("y")],
                "hp": me.get("hp"), "maxhp": me.get("maxhp"),
                "entity_count": len(packet.get("entities") or []),
            }
            self.record("packet", direction=direction, type=kind, state=summary)
        elif kind == "welcome":
            self.record("packet", direction=direction, type=kind,
                        version=packet.get("version"),
                        item_count=len(packet.get("items") or {}),
                        tile_count=len(packet.get("tiles") or []))
        else:
            self.record("packet", direction=direction, type=kind, packet=packet)

    def close(self) -> None:
        with self._lock:
            if not self._file.closed:
                self._file.close()

    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, traceback):
        self.close()
