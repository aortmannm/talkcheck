"""A talk's state and the rules on it. No I/O, no asyncio: easy to unit test.

New rules (a manual override that sticks, points edited during a talk, …) belong here,
as methods that change the state; `live.py` calls them and tells the browser.
"""

import re
import secrets
import time

import numpy as np

from ..config import CATCHUP_CHUNK_S, RANK, SR, settings
from ..services.judge import judge_candidates
from .audio import PcmBuffer


def _new_status():
    return {"status": "not_addressed", "quote": "", "at": None, "lag": None, "manual": False}


def answer_report(report: dict, key: str, text: str) -> bool:
    """An answer typed or changed after the talk. Beginning one ticks the point, like during
    the talk. Returns False if the report has no such point."""
    status = report["status"].get(key)
    if status is None:
        return False
    answers = report.setdefault("answers", {})
    text = text.strip()
    if text and not answers.get(key) and status["status"] != "explained":
        status.update(status="explained", at=None, lag=None, manual=True)
    if text:
        answers[key] = text
    else:
        answers.pop(key, None)
    return True


class SessionState:
    def __init__(self, cfg: dict):
        # key -> text, in order. Keys stay with their point when the list is edited live.
        self.points: dict[str, str] = {f"b{i}": b for i, b in enumerate(b.strip() for b in cfg["bullets"] if b.strip())}
        self._next_key = len(self.points)
        self.language = None if cfg.get("language") in (None, "", "auto") else cfg["language"]
        self.keep_audio = bool(cfg.get("keep_audio", True))
        self.mode = re.sub(r"\W", "", str(cfg.get("mode", "mic")))[:20] or "mic"
        self.pcm = PcmBuffer(keep=self.keep_audio)  # live.py gives it a spool file
        self.committed = 0  # samples already transcribed
        self.segments: list[dict] = []  # start, end, text (seconds of audio)
        self.status = {k: _new_status() for k in self.points}
        self.answers: dict[str, str] = {}  # key -> what the speaker typed
        for k, text in (cfg.get("answers") or {}).items():  # from the browser's copy of a lost talk
            if k in self.points and text.strip():
                self.answers[k] = text
                self.status[k].update(status="explained", manual=True)
        self.judged_upto = 0.0  # end of the newest segment the judge has seen
        # key -> audio time of a manual untick: the judge only uses speech after it for that point
        self.since: dict[str, float] = {}
        self.judge_runs: list[dict] = []
        self.reconnects: list[float] = []  # audio time of each resume
        self.started = time.strftime("%Y-%m-%d_%H-%M-%S", time.gmtime())  # UTC; the browser shows local time
        self.id = f"{self.started}_{self.mode}_{secrets.token_hex(2)}"

    @property
    def bullets(self) -> list[str]:
        return list(self.points.values())

    def point_list(self) -> list[dict]:
        return [{"key": k, "text": v} for k, v in self.points.items()]

    # -- the speaker's own changes
    def override(self, key, status, now):
        """The speaker sets `key` to `status` by hand (also backwards). It sticks: the judge
        skips the point from now on. `status=None` hands it back to the judge, which carries on
        from the current status. Returns False for an unknown key.

        An untick (`not_addressed`) is the exception: it hands the point back to the judge
        from scratch, so talking about it again ticks it again. The judge's window still holds
        the sentence that ticked it, so for this point it only sees speech after `now`."""
        cur = self.status.get(key)
        if cur is None:
            return False
        if status is None:
            cur["manual"] = False
            return True
        if status not in RANK:
            return False
        if status == "not_addressed":
            self.status[key] = _new_status()
            self.since[key] = round(now, 2)
            return True
        self.since.pop(key, None)
        cur.update(status=status, at=round(now, 1), lag=None, manual=True)
        return True

    def answer(self, key, text):
        """What the speaker typed for `key` so far; empty removes it. The answer stays when the
        point is reworded and goes when it is removed. False for an unknown key."""
        if key not in self.points:
            return False
        if text.strip():
            self.answers[key] = text
        else:
            self.answers.pop(key, None)
        return True

    def set_points(self, edits, now=0.0):
        """The whole list as the speaker now wants it: [(key or None, text)], in order. New
        points get a fresh key, points left out are removed. Empty texts are ignored. Returns
        False (and changes nothing) if the list would be empty.

        A point whose text changed starts over, also one set by hand: it goes back to the
        judge, which, like after an untick, only sees speech after `now` for it (the window
        still holds what ticked the old wording). Changed spacing is no change."""
        new: dict[str, str] = {}
        for key, text in edits:
            text = " ".join(str(text).split())
            if not text:
                continue
            if key not in self.points or key in new:
                key = f"b{self._next_key}"
                self._next_key += 1
            new[key] = text
        if not new:
            return False
        for k, text in new.items():
            if k not in self.status:
                self.status[k] = _new_status()
            elif self.points[k] != text:
                self.status[k] = _new_status()
                self.since[k] = round(now, 2)
        for k in list(self.status):
            if k not in new:
                del self.status[k]
                self.since.pop(k, None)
                self.answers.pop(k, None)
        self.points = new
        return True

    # -- audio
    @property
    def received(self) -> int:
        """Samples received so far."""
        return len(self.pcm) // 2

    @property
    def audio_s(self):
        return len(self.pcm) / 2 / SR

    @property
    def backlog_s(self):
        return round((self.received - self.committed) / SR, 1)

    @property
    def now_s(self):
        """Audio time a tick is stamped with. An upload has no 'now', so use the transcribed position."""
        return self.committed / SR if self.mode == "upload" else self.audio_s

    def audio(self, cut):
        """float32 audio from the last transcribed sample up to `cut`."""
        n = cut - self.committed
        return self.pcm.samples(self.committed, n).astype(np.float32) / 32768

    def _cut_point(self, total):
        """Cut at the quietest 100 ms in the last 1.5 s, to avoid splitting words."""
        lo, hi = max(self.committed, total - int(1.5 * SR)), total - int(0.2 * SR)
        if hi - lo < SR // 10:
            return total
        a = self.pcm.samples(lo, hi - lo).astype(np.float32)
        frames = len(a) // (SR // 10)
        rms = [np.sqrt(np.mean(a[i * SR // 10 : (i + 1) * SR // 10] ** 2)) for i in range(frames)]
        return lo + int(np.argmin(rms)) * (SR // 10) + SR // 20

    def add_segments(self, cut, segs):
        """Whisper's result for the audio up to `cut`; segment times are relative to the piece."""
        offset = self.committed / SR
        self.committed = cut
        self.pcm.forget_before(cut - SR)  # only the untranscribed tail (+1 s) stays in RAM
        for s, e, txt in segs:
            self.segments.append({"start": round(offset + s, 2), "end": round(offset + e, 2), "text": txt})

    # -- judging
    def _judge_behind(self):
        """True if the judge would lose text: unjudged text longer than its window allows."""
        if not self.segments or not self.open_points():
            return False
        return self.segments[-1]["end"] - self.judged_upto > settings.judge_window_s - CATCHUP_CHUNK_S

    def open_points(self):
        """Points the judge still works on: not yet explained and not set by hand."""
        st = self.status
        return {k: t for k, t in self.points.items() if st[k]["status"] != "explained" and not st[k]["manual"]}

    def judge_window(self):
        """The recent segments the judge sees, and their text."""
        last = self.segments[-1]["end"]
        window = [s for s in self.segments if s["end"] >= last - settings.judge_window_s]
        return window, " ".join(s["text"] for s in window)

    def judge_calls(self):
        """What the judge is asked: [(open points, window, text, cutoff)]. Usually one call
        over the whole window. Points unticked by hand are asked separately, only about the
        speech after their untick (none yet: not asked at all). A cutoff older than the
        window no longer matters and is dropped."""
        open_ = self.open_points()
        if not open_ or not self.segments:
            return []
        window, text = self.judge_window()
        for k, cut in list(self.since.items()):
            if k not in open_ or window[0]["start"] >= cut:
                del self.since[k]
        calls = []
        plain = {k: t for k, t in open_.items() if k not in self.since}
        if plain:
            calls.append((plain, window, text, None))
        for cut in sorted(set(self.since.values())):
            after = [s for s in window if s["start"] >= cut]
            if after:
                pts = {k: t for k, t in open_.items() if self.since.get(k) == cut}
                calls.append((pts, after, " ".join(s["text"] for s in after), cut))
        return calls

    def candidates(self, result, text, window, asked=None, cutoff=None):
        """`asked`: the points as the judge saw them, `cutoff` the untick time it was asked
        with. A point edited, removed, set by hand or unticked again while the judge was
        thinking is left out."""
        out = judge_candidates(self.status, result, text, window)
        if asked is not None:
            out = [
                c
                for c in out
                if self.points.get(c[0]) == asked.get(c[0])
                and not self.status[c[0]]["manual"]
                and self.since.get(c[0]) == cutoff
            ]
        return out

    def advance(self, key, status, quote, now, sentence_end):
        """Move a point forward (never back) at audio time `now`; `lag` = how long after its
        sentence the tick came."""
        cur = self.status.get(key)
        if cur is None or cur["manual"] or RANK[status] <= RANK[cur["status"]]:
            return False
        cur.update(status=status, quote=quote, at=round(now, 1), lag=round(max(0.0, now - sentence_end), 1))
        return True

    # -- result
    def to_report(self):
        """The JSON that is saved as data/sessions/<id>.json."""
        return {
            "id": self.id,
            "started": self.started,
            "mode": self.mode,
            "bullets": self.bullets,  # the final list; status keys b0, b1, … follow its order
            "language": self.language,
            "audio_s": round(self.audio_s, 1),
            "status": {f"b{i}": self.status[k] for i, k in enumerate(self.points)},
            "answers": {f"b{i}": self.answers[k].strip() for i, k in enumerate(self.points) if k in self.answers},
            "segments": self.segments,
            "judge_runs": self.judge_runs,
            "reconnects": self.reconnects,
            "whisper_model": settings.whisper_model,
            "judge_model": settings.judge_model,
            "summary": None,
            "summary_state": "pending" if self.segments else "none",
        }
