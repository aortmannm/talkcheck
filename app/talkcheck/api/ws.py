"""WebSocket /ws: one talk per connection, resumable after a drop. Messages: `protocol`."""

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from .. import protocol as p
from ..sessions.live import LiveSession

router = APIRouter()


async def _send_and_close(ws: WebSocket, msg: p.Model):
    await ws.send_text(msg.model_dump_json())
    await ws.close()


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    """First text message: a new session's `StartConfig`, or a `Resume`."""
    svc = ws.app.state.services
    await ws.accept()
    try:
        first = json.loads(await ws.receive_text())
    except (WebSocketDisconnect, ValueError):
        return
    if not isinstance(first, dict):
        return await _send_and_close(ws, p.ErrorMsg.of("invalid_message", "first message"))

    if first.get("type") == "resume":
        try:
            sid = p.Resume.model_validate(first).session_id
        except ValidationError:
            sid = ""
        s = svc.live.get(sid)
        if s is None:
            r = svc.reports.load(sid)
            if r:  # finished while the browser was away
                return await _send_and_close(ws, p.Done(report=p.Report.model_validate(r)))
            return await _send_and_close(ws, p.ErrorMsg.of("unknown_session"))
        await s.attach(ws)
        s.reconnects.append(round(s.audio_s, 1))
        await s.send(p.Resumed(session_id=s.id, received=s.received, ready=s.ready))
        if s.segments:
            await s.send(s.transcript_msg())
        await s.send(s.status_msg())
    else:
        try:
            cfg = p.StartConfig.model_validate(first)
        except ValidationError:
            return await _send_and_close(ws, p.ErrorMsg.of("invalid_message", "start message"))
        s = LiveSession(
            cfg.model_dump(),
            stt=svc.stt,
            judge=svc.judge,
            ollama=svc.ollama,
            reports=svc.reports,
            on_saved=svc.summaries.start,
        )
        if not s.bullets:
            return await _send_and_close(ws, p.ErrorMsg.of("no_points"))
        svc.live[s.id] = s
        await s.attach(ws)
        await s.send(p.SessionMsg(session_id=s.id))  # before "ready", which run() sends
        svc.live.start(s)

    try:
        while s.ws is ws:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if s.ws is not ws:  # replaced by a newer connection of the same browser
                break
            if msg.get("bytes"):
                s.feed(msg["bytes"])
            elif msg.get("text"):
                try:
                    ctl = p.CLIENT_CONTROL.validate_json(msg["text"])
                except ValidationError:
                    await s.send(p.ErrorMsg.of("invalid_message"))
                    continue
                if isinstance(ctl, p.Stop):
                    s.stopped.set()
                    await s.done.wait()  # run() sends "done" on this connection
                    break
                if isinstance(ctl, p.Answer) and not s.final:
                    s.answer(ctl.key, ctl.text)
                if isinstance(ctl, p.Override | p.SetPoints) and not s.final:
                    await s.control(ctl)
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    s.detach(ws)
    try:
        await ws.close()
    except Exception:
        pass
