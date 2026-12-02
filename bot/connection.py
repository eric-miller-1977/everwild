"""TCP JSON-lines transport used by the standalone bot application."""
from __future__ import annotations
import json
import queue
import socket
import threading

class Connection:
    """Threaded JSON-lines connection exposing the agent's inbox/send interface."""
    def __init__(self, host: str, port: int, recorder=None, timeout: float = 10.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(None)
        self.inbox = queue.Queue()
        self.lock = threading.Lock()
        self.recorder = recorder
        self._closed = False
        self._reader_file = self.sock.makefile("r", encoding="utf-8")
        self._reader_thread = threading.Thread(target=self._reader, daemon=True)
        self._reader_thread.start()

    def _record(self, direction: str, packet: dict) -> None:
        if self.recorder is not None:
            self.recorder.record_packet(direction, packet)

    def _reader(self) -> None:
        try:
            for line in self._reader_file:
                try:
                    packet = json.loads(line)
                except json.JSONDecodeError:
                    if self.recorder is not None:
                        self.recorder.record("protocol_error", direction="in",
                                             error="invalid_json", raw=line[:512])
                    continue
                if isinstance(packet, dict):
                    self._record("in", packet)
                    self.inbox.put(packet)
        except (OSError, ValueError):
            pass
        finally:
            self.inbox.put({"t": "_closed"})

    def send(self, **message) -> None:
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        self._record("out", message)
        try:
            with self.lock:
                if self._closed:
                    raise OSError("connection is closed")
                self.sock.sendall(data)
        except OSError:
            self.inbox.put({"t": "_closed"})

    def close(self) -> None:
        with self.lock:
            if self._closed:
                return
            self._closed = True
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
        try:
            self._reader_file.close()
        except OSError:
            pass
        if self._reader_thread is not threading.current_thread():
            self._reader_thread.join(timeout=1.0)
