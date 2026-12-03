"""talkcheck - live check of presentation talking points.

The browser streams 16 kHz mono PCM over a WebSocket. The server has no AI models of its
own: it sends the audio to a Whisper service (OpenAI transcription API, see stt/) and asks
an Ollama model which points are covered. A session survives short connection drops: the
browser buffers audio and resumes. Finished sessions are JSON (+ WAV) files in
data/sessions/, indexed in SQLite, and get an automatic summary from the same model.

This module only wires the parts together; see ARCHITECTURE.md for the map.
Run with: uvicorn talkcheck.main:app
"""

import asyncio
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from .api import ApiProblem, lists, problem_response, sessions, status, web, ws
from .config import settings
from .protocol import MAX_LISTS
from .services import Services
from .services.judge import OllamaJudge
from .services.ollama import Ollama
from .services.stt import SttClient
from .services.summaries import Summaries
from .sessions.live import LiveSessions
from .storage import Reports, SavedLists


def create_services() -> Services:
    http = httpx.AsyncClient()  # shared; opened here, closed in the lifespan
    ollama = Ollama(http)
    reports = Reports(settings.sessions_dir, settings.db_path)
    live = LiveSessions()
    stt = SttClient()
    stt.client = http
    return Services(
        http=http,
        stt=stt,
        ollama=ollama,
        judge=OllamaJudge(ollama),
        reports=reports,
        live=live,
        summaries=Summaries(reports, ollama, live.talk_running),
        lists=SavedLists(settings.lists_path, MAX_LISTS),
    )


def create_app(services: Services | None = None) -> FastAPI:
    services = services or create_services()

    @asynccontextmanager
    async def lifespan(_app):
        watcher = asyncio.create_task(services.stt.watch())
        pull = asyncio.create_task(services.ollama.ensure_model()) if settings.judge_auto_pull else None
        yield
        watcher.cancel()
        if pull:
            pull.cancel()
        services.summaries.cancel_all()
        await services.http.aclose()

    app = FastAPI(title="talkcheck", lifespan=lifespan)
    app.state.services = services
    app.add_exception_handler(ApiProblem, problem_response)
    app.include_router(status.router)
    app.include_router(sessions.router)
    app.include_router(lists.router)
    app.include_router(ws.router)
    web.mount(app)  # last: pages and static files
    return app


app = create_app()
services: Services = app.state.services
