"""History: finished sessions, their audio and summaries."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from .. import protocol as p
from ..services import Services
from ..sessions.model import answer_report
from . import ApiProblem, get_services, report_or_404

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
Svc = Annotated[Services, Depends(get_services)]


@router.get("", response_model=p.SessionList)
def list_sessions(svc: Svc, q: Annotated[str, Query(max_length=200)] = ""):
    return {"sessions": svc.reports.list(q)}


@router.get("/{sid}", response_model=p.Report)
def get_session(svc: Svc, sid: str):
    return report_or_404(svc, sid)


@router.get("/{sid}/audio", response_class=FileResponse, responses={200: {"content": {"audio/wav": {}}}})
def get_audio(svc: Svc, sid: str):
    report_or_404(svc, sid)
    path = svc.reports.wav_path(sid)
    if not path.exists():
        raise ApiProblem(404, "no_audio")
    return FileResponse(path, media_type="audio/wav", filename=f"talkcheck_{sid}.wav")


@router.post("/{sid}/keep", response_model=p.KeepResult)
async def keep_session(svc: Svc, sid: str, body: p.KeepRequest):  # on the loop: no race with the summary task
    """After a talk the user decides: keep audio and text, or text only."""
    r = report_or_404(svc, sid)
    if not body.audio:
        svc.reports.delete_audio(sid)
    svc.reports.write(r)
    return {"ok": True, "has_audio": svc.reports.wav_path(sid).exists()}


@router.put("/{sid}/name", response_model=p.Report)
async def put_name(svc: Svc, sid: str, body: p.NameRequest):  # on the loop, like keep
    r = report_or_404(svc, sid)
    r["name"] = " ".join(body.name.split())
    svc.reports.write(r)
    return r


@router.put("/{sid}/answers/{key}", response_model=p.Report)
async def put_answer(svc: Svc, sid: str, key: str, body: p.AnswerRequest):  # on the loop, like keep
    """An answer typed or changed after the talk."""
    r = report_or_404(svc, sid)
    if not answer_report(r, key, body.text):
        raise ApiProblem(404, "not_found")
    svc.reports.write(r)
    return r


@router.delete("/{sid}", response_model=p.Ok)
async def delete_session(svc: Svc, sid: str):
    # async: on the event loop, like the summary task. Cancelling it from a worker thread was
    # not thread-safe, and its "cancelled" write could land after the delete and bring the
    # session back. Here the task only sees the cancel after the files are gone.
    report_or_404(svc, sid)
    svc.summaries.cancel(sid)
    svc.reports.delete(sid)
    return {"ok": True}


@router.get("/{sid}/summary", response_model=p.SummaryStatus)
def summary_status(svc: Svc, sid: str):
    r = report_or_404(svc, sid)
    progress = svc.summaries.progress(sid)
    if progress:
        return {"state": "running", **progress}
    return {"state": r["summary_state"], "summary": r["summary"]}


@router.post("/{sid}/summary", response_model=p.Ok)
async def summary_start(svc: Svc, sid: str):  # async: starts a task on the event loop
    r = report_or_404(svc, sid)
    if not r.get("segments"):
        raise ApiProblem(400, "nothing_said")
    svc.summaries.start(sid)
    return {"ok": True}


@router.post("/{sid}/summary/cancel", response_model=p.Ok)
def summary_cancel(svc: Svc, sid: str):
    report_or_404(svc, sid)
    return {"ok": svc.summaries.cancel(sid)}
