"""Everything the routers need, created once per app in `talkcheck.main.create_app`."""

from dataclasses import dataclass

import httpx

from ..sessions.live import LiveSessions
from ..storage import Reports, SavedLists
from .judge import Judge
from .ollama import Ollama
from .stt import SttClient
from .summaries import Summaries


@dataclass
class Services:
    http: httpx.AsyncClient
    stt: SttClient
    ollama: Ollama
    judge: Judge
    reports: Reports
    live: LiveSessions
    summaries: Summaries
    lists: SavedLists
