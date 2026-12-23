"""Every message between browser and server, as Pydantic models.

This file is the contract. `tools/export_schema.py` turns it (plus the REST routes) into
`protocol/openapi.json`, and the frontend's TypeScript types are generated from that, so a
change here that the frontend does not follow fails its type check.

WebSocket /ws
  browser → server: one `StartConfig` or `Resume` (text), then binary Int16 LE mono PCM at
                    16 kHz, then `Stop`.
  server → browser: `ServerMessage` (text JSON), see the union below.
"""

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from .i18n import text

PointStatusName = Literal["not_addressed", "announced_for_later", "mentioned", "explained"]
SummaryState = Literal["none", "pending", "running", "done", "cancelled", "error"]
MAX_ANSWER_CHARS = 5000
MAX_NAME_CHARS = 100
AnswerText = Annotated[str, Field(max_length=MAX_ANSWER_CHARS)]


class Model(BaseModel):
    # Fields with defaults are always present in what the server sends: required in the schema.
    model_config = ConfigDict(extra="ignore", json_schema_serialization_defaults_required=True)


# ---------------------------------------------------------------- shared parts
class PointStatus(Model):
    status: PointStatusName = "not_addressed"
    quote: str = ""
    at: float | None = Field(None, description="audio time (s) when the status was reached")
    lag: float | None = Field(None, description="seconds between the matching sentence and the tick")
    manual: bool = Field(False, description="set by the speaker; the judge leaves it alone")


class Point(Model):
    """A talking point during a talk. `key` stays the same when points are added, edited or
    removed, so its status does not move to another point."""

    key: str
    text: str


class Segment(Model):
    start: float
    end: float
    text: str


class JudgeRun(Model):
    at: float
    judge_s: float
    open: int


class Report(Model):
    """A finished session: data/sessions/<id>.json, plus `has_audio`."""

    id: str
    started: str = Field(description="UTC, YYYY-MM-DD_HH-MM-SS")
    name: str = Field("", description="given by the user after the talk; empty: none")
    mode: str = "mic"
    bullets: list[str] = []
    language: str | None = None
    audio_s: float = 0
    status: dict[str, PointStatus] = {}
    answers: dict[str, str] = Field({}, description="typed by the speaker, by point key; only points with one")
    segments: list[Segment] = []
    judge_runs: list[JudgeRun] = []
    reconnects: list[float] = []
    whisper_model: str | None = None
    judge_model: str | None = None
    summary: str | None = None
    summary_state: SummaryState = "none"
    has_audio: bool = False


# ---------------------------------------------------------------- browser → server
class StartConfig(Model):
    """First message of a new talk. Has no `type` field."""

    bullets: list[str]
    language: str | None = Field(None, description="de, en, … ; auto or empty = detect")
    keep_audio: bool = True
    mode: str = Field("mic", description="mic, file, upload (re-sent from the browser's copy), replay")
    answers: dict[str, AnswerText] = Field(
        {}, description="already typed (re-sent from the browser's copy): b0, b1, … in the order of `bullets`"
    )


class Resume(Model):
    type: Literal["resume"]
    session_id: str


class Stop(Model):
    type: Literal["stop"]


class Override(Model):
    """The speaker sets a point's status by hand. It sticks: the judge never changes it.
    `status: null` gives the point back to the judge (it keeps its current status).
    `not_addressed` (an untick) also gives it back, starting over: the judge ticks it again
    only from what is said after the untick."""

    type: Literal["override"]
    key: str
    status: PointStatusName | None


class PointEdit(Model):
    key: str | None = Field(None, description="an existing point's key; null for a new point")
    text: str


class SetPoints(Model):
    """The whole list of points, in order, while a talk runs. Points left out are removed;
    a point whose text changed starts over, also one set by hand, and is judged only on
    speech after the edit."""

    type: Literal["points"]
    points: list[PointEdit]


class Answer(Model):
    """The answer the speaker typed for a point so far, whole; empty removes it. The server does
    not reply: the browser is the only one who writes answers. It ticks the point itself, with
    an `Override`, when an answer is begun."""

    type: Literal["answer"]
    key: str
    text: AnswerText


# ---------------------------------------------------------------- server → browser
class SessionMsg(Model):
    type: Literal["session"] = "session"
    session_id: str


class Ready(Model):
    """Audio is welcome. Sent at once, even while Whisper is not ready (`stt`)."""

    type: Literal["ready"] = "ready"
    bullets: list[str]
    points: list[Point]
    session_id: str
    stt: str
    stt_message: str


class Resumed(Model):
    type: Literal["resumed"] = "resumed"
    session_id: str
    received: int = Field(description="samples the server has; the browser resends from here")
    ready: bool


class Transcript(Model):
    type: Literal["transcript"] = "transcript"
    segments: list[Segment] = Field(description="the newest segments (up to 6)")
    stt_s: float
    chunk_s: float
    backlog_s: float


class StatusMsg(Model):
    type: Literal["status"] = "status"
    points: list[Point] = Field(description="the current points, in order")
    status: dict[str, PointStatus] = Field(description="by point key")
    judge_s: float


class Tick(Model):
    """Every 2 s: keepalive, acknowledgement and speech-recognition state."""

    type: Literal["tick"] = "tick"
    received: int
    stt: str
    stt_message: str
    backlog_s: float


ErrorCode = Literal[
    "unknown_session", "invalid_message", "no_points", "judge_unreachable", "stt_failed", "judge_failed"
]


