"""Small asyncio client for the public Everwild JSONL protocol."""
from __future__ import annotations

import asyncio
import json
from typing import Any


PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 1024 * 1024


class ProtocolError(RuntimeError):
    """Raised when the server sends an invalid or incompatible protocol message."""


class GameConnection:
    def __init__(self, host: str, port: int, name: str) -> None:
        self.host = host
        self.port = port
        self.name = name
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.welcome: dict[str, Any] | None = None
        self.state: dict[str, Any] | None = None
        self._sequence = 0

    async def connect(self, timeout: float = 10.0) -> None:
        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port, limit=MAX_MESSAGE_BYTES),
            timeout=timeout,
        )
        await self._send({
            "t": "hello",
            "name": self.name,
            "half_w": 30,
            "half_h": 20,
        })

        deadline = asyncio.get_running_loop().time() + timeout
        while self.welcome is None or self.state is None:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError("server did not send welcome and initial state")
            message = await self._read_message(remaining)
            kind = message.get("t")
            if kind == "error":
                raise ProtocolError(message.get("text", "server rejected the connection"))
            if kind == "welcome":
                version = message.get("version")
                if version != PROTOCOL_VERSION:
                    raise ProtocolError(
                        f"protocol mismatch: server v{version}, client v{PROTOCOL_VERSION}"
                    )
                self.welcome = message
            elif kind == "state":
                self.state = message

    def next_request_id(self) -> str:
        self._sequence += 1
        return f"{self.name}:{self._sequence}"

    async def perform(
        self,
        action: dict[str, Any],
        req_id: str,
        timeout: float = 8.0,
    ) -> list[dict[str, Any]]:
        """Send one command and collect messages until its matching acknowledgement."""
        if not isinstance(action, dict) or not isinstance(action.get("t"), str):
            raise ValueError("action must be a dictionary with a string 't' field")

        message = dict(action)
        message["req_id"] = req_id
        await self._send(message)

        received: list[dict[str, Any]] = []
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError(f"no acknowledgement for request {req_id}")
            event = await self._read_message(remaining)
            received.append(event)

            if event.get("t") == "state":
                self.state = event
                if event.get("ack") == req_id:
                    return received
            elif event.get("t") == "ack" and event.get("req_id") == req_id:
                return received

    async def _send(self, message: dict[str, Any]) -> None:
        if self.writer is None or self.writer.is_closing():
            raise ConnectionError("connection is not open")
        payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n"
        self.writer.write(payload.encode("utf-8"))
        await self.writer.drain()

    async def _read_message(self, timeout: float) -> dict[str, Any]:
        if self.reader is None:
            raise ConnectionError("connection is not open")
        line = await asyncio.wait_for(self.reader.readline(), timeout=timeout)
        if not line:
            raise ConnectionError("server closed the connection")
        if len(line) > MAX_MESSAGE_BYTES:
            raise ProtocolError(f"server message exceeds {MAX_MESSAGE_BYTES} bytes")
        try:
            message = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProtocolError(f"invalid JSONL message: {exc}") from exc
        if not isinstance(message, dict):
            raise ProtocolError("server message must be a JSON object")
        return message

    async def close(self) -> None:
        if self.writer is None:
            return
        self.writer.close()
        try:
            await self.writer.wait_closed()
        except OSError:
            pass
        self.writer = None
        self.reader = None
