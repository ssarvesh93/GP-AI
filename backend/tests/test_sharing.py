"""Links are shown only when people elsewhere can open them."""
import importlib.util
import socket
import threading
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("gpai_start", Path(__file__).resolve().parents[2] / "start.py")
start = importlib.util.module_from_spec(spec)
spec.loader.exec_module(start)
HOST = "quiet-lake-test.trycloudflare.com"


@pytest.fixture
def name_server():
    """Answers like Cloudflare's name server. `reply` holds (flags, code, addresses)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    state = {"reply": (0x84, 3, []), "port": s.getsockname()[1]}

    def serve():
        while True:
            try:
                q, who = s.recvfrom(512)
            except OSError:
                return
            flags, code, ips = state["reply"]
            body = b"".join(b"\xc0\x0c\0\1\0\1\0\0\1\x2c\0\4" + socket.inet_aton(ip) for ip in ips)
            s.sendto(q[:2] + bytes([flags, code]) + b"\0\1" + len(ips).to_bytes(2, "big") + b"\0\0\0\0" + q[12:] + body, who)
    threading.Thread(target=serve, daemon=True).start()
    yield state
    s.close()


def test_reads_the_name_servers_answer(name_server):
    ask = lambda: start.ask_name_server("127.0.0.1", HOST, name_server["port"])  # noqa: E731
    assert ask() == []  # does not exist yet
    name_server["reply"] = (0x84, 0, ["104.16.230.132", "104.16.231.132"])
    assert ask() == ["104.16.230.132", "104.16.231.132"]
    name_server["reply"] = (0x80, 0, ["10.0.0.1"])
    assert ask() is None  # someone else on the network answered
    name_server["reply"] = (0x84, 5, [])
    assert ask() is None


def wait(monkeypatch, found, *, connected=True, works=True, alive=lambda: True, minutes=0.01):
    """`found` gives one reply of the name server after another; the last one stays."""
    found = list(found)
    monkeypatch.setattr(start, "ask_name_server", lambda *_: found.pop(0) if len(found) > 1 else found[0])
    monkeypatch.setattr(start, "ask_google", lambda *_: None)
    monkeypatch.setattr(start, "answers", lambda *_: works)
    event = threading.Event()
    if connected:
        event.set()
    return start.wait_until_reachable("https://" + HOST, event, alive, minutes, 0.01)


def test_waits_until_the_link_is_published_and_answers(monkeypatch, capsys):
    assert wait(monkeypatch, [[], [], None, [], ["1.2.3.4"]]) == "open"
    assert capsys.readouterr().out.count("Please do not restart") == 1


def test_says_why_a_link_does_not_work(monkeypatch):
    assert wait(monkeypatch, [["1.2.3.4"]], connected=False) == "offline"
    assert wait(monkeypatch, [[]]) == "unpublished"
    assert wait(monkeypatch, [["1.2.3.4"]], works=False) == "unpublished"
    assert wait(monkeypatch, [None]) == "unknown"
    assert wait(monkeypatch, [[]], alive=lambda: False) == "stopped"
    assert {"offline", "unpublished", "unknown"} == set(start.NOT_REACHABLE)
