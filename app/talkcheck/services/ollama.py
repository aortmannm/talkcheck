"""The few Ollama calls talkcheck makes. Judge and summaries build on this."""

import asyncio
import json
import logging

import httpx

from ..config import settings

KEEP_ALIVE = "30m"
log = logging.getLogger("talkcheck")


class Ollama:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        # while the judge model is being downloaded: {"done": bytes, "total": bytes}
        self.pulling: dict | None = None

    async def chat_json(self, prompt: str, schema: dict, timeout: float = 120) -> dict:  # noqa: ASYNC109 - an HTTP timeout
        """One non-streaming answer constrained to a JSON schema, temperature 0."""
        r = await self.client.post(
            f"{settings.ollama_url}/api/chat",
            timeout=timeout,
            json={
                "model": settings.judge_model,
                "think": False,
                "stream": False,
                "format": schema,
                "keep_alive": KEEP_ALIVE,
                "options": {"temperature": 0},
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"])

    async def stream(self, prompt: str, on_text=None, temperature: float = 0.3) -> str:
        """Free text, streamed; `on_text(text_so_far)` after every piece."""
        out = []
        async with self.client.stream(
            "POST",
            f"{settings.ollama_url}/api/chat",
            timeout=600,
            json={
                "model": settings.judge_model,
                "think": False,
                "stream": True,
                "keep_alive": KEEP_ALIVE,
                "options": {"temperature": temperature},
                "messages": [{"role": "user", "content": prompt}],
            },
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                m = json.loads(line)
                out.append(m.get("message", {}).get("content", ""))
                if on_text:
                    on_text("".join(out))
                if m.get("done"):
                    break
        return "".join(out).strip()

    async def warm(self):
        """Load the model now so the first answer is not delayed by a cold load."""
        await self.client.post(
            f"{settings.ollama_url}/api/generate",
            timeout=300,
            json={"model": settings.judge_model, "prompt": "", "keep_alive": KEEP_ALIVE},
        )

    async def has_model(self) -> bool:
        r = await self.client.get(f"{settings.ollama_url}/api/tags", timeout=5)
        r.raise_for_status()
        m = settings.judge_model
        names = {x.get(k) for x in r.json().get("models", []) for k in ("name", "model")}
        return m in names or (":" not in m and f"{m}:latest" in names)

    async def pull(self):
        """Download the judge model, with progress in `self.pulling`."""
        self.pulling = {"done": 0, "total": 0}
        try:
            async with self.client.stream(
                "POST", f"{settings.ollama_url}/api/pull", timeout=None, json={"model": settings.judge_model}
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    if msg.get("error"):
                        raise RuntimeError(msg["error"])
                    if msg.get("total"):
                        self.pulling = {"done": msg.get("completed", 0), "total": msg["total"]}
        finally:
            self.pulling = None

    async def ensure_model(self, every_s: float = 30):
        """At start: if Ollama does not have the judge model, download it (settings.judge_auto_pull).
        Retries while Ollama is not reachable yet (it may start after the app)."""
        while True:
            try:
                if await self.has_model():
                    return
                log.info("judge model %s missing: pulling it", settings.judge_model)
                await self.pull()
                return
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("judge model check/pull failed, retrying: %s", e)
            await asyncio.sleep(every_s)

    def pull_message(self) -> str:
        """Download progress, e.g. "42 %" (empty before Ollama knows the size)."""
        p = self.pulling or {}
        return f"{100 * p['done'] // p['total']} %" if p.get("total") else ""

    async def model_state(self) -> str:
        """ready (loaded), cold (loads on first use, takes a few seconds), pulling (being
        downloaded) or unreachable."""
        if self.pulling is not None:
            return "pulling"
        try:
            r = await self.client.get(f"{settings.ollama_url}/api/ps", timeout=3)
            m = settings.judge_model
            loaded = any(x.get("name") == m or x.get("model") == m for x in r.json().get("models", []))
            return "ready" if loaded else "cold"
        except Exception:
            return "unreachable"