class ErrorMsg(Model):
    """`message` is English for logs and other clients; the browser shows its own text for `code`."""

    type: Literal["error"] = "error"
    message: str
    code: ErrorCode | None = None

    @classmethod
    def of(cls, code: ErrorCode, detail: object = "") -> "ErrorMsg":
        """The error with its English text from locales/en.json (`errors.ws.<code>`), plus a detail for logs."""
        message = text(f"errors.ws.{code}")
        return cls(code=code, message=f"{message} ({detail})" if detail else message)


class Done(Model):
    """The talk is saved. `report` is null if no audio ever arrived."""

    type: Literal["done"] = "done"
    report: Report | None


ServerMessage = Annotated[
    SessionMsg | Ready | Resumed | Transcript | StatusMsg | Tick | ErrorMsg | Done,
    Field(discriminator="type"),
]
ClientControl = Annotated[Resume | Stop | Override | SetPoints | Answer, Field(discriminator="type")]
CLIENT_CONTROL = TypeAdapter(ClientControl)
SERVER_MESSAGE = TypeAdapter(ServerMessage)


# ---------------------------------------------------------------- REST
ApiErrorCode = Literal["not_found", "no_audio", "nothing_said", "list_not_found", "list_exists", "too_many_lists"]


class ApiErrorBody(Model):
    """What a REST route answers when it fails on purpose; the browser shows its own text for `code`."""

    detail: str = Field(description="English, from locales/en.json")
    code: ApiErrorCode


class Health(Model):
    ok: bool = True


class ServerStatus(Model):
    stt: str = Field(description="connecting, ready, loading, gpu_full, error, unreachable")
    stt_message: str
    judge: Literal["ready", "cold", "pulling", "unreachable"]
    judge_message: str = Field("", description="e.g. download progress while pulling")
    judge_model: str
    talks_running: int


class SearchHit(Model):
    """An excerpt around a match; the browser marks the words itself."""

    where: Literal["point", "answer", "transcript", "summary"]
    text: str
    at: float | None = Field(None, description="transcript: start of the segment, in seconds")


class SessionRow(Model):
    id: str
    started: str = Field(description="UTC, YYYY-MM-DD_HH-MM-SS")
    name: str
    mode: str
    language: str | None
    audio_s: float
    n_points: int
    n_explained: int
    has_audio: bool
    summary_state: str
    hits: list[SearchHit] = Field([], description="with a query: the best excerpts")
    more_hits: int = Field(0, description="matches beyond the excerpts")


class SessionList(Model):
    sessions: list[SessionRow]


class KeepRequest(Model):
    audio: bool = True


class NameRequest(Model):
    name: str = Field(max_length=MAX_NAME_CHARS, description="empty removes it")


class AnswerRequest(Model):
    text: AnswerText = Field(description="the whole answer; empty removes it")


class KeepResult(Model):
    ok: bool
    has_audio: bool


class Ok(Model):
    ok: bool


class SummaryStatus(Model):
    state: SummaryState
    stage: str | None = Field(None, description="what the summary is doing, in English (see `step`)")
    step: Literal["waiting", "paused", "notes", "writing"] | None = Field(
        None, description="`stage` as a code the browser translates; `notes` comes with `part` of `parts`"
    )
    part: int | None = None
    parts: int | None = None
    partial: str | None = None
    summary: str | None = None


# ---------------------------------------------------------------- saved point lists
MAX_LISTS = 100
MAX_LIST_POINTS = 200


class SavedListIn(Model):
    """A point list as the browser sends it. Cleaned like an imported file: names and points
    trimmed (whitespace collapsed), empty points dropped, the target a positive number of minutes."""

    name: str = Field(max_length=200, description="trimmed and cut to 60 characters")
    points: list[str] = Field(max_length=MAX_LIST_POINTS)
    target_min: float | None = Field(None, description="planned length of the talk in minutes")

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())[:60]
        if not v:
            raise ValueError("empty name")
        return v

    @field_validator("points")
    @classmethod
    def _points(cls, v: list[str]) -> list[str]:
        pts = [" ".join(p.split())[:1000] for p in v]
        pts = [p for p in pts if p]
        if not pts:
            raise ValueError("no points")
        return pts

    @field_validator("target_min")
    @classmethod
    def _target(cls, v: float | None) -> float | None:
        if v is None or not math.isfinite(v) or v <= 0:
            return None
        return min(600.0, round(v, 1))


class SavedList(SavedListIn):
    id: str
    updated: str = Field(description="ISO time of the last change, UTC")


class SavedLists(Model):
    """Every saved list on this server, newest first."""

    lists: list[SavedList]


class ListsImport(Model):
    """Several lists at once: a file import, or the lists an older version kept in the browser.

    The imported lists go first. A list that is already there with the same name and points is
    skipped. Another one with the same name is replaced (`replace`) or kept under a new name like
    "Name (2)" (`rename`, for moving browser lists to the server without losing either)."""

    lists: list[SavedListIn] = Field(max_length=MAX_LISTS)
    on_conflict: Literal["replace", "rename"] = "replace"


class ListsImported(SavedLists):
    added: int = Field(description="lists that were new or changed")


# Everything that is not a REST route but belongs in the generated types.
CLIENT_MODELS = [
    StartConfig,
    Resume,
    Stop,
    Override,
    SetPoints,
    Answer,
]  # what the browser sends: defaults may be left out
SERVER_MODELS = [SessionMsg, Ready, Resumed, Transcript, StatusMsg, Tick, ErrorMsg, Done, ApiErrorBody]
