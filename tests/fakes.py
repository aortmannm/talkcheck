"""Stand-ins for the GPU parts, so the whole server can be tested on any machine.

FakeStt runs the real Whisper service (stt/server.py) with a fake model that hands out
the words of examples/talk.txt at 2.5 words per second of audio, so tests know which
sentence arrives when. FakeOllama answers the judge
by keyword match and streams summaries slowly enough to watch and cancel them.
"""

import asyncio
import json
import re
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

ROOT = Path(__file__).resolve().parent.parent
WORDS = (ROOT / "examples" / "talk.txt").read_text().split()
WORDS_PER_S = 2.5


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ServerThread:
    """Runs an ASGI app with uvicorn in a background thread; stop() closes all connections."""

    def __init__(self, app, port=None):
        self.port = port or free_port()
        self.server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning", ws_ping_interval=None)
        )
        self.loop = None  # the server's event loop, for calls from the test thread
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):  # like uvicorn.Server.run, but keeps the loop
        async def serve():
            self.loop = asyncio.get_running_loop()
            await self.server.serve()

        asyncio.run(serve(), loop_factory=self.server.config.get_loop_factory())

    def call(self, fn):
        """Run fn on the server's event loop (asyncio objects are not thread-safe)."""
        self.loop.call_soon_threadsafe(fn)

    def start(self):
        self.thread.start()
        deadline = time.time() + 10
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("server did not start")
            time.sleep(0.02)
        return self

    def stop(self):
        self.server.should_exit = True
        self.thread.join(10)


def load_stt_service():
    """The real Whisper service (stt/server.py) as a module, to run it with a fake model."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("stt_server", ROOT / "stt" / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeModel:
    """Stands in for faster_whisper.WhisperModel: hands out the words of examples/talk.txt
    at 2.5 words per second of audio, so tests know which sentence arrives when."""

    def __init__(self, ctl):
        self.ctl = ctl

    def transcribe(self, audio, language=None, initial_prompt=None, **_kw):
        ctl = self.ctl
        if ctl.fail_next_transcribe:
            ctl.fail_next_transcribe -= 1
            raise RuntimeError("something went wrong in the model (test)")
        dur = len(audio) / 16000
        ctl.calls.append(round(dur, 2))
        ctl.prompts.append(initial_prompt)
        # like the real model: quiet audio comes back as "… … …", and a prompt that ends in
        # dots makes it answer with dots even for speech
        if not np.abs(audio).max() or (initial_prompt or "").rstrip().endswith("…"):
            dots = SimpleNamespace(start=0.0, end=dur, text=" … … … …", no_speech_prob=0.1, avg_logprob=-0.5)
            return iter([dots]), SimpleNamespace(language=language or "de")
        n = round(dur * WORDS_PER_S)
        w = WORDS[ctl.cursor : ctl.cursor + n]
        ctl.cursor = (ctl.cursor + n) % len(WORDS)
        time.sleep(0.05)
        segs = [SimpleNamespace(start=0.0, end=dur, text=" " + " ".join(w), no_speech_prob=0.01, avg_logprob=-0.2)]
        if w:
            # a "segment" of silence the app must drop
            segs.append(SimpleNamespace(start=dur, end=dur, text=" Untertitel", no_speech_prob=0.9, avg_logprob=-1.0))
        return (iter(segs if w else [])), SimpleNamespace(language=language or "de")


class FakeStt:
    """The Whisper service with a fake model. fill_gpu()/free_gpu() simulate a full GPU."""

    def __init__(self):
        self.server = load_stt_service()
        self.cursor, self.calls, self.prompts = 0, [], []
        self.gpu_full = False
        self.fail_next_transcribe = 0

        def load_model():
            if self.gpu_full:
                raise RuntimeError("CUDA failed with error out of memory")
            return FakeModel(self)

        self.server.load_model = load_model
        self.app = self.server.app

    def fill_gpu(self):
        """Another program takes the GPU: the model is gone and cannot load until free_gpu().
        Only a service on the GPU can run out of GPU memory. The test decides when the GPU
        is free again, not the clock: a slow runner must not see it free before it looked."""
        self.server.DEVICE = "cuda"
        self.gpu_full = True
        self.server.WHISPER.model = None

    def free_gpu(self):
        """The other program is done; the service's keeper loads the model on its next try."""
        self.gpu_full = False

    def reset(self):
        self.server.DEVICE = "cpu"
        self.cursor = 0
        self.calls.clear()
        self.prompts.clear()
        self.gpu_full = False
        self.fail_next_transcribe = 0


