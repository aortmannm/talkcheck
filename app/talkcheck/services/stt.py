"""Speech-to-text client: any server with the OpenAI transcription API.

The bundled talkcheck-stt (stt/server.py) adds GET /status (ready, loading, gpu_full, error)
and answers 503 while it cannot transcribe; a plain OpenAI-compatible server counts as ready
while it answers. Sessions record while it is not ready and catch up afterwards.
"""

import asyncio
import io
import re
import wave

import httpx
import numpy as np

from ..config import SR, settings


class SttUnavailable(Exception):
    pass


_ELLIPSIS = re.compile(r"\.{2,}|…")


def is_hallucination(text: str) -> bool:
    """Whisper output that is no speech: only dots/ellipses ("… … …", often on quiet audio)
    or one short phrase repeated over and over."""
    words = re.findall(r"\w+", text.lower())
    if not words:
        return True
    if len(words) >= 8:
        grams = [tuple(words[i : i + 3]) for i in range(len(words) - 2)]
        if len(set(words)) / len(words) < 0.3 or len(set(grams)) / len(grams) < 0.3:
            return True
    return False


def whisper_prompt(glossary: str, recent: list[str]) -> str:
    """The points as a glossary, then the last words heard. Ellipses are left out: Whisper
    imitates its prompt, and "… … …" in it made every later piece come back as dots."""
    prev = " ".join(_ELLIPSIS.sub(" ", t) for t in recent)
    prev = re.sub(r"\s+", " ", prev).strip()[-200:]
    return f"{glossary}. {prev}" if re.search(r"\w", prev) else glossary


class SttClient:
    def __init__(self):
        self.state, self.message = "connecting", "connecting to speech recognition"
        self.model = ""  # what the service says it runs (its /status); empty for a plain OpenAI server
        self.client: httpx.AsyncClient | None = None

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    def _headers(self):
        key = settings.whisper_api_key
        return {"Authorization": f"Bearer {key}"} if key else {}

    def _unreachable(self):
        self.state = "unreachable"
        self.message = f"speech recognition ({settings.whisper_base}) is not reachable."

    async def refresh(self):
        url = settings.whisper_base
        try:
            r = await self.client.get(f"{url}/status", headers=self._headers(), timeout=5)
            if r.status_code == 404:  # a plain OpenAI-compatible server
                r = await self.client.get(f"{url}/health", timeout=5)
                self.state, self.message = ("ready", "ready") if r.status_code < 500 else ("error", r.text[:200])
            else:
                s = r.json()
                self.state, self.message = s.get("state", "error"), s.get("message", "")
                self.model = s.get("model") or ""
        except (httpx.HTTPError, ValueError):
            self._unreachable()

    async def watch(self):
        """Follows the service's state for the status light and the talk banner."""
        while True:
            await self.refresh()
            await asyncio.sleep(2 if self.ready else 1)

    async def transcribe(self, audio, language, prompt):
        """[(start, end, text)] for 16 kHz float32 audio; raises SttUnavailable while the service cannot."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        data = {"model": settings.whisper_model, "response_format": "verbose_json", "temperature": "0"}
        if language:
            data["language"] = language
        if prompt:
            data["prompt"] = prompt
        try:
            r = await self.client.post(
                f"{settings.whisper_base}/v1/audio/transcriptions",
                files={"file": ("audio.wav", buf.getvalue(), "audio/wav")},
                data=data,
                headers=self._headers(),
                timeout=120,
            )
        except httpx.HTTPError as e:
            self._unreachable()
            raise SttUnavailable(self.message) from e
        if r.status_code == 503:
            err = (
                (r.json().get("error") or {})
                if r.headers.get("content-type", "").startswith("application/json")
                else {}
            )
            self.state, self.message = err.get("type", "error"), err.get("message", r.text[:200])
            raise SttUnavailable(self.message)
        r.raise_for_status()
        self.state, self.message = "ready", "ready"
        return [
            (s["start"], s["end"], s["text"].strip())
            for s in r.json().get("segments", [])
            if s.get("no_speech_prob", 0) < 0.6 and not is_hallucination(s["text"])
        ]
