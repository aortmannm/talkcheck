"""Automatic summary after a talk, written in the background by the judge's Ollama model.

Ollama runs one request at a time, so a summary always yields to a live talk: it waits
while one runs and restarts the current step if one starts mid-way.
"""

import asyncio
from collections.abc import Callable

from .. import i18n
from ..config import settings
from ..storage import Reports
from .ollama import Ollama

LANG_NAME = {"de": "German", "en": "English"}


# ---------------------------------------------------------------- pure helpers
def summary_prompt(r, material, from_notes):
    lang = LANG_NAME.get(r.get("language") or "", "the language of the transcript")
    label = {
        "not_addressed": "not covered",
        "announced_for_later": "only announced for later",
        "mentioned": "only mentioned",
        "explained": "covered",
    }
    answers = r.get("answers") or {}

    def line(i, bullet):
        typed = " ".join(answers.get(f"b{i}", "").split())
        noted = f"\n  Answer typed by the speaker: {typed}" if typed else ""
        return f"- {bullet} (automatic check: {label[r['status'][f'b{i}']['status']]}){noted}"

    points = "\n".join(line(i, b) for i, b in enumerate(r.get("bullets", [])))
    use_answers = (
        "Some points have an answer the speaker typed by hand: it is reliable, also where the text below "
        "differs or does not have it. Such a point is covered; give its answer in its line.\n"
        if answers
        else ""
    )
    what = (
        "notes taken while listening to a talk"
        if from_notes
        else "the transcript of a talk (speech-to-text, may contain recognition errors)"
    )
    return (
        f"Below are {what} and the speaker's planned talking points with the result of an "
        f"automatic check. Write in {lang}, in Markdown, with exactly these sections:\n"
        "## Summary\n3-6 sentences on what the speaker actually said.\n"
        "## Talking points\nExactly one line per listed point, in the given order, and no other points: "
        "covered well, only touched, or missing, with a short reason.\n"
        "## Suggestions\nUp to 3 concrete suggestions for the next time.\n"
        f"{use_answers}"
        "Only use what is in the text; do not invent content.\n\n"
        f"Talking points:\n{points}\n\n{'Notes' if from_notes else 'Transcript'}:\n{material}"
    )


def notes_prompt(part, i, n):
    return (
        f"This is part {i} of {n} of a talk transcript (speech-to-text, may contain errors). "
        "Write compact notes of what the speaker says in this part: facts, numbers, decisions, "
        "announcements. Use the language of the transcript. No introduction.\n\n" + part
    )


def split_transcript(r):
    parts, cur = [], ""
    for s in r.get("segments", []):
        if cur and len(cur) + len(s["text"]) > settings.summary_chunk_chars:
            parts.append(cur)
            cur = ""
        cur += s["text"] + " "
    return parts + [cur] if cur.strip() else parts


# ---------------------------------------------------------------- service
class Summaries:
    def __init__(self, reports: Reports, ollama: Ollama, talk_running: Callable[[], bool]):
        self.reports = reports
        self.ollama = ollama
        self.talk_running = talk_running
        self.running: dict[str, dict] = {}  # session id -> {"task", "stage", "partial"}

    def progress(self, sid):
        """{"stage", "step", "part", "parts", "partial"} while a summary is being written, else None."""
        info = self.running.get(sid)
        if not info:
            return None
        return {k: info[k] for k in ("stage", "step", "part", "parts", "partial")}

    def _set(self, sid, state, text=None):
        r = self.reports.load(sid)
        if r:  # None if the session was deleted meanwhile
            r["summary_state"], r["summary"] = state, text
            self.reports.write(r)

    async def _yielding(self, prompt, info):
        """Stream one answer, but never while a talk runs (see module docstring)."""
        before = {k: info[k] for k in ("stage", "step")}

        def on_text(t):
            info["partial"] = t

        while True:
            while self.talk_running():
                info.update(stage=i18n.text("summary.step.paused"), step="paused", partial="")
                await asyncio.sleep(1)
            info.update(before, partial="")
            job = asyncio.create_task(self.ollama.stream(prompt, on_text))
            try:
                while not job.done() and not self.talk_running():
                    await asyncio.wait({job}, timeout=0.5)
                if job.done():
                    return job.result()
            finally:
                job.cancel()  # no-op if done; stops the request if we were cancelled or a talk started
            await asyncio.wait({job})

    async def _run(self, sid, info):
        try:
            r = self.reports.load(sid)
            parts = split_transcript(r) if r else []
            if not parts:
                return self._set(sid, "none")
            if len(parts) > 1:
                notes = []
                for i, p in enumerate(parts, 1):
                    info.update(
                        stage=i18n.text("summary.step.notes", part=i, parts=len(parts)),
                        step="notes",
                        part=i,
                        parts=len(parts),
                    )
                    notes.append(await self._yielding(notes_prompt(p, i, len(parts)), info))
                material = "\n\n".join(notes)
            else:
                material = parts[0]
            info.update(stage=i18n.text("summary.step.writing"), step="writing", part=None, parts=None)
            r = self.reports.load(sid) or r  # answers may have been typed since
            text = await self._yielding(summary_prompt(r, material, len(parts) > 1), info)
            self._set(sid, "done", text)
        except asyncio.CancelledError:
            self._set(sid, "cancelled")
        except Exception as e:
            self._set(sid, "error", f"{type(e).__name__}: {e}")
        finally:
            self.running.pop(sid, None)

    def cancel(self, sid):
        info = self.running.get(sid)
        if info:
            info["task"].cancel()
        return bool(info)

    def start(self, sid):
        self.cancel(sid)
        self._set(sid, "running")
        info = {
            "stage": i18n.text("summary.step.waiting"),
            "step": "waiting",
            "part": None,
            "parts": None,
            "partial": "",
        }
        info["task"] = asyncio.create_task(self._run(sid, info))
        self.running[sid] = info

    def cancel_all(self):
        for info in list(self.running.values()):
            info["task"].cancel()
