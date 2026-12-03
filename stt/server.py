"""talkcheck-stt: faster-whisper behind the OpenAI transcription API, on the CPU or the GPU.

talkcheck itself has no AI models; it sends 5-28 s pieces of audio here. Any server with
the same API works too, this one adds what a live checklist needs:

- the model is loaded at start and kept, so another GPU user cannot take its memory
  between talks; if the GPU is full, loading is retried every WHISPER_RETRY_S;
- GET /status says ready / loading / gpu_full / error, so the app can tell the speaker;
- voice activity detection is on, and every segment carries no_speech_prob.

API
  POST /v1/audio/transcriptions   multipart: file, model, language, prompt, response_format
                                  (json | verbose_json | text), temperature
  GET  /status                    {"state", "message", "model"}
  GET  /health                    liveness
If STT_API_KEY is set, requests need "Authorization: Bearer <key>".

Device: by default `small` on the CPU (int8, 4 threads), which leaves the GPU to the judge:
on an entry-level 8 GB card and a 6-core CPU that halved the time from sentence to tick. WHISPER_DEVICE=cuda
switches to `large-v3-turbo` (int8_float16) on the GPU; WHISPER_MODEL,
WHISPER_COMPUTE_TYPE and WHISPER_CPU_THREADS override the defaults.
"""

import asyncio
import gc
import io
import os
import subprocess
import threading
import time
import wave
from contextlib import asynccontextmanager

import numpy as np
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse


def config(env):
    """(device, model, compute type, CPU threads) from the environment; the defaults follow the device."""
    device = env.get("WHISPER_DEVICE") or "cpu"
    gpu = device == "cuda"
    model = env.get("WHISPER_MODEL") or ("large-v3-turbo" if gpu else "small")
    compute = env.get("WHISPER_COMPUTE_TYPE") or ("int8_float16" if gpu else "int8")
    return device, model, compute, int(env.get("WHISPER_CPU_THREADS") or 4)


DEVICE, MODEL, COMPUTE, CPU_THREADS = config(os.environ)
MODELS_DIR = os.environ.get("MODELS_DIR", "/models")
IDLE_UNLOAD_S = int(os.environ.get("WHISPER_IDLE_UNLOAD_S", "0"))  # 0 = keep loaded
RETRY_S = int(os.environ.get("WHISPER_RETRY_S", "10"))
API_KEY = os.environ.get("STT_API_KEY", "")
SR = 16000


def load_model():
    """Replaced in tests."""
    from faster_whisper import WhisperModel

    return WhisperModel(MODEL, device=DEVICE, compute_type=COMPUTE, cpu_threads=CPU_THREADS, download_root=MODELS_DIR)


def gpu_used():
    """'7.0 of 8.0 GB used', or a plain phrase if nvidia-smi is not available."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
        used, total = (float(x) / 1024 for x in out.split("\n")[0].split(","))
        return f"{used:.1f} of {total:.1f} GB used"
    except Exception:
        return "no room left"


class Whisper:
    def __init__(self):
        self.model, self.lock, self.last_used = None, threading.Lock(), 0.0
        self.state, self.message = "loading", "loading speech recognition"

    def _load(self):
        try:
            if self.state != "gpu_full":  # a retry keeps saying why it waits
                self.state, self.message = "loading", "loading speech recognition"
            self.model = load_model()
            self.state, self.message = "ready", "ready"
        except Exception as e:
            self.model = None
            gc.collect()  # give back what the failed attempt allocated
            if DEVICE == "cuda" and "out of memory" in str(e).lower():
                # message first (nvidia-smi takes a moment), then both at once: a request in
                # between must not see "gpu_full" with the old "loading" message
                msg = f"GPU memory is full ({gpu_used()}), another program is using it. Trying again every {RETRY_S} s."
                self.state, self.message = "gpu_full", msg
            else:
                self.state, self.message = "error", f"speech recognition failed to load: {e}"
            raise

    def try_load(self):
        with self.lock:
            if self.model is None:
                try:
                    self._load()
                except Exception:
                    return False
            return True

    def transcribe(self, audio, language, prompt, temperature):
        with self.lock:
            if self.model is None:
                self._load()
            segs, info = self.model.transcribe(
                audio,
                language=language or None,
                beam_size=1,
                temperature=temperature,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                condition_on_previous_text=False,
                initial_prompt=prompt or None,
            )
            out = [
                {
                    "id": i,
                    "start": round(s.start, 2),
                    "end": round(s.end, 2),
                    "text": s.text,
                    "no_speech_prob": s.no_speech_prob,
                    "avg_logprob": s.avg_logprob,
                }
                for i, s in enumerate(segs)
            ]
            self.last_used = time.time()
            return out, getattr(info, "language", language)

    def maybe_unload(self):
        if not IDLE_UNLOAD_S:
            return
        with self.lock:
            if self.model is not None and time.time() - self.last_used > IDLE_UNLOAD_S:
                self.model = None
                self.state, self.message = "unloaded", "unloaded after idle, loads with the next request"
                gc.collect()


WHISPER = Whisper()


async def keeper():
    """Keeps the model loaded; retries while the GPU is full."""
    while True:
        wanted = WHISPER.model is None and WHISPER.state != "unloaded"
        if wanted and not await asyncio.to_thread(WHISPER.try_load):
            await asyncio.sleep(RETRY_S)
            continue
        await asyncio.sleep(1)
        await asyncio.to_thread(WHISPER.maybe_unload)


@asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(keeper())
    yield
    task.cancel()


app = FastAPI(title="talkcheck-stt", lifespan=lifespan)


def check_key(request: Request):
    if API_KEY and request.headers.get("authorization", "") != f"Bearer {API_KEY}":
        raise HTTPException(401, "invalid API key")


def decode(data: bytes):
    """16 kHz mono float32. WAV is read directly; anything else goes through PyAV."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            if w.getsampwidth() == 2 and w.getnchannels() == 1 and w.getframerate() == SR:
                return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    except (wave.Error, EOFError):
        pass
    from faster_whisper import decode_audio

    return decode_audio(io.BytesIO(data), sampling_rate=SR)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/status")
def status():
    return {"state": WHISPER.state, "message": WHISPER.message, "model": MODEL}


@app.post("/v1/audio/transcriptions", dependencies=[Depends(check_key)])
def transcriptions(
    file: UploadFile = File(...),  # noqa: B008
    model: str = Form(MODEL),
    language: str | None = Form(None),
    prompt: str | None = Form(None),
    response_format: str = Form("json"),
    temperature: float = Form(0.0),
):
    if WHISPER.model is None and WHISPER.state in ("gpu_full", "error", "loading"):
        return JSONResponse(
            {"error": {"message": WHISPER.message, "type": WHISPER.state}},
            status_code=503,
            headers={"Retry-After": "5"},
        )
    try:
        audio = decode(file.file.read())
    except Exception as e:
        raise HTTPException(400, f"could not read the audio: {e}") from e
    try:
        segments, lang = WHISPER.transcribe(audio, language, prompt, temperature)
    except Exception as e:
        if "out of memory" in str(e).lower():
            return JSONResponse({"error": {"message": str(e), "type": "gpu_full"}}, status_code=503)
        raise
    text = "".join(s["text"] for s in segments).strip()
    if response_format == "text":
        return PlainTextResponse(text)
    if response_format == "verbose_json":
        return {
            "task": "transcribe",
            "language": lang,
            "duration": round(len(audio) / SR, 2),
            "text": text,
            "segments": segments,
        }
    return {"text": text}