class FakeOllama:
    """Judge: a point is 'explained' when all its words occur in the transcript, 'mentioned'
    when some do. Summaries stream one word per `summary_delay` seconds."""

    def __init__(self):
        self.summary_delay = 0.01
        self.judge_delay = 0.05
        self.chats = 0
        self.streams_started = 0
        self.streams_finished = 0
        self.active_streams = 0
        self.max_active_while_talk = 0
        self.app = FastAPI()
        a = self.app

        @a.post("/api/generate")
        async def generate():
            return {"done": True}

        self.models = ["qwen3:8b"]  # what /api/tags lists
        self.pull_steps = 3
        self.pulls = 0

        @a.get("/api/tags")
        async def tags():
            return {"models": [{"name": m, "model": m} for m in self.models]}

        @a.post("/api/pull")
        async def pull(req: Request):
            name = (await req.json())["model"]
            self.pulls += 1

            async def progress():
                for i in range(1, self.pull_steps + 1):
                    await asyncio.sleep(0.3)
                    yield (
                        json.dumps({"status": "downloading", "total": 1000, "completed": i * 1000 // self.pull_steps})
                        + "\n"
                    )
                self.models.append(name)
                yield json.dumps({"status": "success"}) + "\n"

            return StreamingResponse(progress(), media_type="application/x-ndjson")

        @a.get("/api/ps")
        async def ps():
            return {"models": [{"name": "qwen3:8b", "model": "qwen3:8b"}]}

        @a.post("/api/chat")
        async def chat(req: Request):
            body = await req.json()
            prompt = body["messages"][0]["content"]
            if body.get("stream"):
                return StreamingResponse(self._stream(prompt), media_type="application/x-ndjson")
            self.chats += 1
            await asyncio.sleep(self.judge_delay)
            return {"message": {"content": json.dumps(self.judge(prompt))}}

    @staticmethod
    def judge(prompt):
        points = dict(re.findall(r"^(b\d+): (.*)$", prompt, re.M))
        tokens = re.findall(r"\w+", prompt.split("Transcript:\n", 1)[1].lower())
        out = {}
        for k, v in points.items():
            ws = set(re.findall(r"\w+", v.lower()))
            hit = ws & set(tokens)
            spans = []
            if ws and hit == ws:
                # quote the shortest passage that contains all the point's words, like a real model
                spans = [
                    (j - i, i, j)
                    for i in range(len(tokens))
                    for j in range(i + 1, min(len(tokens), i + 60) + 1)
                    if tokens[i] in ws and ws <= set(tokens[i:j])
                ]
            if spans:
                _, i, j = min(spans)
                out[k] = {"quote": " ".join(tokens[i:j]), "status": "explained"}
            elif hit:
                out[k] = {"quote": next(w for w in tokens if w in hit), "status": "mentioned"}
            else:
                out[k] = {"quote": "", "status": "not_addressed"}
        return out

    async def _stream(self, prompt):
        self.streams_started += 1
        self.active_streams += 1
        try:
            n_points = prompt.count("(automatic check:")
            text = (
                "## Summary\nThe speaker explains the report.\n## Talking points\n"
                + "".join(f"- point {i + 1}: covered\n" for i in range(n_points))
                + "## Suggestions\n- be brief"
            )
            for w in text.split(" "):
                await asyncio.sleep(self.summary_delay)
                yield json.dumps({"message": {"content": w + " "}, "done": False}) + "\n"
            yield json.dumps({"message": {"content": ""}, "done": True}) + "\n"
            self.streams_finished += 1
        finally:
            self.active_streams -= 1
