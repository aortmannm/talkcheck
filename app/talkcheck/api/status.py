from typing import Annotated

from fastapi import APIRouter, Depends

from .. import protocol as p
from ..config import settings
from ..services import Services
from . import get_services

router = APIRouter(prefix="/api", tags=["status"])
Svc = Annotated[Services, Depends(get_services)]


@router.get("/health", response_model=p.Health)
def health():
    """Liveness only: the server answers. A busy GPU is not a reason to restart it."""
    return p.Health()


@router.get("/status", response_model=p.ServerStatus)
async def server_status(svc: Svc):
    """For the start page's status light: can a talk be checked right now?"""
    return p.ServerStatus(
        stt=svc.stt.state,
        stt_message=svc.stt.message,
        judge=(judge := await svc.ollama.model_state()),
        judge_message=svc.ollama.pull_message() if judge == "pulling" else "",
        judge_model=settings.judge_model,
        talks_running=svc.live.talks_running(),
    )
