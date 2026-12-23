"""A running talk: the asyncio loops around `SessionState`, and its connection.

    browser ──PCM──► pcm ──transcribe_loop──► Whisper ──► segments
                                                   new_text │
                                    judge_loop ◄────────────┘ ──► Judge ──► status
    every message to the browser goes through `send()`, typed by `protocol`.

The browser may drop and come back (`attach`/`detach`); the talk keeps going for
`settings.resume_grace_s` without it.
"""

import asyncio
import logging
import time
from collections.abc import Callable

from fastapi import WebSocket

from .. import protocol as p
from ..config import CATCHUP_CHUNK_S, MAX_CHUNK_S, MIN_CHUNK_S, RANK, SR, settings
from ..services.judge import Judge
from ..services.ollama import Ollama
from ..services.stt import SttClient, SttUnavailable, whisper_prompt
from ..storage import Reports
from .audio import PcmBuffer
from .model import SessionState

log = logging.getLogger("talkcheck")


class LiveSession(SessionState):
    def __init__(
        self,
        cfg: dict,
        *,
        stt: SttClient,
        judge: Judge,
        ollama: Ollama,
        reports: Reports,
        on_saved: Callable[[str], None],
    ):
        super().__init__(cfg)
        self.stt, self.judge, self.ollama, self.reports, self.on_saved = stt, judge, ollama, reports, on_saved
        if self.keep_audio:  # the WAV comes from a file on disk; RAM only holds what is not transcribed yet
            self.pcm = PcmBuffer(reports.spool_path(self.id), keep=True)
        self.ws: WebSocket | None = None
        self.ready = False  # audio welcome
        self.stopped = asyncio.Event()  # client said stop, or it stayed away too long
        self.final = False  # no more audio will come
        self.stt_done = False  # everything received is transcribed
        self.done = asyncio.Event()
        self.new_text = asyncio.Event()
        self.judged = asyncio.Event()
        self.report = None

    async def send(self, msg: p.Model):
        ws = self.ws
        if ws is None:
            return
        try:
            await ws.send_text(msg.model_dump_json())
        except Exception:
            pass

    def transcript_msg(self, stt_s=0.0, chunk_s=0.0):
        return p.Transcript(segments=self.segments[-6:], stt_s=stt_s, chunk_s=chunk_s, backlog_s=self.backlog_s)

    def status_msg(self, judge_s=0.0):
        return p.StatusMsg(points=self.point_list(), status=self.status, judge_s=judge_s)

    # -- the speaker's own changes (from the browser)
    async def control(self, msg: p.Override | p.SetPoints):
        if isinstance(msg, p.Override):
            if not self.override(msg.key, msg.status, self.now_s):
                return
            if msg.status is None and self.segments:
                self.new_text.set()  # judge it again now
        else:
            if not self.set_points([(e.key, e.text) for e in msg.points], self.now_s):
                return await self.send(p.ErrorMsg.of("no_points"))
            if self.segments:
                self.new_text.set()  # new or changed points: judge the recent text for them now
        await self.send(self.status_msg())

    # -- connection
    async def attach(self, ws):
        old, self.ws = self.ws, ws
        if old is not None:  # half-open old connection: make sure it stops feeding
            try:
                await old.close()
            except Exception:
                pass

    def detach(self, ws):
        if self.ws is ws:
            self.ws = None
            asyncio.create_task(self._grace())

    async def _grace(self):
        """Keep the session open for a while; the browser keeps recording and resumes."""
        t0 = time.time()
        while time.time() - t0 < settings.resume_grace_s:
            await asyncio.sleep(1)
            if self.ws is not None or self.done.is_set():
                return
        self.stopped.set()

    def feed(self, data: bytes):
        if not self.final:
            self.pcm.extend(data)

    async def keepalive(self):
        """Lets the browser notice a dead connection quickly; also acknowledges received audio
        and says whether speech recognition is available."""
        while not self.done.is_set():
            await self.send(
                p.Tick(
                    received=self.received, stt=self.stt.state, stt_message=self.stt.message, backlog_s=self.backlog_s
                )
            )
            await asyncio.sleep(2)

    async def _warm_judge(self):
        """Load the judge model now so the first tick is not delayed by a cold load."""
        try:
            await self.ollama.warm()
        except Exception as e:
            await self.send(p.ErrorMsg.of("judge_unreachable", e))

    # -- transcription
    async def transcribe_loop(self):
        while True:
            glossary = "; ".join(self.bullets)[:300]  # points may change during the talk
            # after a reconnect or for an upload there is a backlog: let the judge keep up
            while self._judge_behind() and not self.done.is_set():
                self.judged.clear()
                try:
                    await asyncio.wait_for(self.judged.wait(), timeout=5)
                except TimeoutError:
                    pass
            total = self.received
            pending = (total - self.committed) / SR
            if self.final:
                if pending < 0.3:
                    break
            elif pending < MIN_CHUNK_S:
                await asyncio.sleep(0.5)
                continue
            if pending > CATCHUP_CHUNK_S:
                cut = self._cut_point(self.committed + int(CATCHUP_CHUNK_S * SR))
            elif self.final or pending >= MAX_CHUNK_S + 1.5:
                cut = total
            else:
                cut = self._cut_point(total)
            audio = self.audio(cut)
            prompt = whisper_prompt(glossary, [s["text"] for s in self.segments[-3:]])
            if not self.stt.ready:  # GPU full or service away: keep the audio, try again shortly
                await asyncio.sleep(1)
                continue
            t0 = time.time()
            try:
                segs = await self.stt.transcribe(audio, self.language, prompt)
            except SttUnavailable:  # the banner shows why; the same piece is tried again
                await asyncio.sleep(1)
                continue
            except Exception as e:  # e.g. a server error: retry the same piece
                await self.send(p.ErrorMsg.of("stt_failed", e))
                await asyncio.sleep(5)
                continue
            self.add_segments(cut, segs)
            await self.send(self.transcript_msg(round(time.time() - t0, 2), round(len(audio) / SR, 1)))
            if segs:
                self.new_text.set()
            if not self.final and (self.received - self.committed) / SR < MIN_CHUNK_S:
                await asyncio.sleep(0.5)

    # -- judging
    async def judge_once(self):
        if self.segments:
            self.judged_upto = self.segments[-1]["end"]
        calls = self.judge_calls()
        if not calls:
            return
        dt = 0.0
        for open_, window, text, cutoff in calls:
            t0 = time.time()
            try:
                res = await self.judge.judge(open_, text)
            except Exception as e:
                await self.send(p.ErrorMsg.of("judge_failed", e))
                return
            dt = round(time.time() - t0, 2)
            now = self.now_s
            self.judge_runs.append({"at": round(now, 1), "judge_s": dt, "open": len(open_)})
            await self._apply(res, open_, window, text, cutoff, now)
        await self.send(self.status_msg(dt))

    async def _apply(self, res, open_, window, text, cutoff, now):
        """Move points forward after one judge answer."""
        for k, st, q, i in self.candidates(res, text, window, asked=open_, cutoff=cutoff):
            if settings.verify and st == "explained":
                # the sentence the quote came from, plus its neighbours, as context
                context = " ".join(x["text"] for x in window[max(0, i - 1) : i + 2])
                try:
                    ok = await self.judge.verify(open_[k], context)
                except Exception:
                    ok = False
                if not ok:
                    st = "mentioned"
                    if k not in self.status or RANK[st] <= RANK[self.status[k]["status"]]:
                        continue
            self.advance(k, st, q, now, window[i]["end"])

    async def judge_loop(self):
        while not self.stt_done or self.new_text.is_set():
            try:
                await asyncio.wait_for(self.new_text.wait(), timeout=1)
            except TimeoutError:
                continue
            self.new_text.clear()
            try:
                await self.judge_once()
            finally:
                self.judged.set()

    # -- lifecycle
    async def run(self):
        tasks = [asyncio.create_task(self.keepalive())]
        try:
            # Audio is welcome at once. Whisper is normally loaded already; if the GPU is
            # full, the session records and the backlog is transcribed once it loads.
            warm = asyncio.create_task(self._warm_judge())
            tasks.append(warm)
            self.ready = True
            await self.send(
                p.Ready(
                    bullets=self.bullets,
                    points=self.point_list(),
                    session_id=self.id,
                    stt=self.stt.state,
                    stt_message=self.stt.message,
                )
            )
            stt = asyncio.create_task(self.transcribe_loop())
            jdg = asyncio.create_task(self.judge_loop())
            tasks += [stt, jdg]
            await self.stopped.wait()
            self.final = True
            await stt
            self.stt_done = True
            self.new_text.set()
            await jdg
            warm.cancel()
            if not self.pcm:  # never got any audio: nothing worth keeping
                return await self.send(p.Done(report=None))
            self.report = self.save()
            await self.send(p.Done(report=p.Report.model_validate(self.report)))
            if self.segments:
                self.on_saved(self.id)
        finally:
            # also after an error: no loop may outlive the talk and keep its state alive
            self.done.set()
            for t in tasks:
                t.cancel()
            self.pcm.discard()  # the spool file, unless save() made it the WAV

    def save(self):
        if self.keep_audio and self.pcm:
            spool = self.pcm.close()
            if spool is not None:
                self.reports.write_audio_file(self.id, spool)
            else:  # no spool file (tests): everything is in RAM
                self.reports.write_audio(self.id, bytes(self.pcm.ram))
        report = self.to_report()
        report["whisper_model"] = self.stt.model or report["whisper_model"]  # the service knows best
        self.reports.write(report)
        return report


class LiveSessions(dict[str, LiveSession]):
    """Session id -> LiveSession, from start until saved."""

    def talk_running(self) -> bool:
        """A talk someone is watching: summaries wait for it. One whose browser left (a
        reload, a closed tab) waits up to `resume_grace_s` for a resume that may never come;
        it must not hold every summary that long. If it resumes, the summary yields again.
        After Stop a talk still counts until its last check is done: Ollama answers one request
        at a time, and an earlier talk's summary would get in before that check."""
        return any(not s.done.is_set() and (s.final or s.ws is not None) for s in self.values())

    def talks_running(self) -> int:
        return sum(not s.final for s in self.values())

    def start(self, s: LiveSession):
        self[s.id] = s
        asyncio.create_task(self._run(s))

    async def _run(self, s: LiveSession):
        try:
            await s.run()
        except Exception:
            log.exception("session %s failed", s.id)
        finally:
            self.pop(s.id, None)
