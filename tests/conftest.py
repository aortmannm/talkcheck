"""Shared fixtures, per test run: a fake Ollama, the Whisper service with a fake model,
and the talkcheck app pointed at both over HTTP, like in production.

The app reads its settings from the environment at import time, so they are set here
before the app is imported. Tests that need other values monkeypatch `settings`.
"""

import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pytest
from fakes import FakeOllama, FakeStt, ServerThread, free_port

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(tempfile.mkdtemp(prefix="talkcheck-test-"))
OLLAMA_PORT = free_port()
STT_PORT = free_port()
os.environ.update(
    DATA_DIR=str(DATA),
    OLLAMA_URL=f"http://127.0.0.1:{OLLAMA_PORT}",
    WHISPER_URL=f"http://127.0.0.1:{STT_PORT}",
    RESUME_GRACE_S="30",
    WHISPER_RETRY_S="1",
    WHISPER_IDLE_UNLOAD_S="0",
)
sys.path.insert(0, str(ROOT / "app"))

from talkcheck.config import settings  # noqa: E402, F401 - re-exported for the tests
from talkcheck.main import app as talkcheck_app  # noqa: E402
from talkcheck.main import services  # noqa: E402

SR = 16000


@pytest.fixture(scope="session")
def ollama():
    fake = FakeOllama()
    srv = ServerThread(fake.app, OLLAMA_PORT).start()
    yield fake
    srv.stop()


@pytest.fixture(scope="session")
def stt():
    fake = FakeStt()
    srv = ServerThread(fake.app, STT_PORT).start()
    yield fake
    srv.stop()


@pytest.fixture(scope="session")
def server(ollama, stt):
    srv = ServerThread(talkcheck_app).start()
    deadline = time.time() + 10
    while services.stt.state != "ready" and time.time() < deadline:
        time.sleep(0.05)
    yield srv
    srv.stop()


@pytest.fixture
def app(server, ollama, stt):
    """The running server, in a known state for each test, and left clean afterwards.

    A talk a test leaves behind (failed before stop(), or a browser page) keeps running
    on the server and takes the fake Whisper's words and the GPU from the next test, and
    keeps its summary paused. So every test ends with no talk and no summary running,
    instead of the next one waiting a while and starting anyway.
    """
    stt.reset()
    services.lists.path.unlink(missing_ok=True)  # saved lists are global: each test starts with none
    wait_for(lambda: services.stt.ready, 10)
    ollama.summary_delay = 0.01
    ollama.judge_delay = 0.05
    assert not services.live and not services.summaries.running, "a previous test left a talk or summary running"
    yield server
    stt.reset()  # a GPU a failed test left full would keep a leftover talk from finishing
    while TALKS:
        TALKS.pop().close()
    talks = list(services.live.values()) + ORPHANS
    ORPHANS.clear()
    for s in talks:  # detached talks would wait RESUME_GRACE_S
        server.call(s.stopped.set)
    wait_for(lambda: not services.live and all(s.done.is_set() for s in talks), 30)
    for info in list(services.summaries.running.values()):
        server.call(info["task"].cancel)
    wait_for(lambda: not services.summaries.running, 10)


@pytest.fixture
def base(app):
    return f"http://127.0.0.1:{app.port}"


@pytest.fixture
def ws_url(app):
    return f"ws://127.0.0.1:{app.port}/ws"


def speech(seconds, seed=1):
    """Int16 PCM that looks like speech to the cut-point search: 3 Hz bursts of noise."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    env = (np.sin(2 * np.pi * 3 * t) > 0) * 0.9 + 0.1
    return (rng.standard_normal(len(t)) * 0.2 * env * 32767).astype(np.int16).tobytes()


TALKS = []  # every Talk of the current test; the `app` fixture closes them
ORPHANS = []  # talks a test took out of services.live (a "server restart"); still running


class Talk:
    """A browser stand-in on the WebSocket protocol (sync, for readable tests)."""

    def __init__(self, url, cfg=None, resume=None):
        from websockets.sync.client import connect

        self.ws = connect(url, max_size=None, open_timeout=5).__enter__()
        TALKS.append(self)
        self.msgs = []
        self.ws.send(json.dumps({"type": "resume", "session_id": resume} if resume else cfg))

    def recv(self, timeout=10):
        m = json.loads(self.ws.recv(timeout=timeout))
        self.msgs.append(m)
        return m

    def until(self, kind, timeout=30):
        deadline = time.time() + timeout
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError(f"no {kind!r} within {timeout}s; got {[m['type'] for m in self.msgs][-10:]}")
            m = self.recv(left)
            if m["type"] == kind:
                return m

    def send_pcm(self, pcm, chunk=8000):
        for i in range(0, len(pcm), chunk):
            self.ws.send(pcm[i : i + chunk])

    def stop(self):
        self.ws.send(json.dumps({"type": "stop"}))
        return self.until("done", 60)

    def drop(self):
        """Like WLAN going away: the socket dies without a close handshake."""
        try:
            self.ws.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.ws.socket.close()

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def config(bullets, **kw):
    return {"bullets": bullets, "language": "de", "keep_audio": True, "mode": "replay", **kw}


def wait_for(cond, timeout=10, every=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        v = cond()
        if v:
            return v
        time.sleep(every)
    raise TimeoutError("condition not met")
