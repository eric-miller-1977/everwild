"""Tests for the standalone bot TCP transport."""
import io
import json

from bot.connection import Connection


class FakeSocket:
    def __init__(self, incoming=""):
        self.incoming = incoming
        self.sent = []
        self.closed = False

    def settimeout(self, value):
        pass

    def makefile(self, mode, encoding=None):
        return io.StringIO(self.incoming)

    def sendall(self, data):
        self.sent.append(data)

    def shutdown(self, how):
        pass

    def close(self):
        self.closed = True


def test_connection_sends_json_lines(monkeypatch):
    fake = FakeSocket()
    monkeypatch.setattr("bot.connection.socket.create_connection",
                        lambda *args, **kwargs: fake)
    connection = Connection("localhost", 7777)
    connection.send(t="ping", req_id="bot:1")

    assert json.loads(fake.sent[0].decode("utf-8")) == {
        "t": "ping", "req_id": "bot:1"
    }
    assert fake.sent[0].endswith(b"\n")
    connection.close()


def test_connection_reader_decodes_json_lines(monkeypatch):
    fake = FakeSocket('{"t":"welcome","version":1}\n{"t":"pong"}\n')
    monkeypatch.setattr("bot.connection.socket.create_connection",
                        lambda *args, **kwargs: fake)
    connection = Connection("localhost", 7777)
    connection._reader_thread.join(timeout=1)

    assert connection.inbox.get_nowait() == {"t": "welcome", "version": 1}
    assert connection.inbox.get_nowait() == {"t": "pong"}
    connection.close()



def test_reader_skips_malformed_json_and_non_object_packets(monkeypatch):
    fake = FakeSocket(
        'not-json\\n[1, 2, 3]\\n{"t":"pong"}\\n'
    )
    monkeypatch.setattr("bot.connection.socket.create_connection",
                        lambda *args, **kwargs: fake)
    connection = Connection("localhost", 7777)
    connection._reader_thread.join(timeout=1)

    assert connection.inbox.get_nowait() == {"t": "pong"}
    assert connection.inbox.get_nowait() == {"t": "_closed"}
    connection.close()


def test_send_failure_notifies_agent_that_connection_closed(monkeypatch):
    class BrokenSocket(FakeSocket):
        def sendall(self, data):
            raise OSError("simulated disconnect")

    fake = BrokenSocket()
    monkeypatch.setattr("bot.connection.socket.create_connection",
                        lambda *args, **kwargs: fake)
    connection = Connection("localhost", 7777)

    connection.send(t="move", dx=1, dy=0)

    assert connection.inbox.get_nowait() == {"t": "_closed"}
    connection.close()


def test_close_is_idempotent(monkeypatch):
    fake = FakeSocket()
    monkeypatch.setattr("bot.connection.socket.create_connection",
                        lambda *args, **kwargs: fake)
    connection = Connection("localhost", 7777)

    connection.close()
    connection.close()

    assert fake.closed
