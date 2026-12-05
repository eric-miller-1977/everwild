"""Protocol compatibility tests for the network client."""
import importlib.util
from pathlib import Path
import threading
from types import SimpleNamespace

CLIENT_PATH = Path(__file__).resolve().parents[1] / "client" / "client.py"
SPEC = importlib.util.spec_from_file_location("everwild_network_client", CLIENT_PATH)
client_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client_module)


def make_client():
    client = client_module.Client.__new__(client_module.Client)
    client.welcome = None
    client.protocol_error = None
    client.closed = False
    client.log = []
    client.render_state = None
    client.screen_ui = None
    return client


def test_client_accepts_matching_protocol_version():
    client = make_client()
    message = {"t": "welcome", "version": client_module.PROTOCOL_VERSION}

    client.on_message(message)

    assert client.welcome is message
    assert client.protocol_error is None
    assert client.closed is False


def test_client_rejects_mismatched_protocol_version():
    closed = []
    client = make_client()
    client.net = SimpleNamespace(close=lambda: closed.append(True))
    message = {"t": "welcome", "version": client_module.PROTOCOL_VERSION + 1}

    client.on_message(message)

    assert client.welcome is None
    assert client.protocol_error is not None
    assert "Несовместимая версия протокола" in client.protocol_error
    assert client.closed is True
    assert client.log and client.protocol_error in client.log[-1]
    assert closed == [True]



def test_net_close_shuts_down_socket_once():
    calls = []

    class FakeSocket:
        def shutdown(self, how):
            calls.append(("shutdown", how))

        def close(self):
            calls.append(("close",))

    net = client_module.Net.__new__(client_module.Net)
    net.sock = FakeSocket()
    net.lock = threading.Lock()
    net._closed = False

    net.close()
    net.close()

    assert calls == [
        ("shutdown", client_module.socket.SHUT_RDWR),
        ("close",),
    ]
