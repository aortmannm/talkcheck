"""Pure logic: no server, no network."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import SR, services, settings
from talkcheck import search
from talkcheck.services import judge, summaries
from talkcheck.sessions.audio import PcmBuffer
from talkcheck.sessions.live import LiveSession, LiveSessions
from talkcheck.sessions.model import SessionState, _new_status, answer_report
from talkcheck.storage import Reports, transcript_text

# ---------------------------------------------------------------- quotes


def test_words_lowercases_and_drops_punctuation():
    assert judge.words("Fenster, sind NICHT ganz sauber!") == ["fenster", "sind", "nicht", "ganz", "sauber"]


@pytest.mark.parametrize(
    "quote,ok",
    [
        ("die Wände sind nicht grau-weiß", True),
        ("Die WÄNDE sind nicht grau weiß", True),  # case and punctuation do not matter
        ("die Wände sind gelb", False),  # one word of four changed: not a quote any more
        ("die Waende sind nicht grau-weiß", True),  # a small spelling difference, as Whisper makes
        ("Wände ... sind nicht grau-weiß", True),  # the model left something out
        ("Kosten liegen bei fünf Tagen", False),  # invented by the model
        ("blau und rot sind die Wände", False),  # all words occur, but not as one passage
        ("rot", True),
        ("grün", False),
        ("", False),
        ("   ", False),
    ],
)
def test_quote_must_come_from_the_transcript(quote, ok):
    transcript = "Und die Wände sind nicht grau-weiß, sondern blau und rot."
    assert judge.quote_is_real(quote, transcript) is ok


def test_a_quote_made_of_the_points_own_words_is_rejected():
    """Seen in a 1-hour test: the point's words were all somewhere in 90 s of transcript."""
    transcript = (
        "Über die Schulung für das neue Zugangssystem müssen wir noch reden. Da gibt es noch keinen "
        "Termin. ... Wir ziehen am Samstag, dem 15. März, um. Am 1. Tag gibt es Frühstück."
    )
    assert not judge.quote_is_real("Schulung für das neue Zugangssystem am 1. März", transcript)
    assert judge.quote_is_real("die Schulung für das neue Zugangssystem", transcript)


# ---------------------------------------------------------------- status only moves forward


def status(**kw):
    s = {f"b{i}": {"status": "not_addressed", "quote": "", "at": None, "lag": None} for i in range(3)}
    for k, v in kw.items():
        s[k]["status"] = v
    return s


WINDOW = [
    {"start": 0, "end": 3, "text": "Hallo zusammen"},
    {"start": 3, "end": 8, "text": "die Fenster sind nicht sauber"},
    {"start": 8, "end": 12, "text": "die Fenster sind staubig wirklich"},
]
TEXT = " ".join(s["text"] for s in WINDOW)


def test_candidate_moves_up():
    res = {"b0": {"quote": "Fenster sind nicht sauber", "status": "explained"}}
    assert judge.judge_candidates(status(), res, TEXT, WINDOW) == [("b0", "explained", "Fenster sind nicht sauber", 1)]


def test_status_never_moves_backwards():
    res = {"b0": {"quote": "Fenster", "status": "mentioned"}, "b1": {"quote": "", "status": "not_addressed"}}
    assert judge.judge_candidates(status(b0="explained", b1="mentioned"), res, TEXT, WINDOW) == []


def test_same_status_is_no_change():
    res = {"b0": {"quote": "Fenster", "status": "mentioned"}}
    assert judge.judge_candidates(status(b0="mentioned"), res, TEXT, WINDOW) == []


def test_invented_quote_counts_as_nothing():
    res = {"b0": {"quote": "the costs pay off in three months", "status": "explained"}}
    assert judge.judge_candidates(status(), res, TEXT, WINDOW) == []


def test_announced_can_still_become_explained():
    res = {"b0": {"quote": "Fenster sind staubig", "status": "explained"}}
    assert judge.judge_candidates(status(b0="announced_for_later"), res, TEXT, WINDOW)[0][1] == "explained"


def test_unknown_points_statuses_and_garbage_are_ignored():
    res = {
        "b9": {"quote": "Fenster", "status": "explained"},
        "b0": {"quote": "Fenster", "status": "great"},
        "b1": "explained",
        "b2": {"status": "mentioned", "quote": None},
    }
    assert judge.judge_candidates(status(), res, TEXT, WINDOW) == []


def test_match_prefers_the_latest_sentence_on_a_tie():
    res = {"b0": {"quote": "die Fenster sind", "status": "mentioned"}}
    assert judge.judge_candidates(status(), res, TEXT, WINDOW)[0][3] == 2


# ---------------------------------------------------------------- announced for later

LATER_TEXT = (
    "Zum Geld. Wir haben einmalig etwa fünf Personentage reingesteckt. "
    "Was mögliche Risiken angeht, dazu sage ich später noch etwas. "
    "Und dann müssen wir natürlich noch über das weitere Vorgehen reden. "
    "Am Ende des Monats entscheiden wir über den Rollout. Über die Möbel müssen wir noch bis Freitag entscheiden."
)


@pytest.mark.parametrize(
    "quote, deferred",
    [
        ("mögliche Risiken angeht", True),  # "dazu sage ich später noch etwas"
        ("über das weitere Vorgehen reden", True),  # "müssen wir noch ... reden"
        ("fünf Personentage", False),
        ("Am Ende des Monats entscheiden wir über den Rollout", False),  # a date, not "later"
        ("Möbel müssen wir noch bis Freitag entscheiden", False),  # a decision can be the point itself
        ("", False),
    ],
)
def test_deferring_sentences(quote, deferred):
    assert judge.defers(quote, LATER_TEXT) is deferred


@pytest.mark.parametrize(
    "text, deferred",
    [
        ("We still need to talk about the next steps.", True),
        ("I will come back to the risks later.", True),
        ("More on that later.", True),
        ("The rollout goes live later this month.", False),
        ("At the end of the month we know more.", False),
    ],
)
def test_deferring_sentences_in_english(text, deferred):
    assert judge.defers(text, "Hello everyone. " + text + " Thanks.") is deferred


def test_a_deferred_topic_is_announced_not_mentioned():
    window = [{"start": 0, "end": 9, "text": LATER_TEXT}]
    res = {
        "b0": {"quote": "über das weitere Vorgehen reden", "status": "mentioned"},
        "b1": {"quote": "Risiken angeht, dazu sage ich später", "status": "explained"},
        "b2": {"quote": "fünf Personentage reingesteckt", "status": "explained"},
    }
    got = {k: st for k, st, _q, _i in judge.judge_candidates(status(), res, LATER_TEXT, window)}
    assert got == {"b0": "announced_for_later", "b1": "announced_for_later", "b2": "explained"}
    # once mentioned, a later "we still need to talk about it" does not move it back
    assert judge.judge_candidates(status(b0="mentioned"), {"b0": res["b0"]}, LATER_TEXT, window) == []


# ---------------------------------------------------------------- audio cutting


def session(**kw):
    return SessionState({"bullets": ["a", "b"], **kw})


def test_cut_point_lands_in_the_pause():
    s = session()
    loud = (np.random.default_rng(0).standard_normal(SR * 5) * 8000).astype(np.int16)
    loud[int(4.0 * SR) : int(4.3 * SR)] = 0  # a pause 1.0-0.7 s before the end
    s.pcm.extend(loud.tobytes())
    cut = s._cut_point(len(loud))
    assert 4.0 * SR <= cut <= 4.3 * SR


def test_cut_point_with_too_little_audio_takes_everything():
    s = session()
    s.pcm.extend(np.zeros(SR // 20, dtype=np.int16).tobytes())
    assert s._cut_point(SR // 20) == SR // 20


def test_judge_behind_only_with_open_points_and_old_text():
    s = session()
    assert not s._judge_behind()
    s.segments = [{"start": 0, "end": 70, "text": "x"}]
    assert s._judge_behind()  # 70 s unjudged > 90 - 28
    s.judged_upto = 50
    assert not s._judge_behind()
    s.judged_upto = 0
    for v in s.status.values():
        v["status"] = "explained"
    assert not s._judge_behind()  # nothing left to judge


def test_upload_ticks_are_stamped_with_the_transcribed_position():
    s = session(mode="upload")
    s.pcm.extend(bytes(SR * 2 * 60))
    s.committed = SR * 10
    assert s.now_s == 10
    live = session()
    live.pcm.extend(bytes(SR * 2 * 60))
    live.committed = SR * 10
    assert live.now_s == 60


# ---------------------------------------------------------------- the speaker's own changes


def judged(s, key, status, quote="Fenster sind nicht sauber"):
    return s.advance(key, status, quote, now=10, sentence_end=8)


def test_override_sticks_and_the_judge_leaves_it_alone():
    s = session()
    assert s.override("b0", "explained", now=5)
    assert s.status["b0"] | {} == {"status": "explained", "quote": "", "at": 5, "lag": None, "manual": True}
    assert "b0" not in s.open_points()
    s.override("b1", "mentioned", now=6)
    assert not judged(s, "b1", "explained")  # the judge cannot move a point set by hand
    assert s.status["b1"]["status"] == "mentioned"


def test_override_may_go_backwards_and_automatic_hands_it_back():
    s = session()
    judged(s, "b0", "explained")
    s.override("b0", "mentioned", now=12)
    assert s.status["b0"]["status"] == "mentioned" and s.status["b0"]["manual"]
    assert s.override("b0", None, now=13)
    assert not s.status["b0"]["manual"] and "b0" in s.open_points()
    assert judged(s, "b0", "explained")


def spoken(s, *segs):
    s.segments += [{"start": a, "end": e, "text": t} for a, e, t in segs]


def test_an_untick_hands_the_point_back_to_the_judge():
    """Issue #22: unticking a ✅ by hand must not lock the point at ☐."""
    s = SessionState({"bullets": ["Fenster sind schmutzig", "Kosten"]})
    spoken(s, (0, 3, "Hallo zusammen"), (3, 8, "die Fenster sind nicht sauber"))
    judged(s, "b0", "explained")
    assert s.override("b0", "not_addressed", now=9)
    assert s.status["b0"] == {"status": "not_addressed", "quote": "", "at": None, "lag": None, "manual": False}
    assert "b0" in s.open_points()
    # nothing said since the untick: b0 is not asked, the old sentence cannot tick it again
    assert [(pts, cut) for pts, _, _, cut in s.judge_calls()] == [({"b1": "Kosten"}, None)]
    spoken(s, (9, 14, "die Fenster sind staubig wirklich"))
    (plain, *_), (pts, window, text, cut) = s.judge_calls()
    assert plain == {"b1": "Kosten"}
    assert pts == {"b0": "Fenster sind schmutzig"} and cut == 9
    assert text == "die Fenster sind staubig wirklich" and len(window) == 1
    # a quote from before the untick is not in that text and counts as nothing
    old = {"b0": {"quote": "Fenster sind nicht sauber", "status": "explained"}}
    assert s.candidates(old, text, window, asked=pts, cutoff=cut) == []
    new = {"b0": {"quote": "Fenster sind staubig", "status": "explained"}}
    (c,) = s.candidates(new, text, window, asked=pts, cutoff=cut)
    assert s.advance(*c[:3], now=15, sentence_end=14) and s.status["b0"]["status"] == "explained"


def test_an_answer_asked_before_an_untick_cannot_tick_it():
    s = SessionState({"bullets": ["Fenster sind schmutzig"]})
    spoken(s, *[(w["start"], w["end"], w["text"]) for w in WINDOW])
    judged(s, "b0", "mentioned")
    ((asked, window, text, cut),) = s.judge_calls()
    s.override("b0", "not_addressed", now=12)  # while the judge thinks about the old text
    res = {"b0": {"quote": "Fenster sind nicht sauber", "status": "explained"}}
    assert s.candidates(res, text, window, asked=asked, cutoff=cut) == []


def test_the_untick_cutoff_is_dropped_once_the_window_has_moved_past_it():
    s = SessionState({"bullets": ["Fenster sind schmutzig"]})
    spoken(s, (0, 5, "die Fenster sind nicht sauber"))
    s.override("b0", "not_addressed", now=5)
    spoken(s, (100, 104, "noch etwas"))  # the window (90 s) now starts after the untick
    ((pts, window, _, cut),) = s.judge_calls()
    assert cut is None and s.since == {} and window[0]["start"] == 100
    s.override("b0", "not_addressed", now=105)
    s.override("b0", "explained", now=106)  # a tick by hand locks it and ends the cutoff
    assert s.since == {} and s.judge_calls() == []


def test_override_of_an_unknown_point_or_status_changes_nothing():
    s = session()
    assert not s.override("b7", "explained", now=1)
    assert not s.override("b0", "great", now=1)
    assert s.status["b0"]["status"] == "not_addressed"


def test_points_added_edited_and_removed_keep_their_keys():
    s = session()
    judged(s, "b0", "explained")
    judged(s, "b1", "mentioned")
    assert s.set_points([("b1", "b"), (None, "c"), ("b0", "a")])  # reorder, add
    assert s.point_list() == [{"key": "b1", "text": "b"}, {"key": "b2", "text": "c"}, {"key": "b0", "text": "a"}]
    assert s.status["b0"]["status"] == "explained" and s.status["b1"]["status"] == "mentioned"
    assert s.status["b2"]["status"] == "not_addressed"
    s.set_points([("b0", "a"), ("b2", "c")])  # remove b1
    assert list(s.status) == ["b0", "b2"] and s.bullets == ["a", "c"]
    s.set_points([("b0", "a"), ("b2", "c"), (None, "d")])  # a removed key is never reused
    assert list(s.points) == ["b0", "b2", "b3"]


def test_an_edited_point_starts_over_also_when_set_by_hand():
    s = session()
    judged(s, "b0", "explained")
    s.override("b1", "explained", now=3)
    s.set_points([("b0", "a, but different"), ("b1", "b, but different")], now=5)
    assert s.status["b0"] == s.status["b1"] == _new_status()
    assert s.since == {"b0": 5, "b1": 5}
    judged(s, "b0", "explained")
    s.override("b1", "mentioned", now=6)
    s.set_points([("b0", "  a,   but different "), ("b1", "b, but different")], now=7)  # only spacing
    assert s.points == {"b0": "a, but different", "b1": "b, but different"}
    assert s.status["b0"]["status"] == "explained"
    assert s.status["b1"]["status"] == "mentioned" and s.status["b1"]["manual"]


def test_an_edited_point_is_judged_only_on_speech_after_the_edit():
    s = SessionState({"bullets": ["Kosten", "Risiko"]})
    s.segments = [{"start": 0.0, "end": 4.0, "text": "Das kostet viel."}]
    s.advance("b0", "explained", "kostet viel", now=5, sentence_end=4)
    s.set_points([("b0", "Kosten sind hoch"), ("b1", "Risiko")], now=6)
    ((pts, _, text, cut),) = s.judge_calls()  # b0: nothing said since the edit, not asked
    assert pts == {"b1": "Risiko"} and cut is None
    s.segments.append({"start": 7.0, "end": 9.0, "text": "Die Kosten sind hoch."})
    calls = s.judge_calls()
    assert [(pts, text, cut) for pts, _, text, cut in calls] == [
        ({"b1": "Risiko"}, "Das kostet viel. Die Kosten sind hoch.", None),
        ({"b0": "Kosten sind hoch"}, "Die Kosten sind hoch.", 6),
    ]


def test_an_empty_list_or_unknown_keys():
    s = session()
    assert not s.set_points([(None, "  ")])
    assert s.bullets == ["a", "b"]
    s.set_points([("b9", "x"), ("b0", "a"), ("b0", "a twice")])  # unknown and repeated keys become new points
    assert s.point_list() == [{"key": "b2", "text": "x"}, {"key": "b0", "text": "a"}, {"key": "b3", "text": "a twice"}]


def test_a_point_changed_while_the_judge_thought_is_not_ticked():
    s = SessionState({"bullets": ["Fenster sind schmutzig", "Kosten"]})
    asked = s.open_points()
    s.set_points([("b0", "Türen sind schmutzig"), ("b1", "Kosten")])
    res = {"b0": {"quote": "Fenster sind nicht sauber", "status": "explained"}}
    assert s.candidates(res, TEXT, WINDOW, asked=asked) == []
    s2 = SessionState({"bullets": ["Fenster sind schmutzig"]})
    asked = s2.open_points()
    s2.override("b0", "mentioned", now=1)
    assert s2.candidates(res, TEXT, WINDOW, asked=asked) == []
    s3 = SessionState({"bullets": ["Fenster sind schmutzig"]})
    asked = s3.open_points()
    s3.set_points([])  # rejected, nothing changes
    assert s3.candidates(res, TEXT, WINDOW, asked=asked)[0][:2] == ("b0", "explained")


def test_the_report_lists_the_final_points_in_order():
    s = session()
    s.override("b1", "explained", now=2)
    s.set_points([("b1", "b"), (None, "c")])
    r = s.to_report()
    assert r["bullets"] == ["b", "c"]
    assert r["status"]["b0"]["manual"] and r["status"]["b0"]["status"] == "explained"
    assert r["status"]["b1"]["status"] == "not_addressed" and set(r["status"]) == {"b0", "b1"}


# ---------------------------------------------------------------- memory over a long talk


def test_ten_minutes_keep_only_the_untranscribed_tail_in_ram(tmp_path):
    spool = tmp_path / "s.pcm.part"
    s = session()
    s.pcm = PcmBuffer(spool, keep=True)
    rng = np.random.default_rng(1)
    sent = bytearray()
    for _ in range(10 * 60 // 5):  # 10 min in 5 s pieces, each transcribed right away
        piece = (rng.standard_normal(SR * 5) * 3000).astype(np.int16).tobytes()
        s.pcm.extend(piece)
        sent += piece
        cut = s._cut_point(s.received)
        assert len(s.audio(cut)) == cut - s.committed  # reads still work after forgetting
        s.add_segments(cut, [])
        assert len(s.pcm.ram) < 1_000_000  # ~10 s of audio, not the talk
    assert s.received * 2 == len(sent) and s.audio_s == 600
    assert s.pcm.close() == spool and spool.read_bytes() == bytes(sent)


def test_without_keep_audio_ram_is_trimmed_and_no_file_written():
    s = session(keep_audio=False)
    s.pcm.extend(bytes(SR * 2 * 60))
    s.add_segments(SR * 55, [])
    assert len(s.pcm.ram) == SR * 2 * 6 and s.received == SR * 60
    assert s.pcm.close() is None


def test_kept_audio_without_a_spool_file_stays_in_ram():
    s = session()
    s.pcm.extend(bytes(SR * 2 * 60))
    s.add_segments(SR * 55, [])
    assert len(s.pcm.ram) == SR * 2 * 60


def test_forgotten_audio_cannot_be_read():
    b = PcmBuffer(keep=False)
    b.extend(bytes(SR * 2 * 3))
    b.forget_before(SR * 2)
    assert len(b.samples(SR * 2, SR)) == SR
    with pytest.raises(IndexError):
        b.samples(0, 10)


def test_wav_from_the_spool_file_is_what_was_sent(tmp_path):
    r = Reports(tmp_path / "s", tmp_path / "db")
    pcm = (np.arange(SR * 3) % 2000 - 1000).astype(np.int16).tobytes()
    spool = r.spool_path("x")
    spool.write_bytes(pcm)
    r.write_audio_file("x", spool)
    r.write_audio("y", pcm)  # the old way, all in RAM
    assert r.wav_path("x").read_bytes() == r.wav_path("y").read_bytes()
    assert not spool.exists()


def test_spool_files_left_by_a_restart_are_removed(tmp_path):
    (tmp_path / "s").mkdir()
    left = tmp_path / "s" / ".2026-01-01_00-00-00_mic_ab.pcm.part"
    left.write_bytes(b"x")
    Reports(tmp_path / "s", tmp_path / "db")
    assert not left.exists()


class _Nothing:
    """Stands in for the services a LiveSession needs; none is called in the error test."""

    state = message = model = "ready"
    ready = True

    def __init__(self, spool=None):
        self.spool = spool

    def spool_path(self, sid):
        return self.spool

    async def warm(self):
        await asyncio.sleep(3600)


def test_a_crashing_loop_leaves_no_task_and_no_session_behind(tmp_path):
    """A bug in transcription must not leave the judge loop (and the talk's audio) alive."""

    class Broken(LiveSession):
        async def transcribe_loop(self):
            raise RuntimeError("bug")

    async def main():
        n = _Nothing(tmp_path / "s.pcm.part")
        live = LiveSessions()
        s = Broken(
            {"bullets": ["a"], "keep_audio": True}, stt=n, judge=n, ollama=n, reports=n, on_saved=lambda sid: None
        )
        s.feed(bytes(SR * 2))
        before = asyncio.all_tasks()
        live.start(s)
        await asyncio.sleep(0.2)
        s.stopped.set()
        for _ in range(50):
            await asyncio.sleep(0.02)
            if not live and asyncio.all_tasks() <= before:
                break
        assert s.id not in live and s.done.is_set()
        assert asyncio.all_tasks() <= before  # keepalive, warm-up, judge loop: all gone
        assert not (tmp_path / "s.pcm.part").exists()

    asyncio.run(main())


@pytest.mark.parametrize(
    "stopped,browser,done,runs",
    [
        (False, True, False, True),
        (False, False, False, False),  # the browser left: it may never come back
        (True, True, False, True),  # after Stop: the last check still needs Ollama
        (True, False, False, True),
        (True, True, True, False),  # saved: its own summary may start
    ],
)
def test_summaries_wait_for_a_talk_until_its_last_check_is_done(stopped, browser, done, runs):
    async def main():
        s = SimpleNamespace(final=stopped, ws=object() if browser else None, done=asyncio.Event())
        if done:
            s.done.set()
        assert LiveSessions({"a": s}).talk_running() is runs

    asyncio.run(main())


def test_mode_is_sanitised_for_file_names():
    assert session(mode="../../etc").mode == "etc"
    assert session(mode="").mode == "mic"


# ---------------------------------------------------------------- summary


def report(n_points=3, n_segments=20, lang="de"):
    return {
        "bullets": [f"Point {i}" for i in range(n_points)],
        "language": lang,
        "status": {
            f"b{i}": {"status": s} for i, s in enumerate(["explained", "mentioned", "not_addressed"][:n_points])
        },
        "segments": [{"start": i, "end": i + 1, "text": f"Satz Nummer {i} mit etwas Text."} for i in range(n_segments)],
    }


def test_summary_prompt_lists_each_point_once_in_the_talk_language():
    p = summaries.summary_prompt(report(), "material", False)
    assert p.count("(automatic check:") == 3
    assert "Write in German" in p
    assert "- Point 1 (automatic check: only mentioned)" in p
    assert "Exactly one line per listed point" in p
    assert "Write in the language of the transcript" in summaries.summary_prompt(report(lang=None), "m", False)


def test_long_transcripts_are_split_at_segment_boundaries(monkeypatch):
    monkeypatch.setattr(settings, "summary_chunk_chars", 100)
    parts = summaries.split_transcript(report(n_segments=20))
    assert len(parts) > 3
    assert all(len(p) <= 100 + 40 for p in parts)
    assert " ".join(parts).split() == transcript_text(report(n_segments=20)).split()


def test_short_or_empty_transcripts():
    assert len(summaries.split_transcript(report(n_segments=3))) == 1
    assert summaries.split_transcript(report(n_segments=0)) == []


# ---------------------------------------------------------------- storage


@pytest.mark.parametrize("sid", ["../etc/passwd", "a/b", "", "x" * 81, "a b", "a.json"])
def test_unsafe_ids_are_rejected(sid):
    assert services.reports.load(sid) is None


def test_old_session_files_get_ids_and_are_found(tmp_path, monkeypatch):
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    old = {
        "bullets": ["Fenster sind staubig"],
        "language": "de",
        "audio_s": 74.2,
        "status": {"b0": {"status": "explained"}},
        "segments": [{"start": 0, "end": 3, "text": "Die Fenster sind nicht ganz sauber"}],
    }
    (sessions / "2026-11-15_20-28-22_mic.json").write_text(json.dumps(old))
    (sessions / "broken.json").write_text("{not json")
    store = Reports(sessions, tmp_path / "t.db")
    [row] = store.list()
    assert row["id"] == "2026-11-15_20-28-22_mic"
    assert (row["started"], row["mode"], row["n_explained"]) == ("2026-11-15_20-28-22", "mic", 1)
    assert [r["id"] for r in store.list("sauber")] == [row["id"]]
    assert store.list("Kosten") == []


SEARCH_CASES = json.loads((Path(__file__).parent / "search_cases.json").read_text())


@pytest.mark.parametrize(("query", "expected"), SEARCH_CASES["terms"])
def test_search_terms(query, expected):  # the browser's tests read the same cases
    assert search.terms(query) == expected


def searchable(sid="s1", texts=(), **kw):
    segments = [{"start": 5.0 * i, "end": 5.0 * i + 5, "text": t} for i, t in enumerate(texts)]
    return {"id": sid, "started": f"2026-01-01_00-00-0{sid[-1]}", "mode": "mic", "segments": segments, **kw}


def test_search_finds_parts_of_words_in_every_text(tmp_path):
    store = Reports(tmp_path / "sessions", tmp_path / "t.db")
    store.write(searchable("s1", ["Die Personalkosten steigen."], bullets=["Größe"], answers={"b0": "Pilot"}))
    store.write(searchable("s2", ["Etwas anderes."], summary="## Kosten\n**Hoch**", summary_state="done"))
    found = lambda q: [r["id"] for r in store.list(q)]  # noqa: E731
    assert found("kosten") == ["s2", "s1"]  # newest first
    assert found("kosten steig") == ["s1"]  # every word must occur
    assert found("grosse pilot") == ["s1"]
    assert found('"kosten hoch"') == ["s2"]
    assert found('"steigen kosten"') == []
    assert found("100%") == found("AND NEAR(") == found("* OR") == []
    assert len(found("k")) == 2  # one letter: still typing, the whole list
    [hit] = store.list("pilot")[0]["hits"]
    assert hit == {"where": "answer", "text": "Pilot", "at": None}
    store.write(searchable("s3", ["Hallo"], name="Gespräch Muster AG"))
    [row] = store.list("muster")  # the list marks the name in the title, no excerpt needed
    assert (row["name"], row["hits"], row["more_hits"]) == ("Gespräch Muster AG", [], 0)
    assert found("muster hallo") == ["s3"]
    store.delete("s1")
    assert found("personalkosten") == []


def test_search_hits_know_their_time_even_after_letters_that_fold_to_two():
    fields = search.fields(searchable(texts=["Straße " * 40, "Dann der Preis", "im Detail."]))
    [hit], more = search.find(fields, search.terms("preis"))
    assert hit["at"] == 5.0 and more == 0
    assert hit["text"].endswith("Dann der Preis im Detail.") and hit["text"].startswith("… Straße")
    [hit], _ = search.find(fields, search.terms('"preis im"'))  # a phrase across two segments
    assert hit["at"] == 5.0


def test_search_excerpts_show_every_word_and_count_the_rest():
    fields = search.fields(searchable(texts=["Kosten " + "bla " * 50] * 5 + ["Termin im Mai"]))
    hits, more = search.find(fields, ["kosten", "termin"])
    assert [h["at"] for h in hits] == [0.0, 5.0, 25.0] and more == 3


def test_running_summaries_are_marked_cancelled_after_a_restart(tmp_path, monkeypatch):
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    r = {**report(), "id": "s1", "started": "2026-01-01_00-00-00", "mode": "mic", "summary_state": "running"}
    (sessions / "s1.json").write_text(json.dumps(r))
    Reports(sessions, tmp_path / "t.db")
    assert json.loads((sessions / "s1.json").read_text())["summary_state"] == "cancelled"


def test_reports_are_written_atomically(tmp_path):
    """A reader never sees a half-written file (seen in CI: an empty JSON during a write)."""
    sessions = tmp_path / "sessions"
    store = Reports(sessions, tmp_path / "t.db")
    r = {**report(), "id": "s1", "started": "2026-01-01_00-00-00", "mode": "mic", "summary_state": "none"}
    store.write(r)
    assert store.load("s1")["id"] == "s1"
    assert [p.name for p in sessions.iterdir()] == ["s1.json"]  # no temp file left behind


# ---------------------------------------------------------------- tools/deploy.sh


def test_deploy_guard_matches_only_a_running_regression():
    """deploy.sh waits for a replay regression; a shell that merely mentions regress.py must not count."""
    import re
    from pathlib import Path

    src = (Path(__file__).parent.parent / "tools" / "deploy.sh").read_text()
    pattern = re.search(r'pgrep -f "([^"]*regress\.py)"', src).group(1)
    hit = re.compile(pattern).search
    assert hit("/venv/bin/python /tmp/rt/tools/regress.py /tmp/rt/tests/regress/cases.json --root /tmp/rt")
    assert hit("python3 tools/regress.py tests/regress/cases.json")
    assert not hit('/bin/bash -c while pgrep -f "tools/regress.py" >/dev/null; do sleep 15; done; tools/deploy.sh')
    assert not hit(f'sh -c pgrep -f "{pattern}"')


# ---------------------------------------------------------------- i18n (locales/*.json)
def test_every_code_the_server_sends_has_a_text():
    from typing import get_args

    from talkcheck import i18n
    from talkcheck import protocol as p

    for code in get_args(p.ErrorCode):
        assert i18n.text(f"errors.ws.{code}")
    for code in get_args(p.ApiErrorCode):
        assert i18n.text(f"errors.api.{code}")
    for step in get_args(p.SummaryStatus.model_fields["step"].annotation.__args__[0]):
        assert i18n.text(f"summary.step.{step}", part=1, parts=2)
    assert {"en", "de"} <= set(i18n.languages())


def test_text_fills_placeholders_plurals_and_falls_back_to_english(tmp_path, monkeypatch):
    from talkcheck import i18n

    (tmp_path / "en.json").write_text(json.dumps({"a": "Point {n}", "b": {"one": "1 list", "other": "{count} lists"}}))
    (tmp_path / "xx.json").write_text(json.dumps({"a": "Punkt {n}"}))
    monkeypatch.setattr(i18n, "LOCALES", tmp_path)
    i18n.catalog.cache_clear()
    try:
        assert i18n.text("a", n=3) == "Point 3"
        assert i18n.text("a", "xx", n=3) == "Punkt 3"
        assert i18n.text("b", "xx", count=1) == "1 list"  # missing in xx: English
        assert i18n.text("b", count=4) == "4 lists"
        with pytest.raises(KeyError):
            i18n.text("nope")
    finally:
        i18n.catalog.cache_clear()


def test_whisper_dots_and_repeats_are_no_speech():
    from talkcheck.services.stt import is_hallucination

    for text in [" … … … …", "...", " . . .", "", "Danke. " * 20, "und dann und dann und dann und dann"]:
        assert is_hallucination(text), text
    for text in ["Ja.", "Hallo … wie geht's?", "Die Kosten liegen bei fünf Personentagen, die die IT trägt."]:
        assert not is_hallucination(text), text


def test_whisper_prompt_leaves_out_ellipses():
    from talkcheck.services.stt import whisper_prompt

    assert whisper_prompt("Kosten; Risiko", ["… … …", "...", "…"]) == "Kosten; Risiko"
    assert whisper_prompt("Kosten", ["Also … die", "Kosten..."]) == "Kosten. Also die Kosten"
    assert whisper_prompt("K", []) == "K"
    assert len(whisper_prompt("K", ["wort " * 100])) <= len("K. ") + 200


# ---------------------------------------------------------------- saved point lists
def _list(name, *points, target=None):
    return {"name": name, "points": list(points or ["p"]), "target_min": target}


def test_saved_lists_persist_newest_first_and_names_are_unique(tmp_path):
    from talkcheck.storage import ListsError, SavedLists

    store = SavedLists(tmp_path / "lists.json", max_lists=3)
    a = store.create(_list("A", "a1", "a2", target=10))
    b = store.create(_list("B"))
    assert [x["name"] for x in store.all()] == ["B", "A"]
    assert SavedLists(tmp_path / "lists.json", 3).all() == [b, a]  # read back from the file: survives a restart
    with pytest.raises(ListsError, match="list_exists"):
        store.create(_list("a"))  # ignoring case
    renamed = store.update(a["id"], {**a, "name": "A2"})
    assert renamed["id"] == a["id"] and [x["name"] for x in store.all()] == ["B", "A2"]  # in place
    with pytest.raises(ListsError, match="list_exists"):
        store.update(a["id"], _list("b"))
    with pytest.raises(ListsError, match="list_not_found"):
        store.update("nope", _list("C"))
    store.create(_list("C"))
    with pytest.raises(ListsError, match="too_many_lists"):
        store.create(_list("D"))
    store.delete(b["id"])
    assert [x["name"] for x in store.all()] == ["C", "A2"]
    with pytest.raises(ListsError, match="list_not_found"):
        store.delete(b["id"])


def test_saved_lists_import_skips_copies_and_replaces_or_renames(tmp_path):
    from talkcheck.storage import ListsError, SavedLists

    store = SavedLists(tmp_path / "lists.json", max_lists=5)
    store.create(_list("Demo", "x"))
    store.create(_list("Other", "o"))
    # the same list again (any case) is skipped; a new one goes first
    lists, added = store.import_([_list("demo", "x"), _list("New", "n")], "rename")
    assert added == 1 and [x["name"] for x in lists] == ["New", "Other", "Demo"]
    # rename: a different list under a taken name is kept as "Name (2)", nothing is lost
    lists, added = store.import_([_list("Demo", "changed"), _list("Demo", "third")], "rename")
    assert added == 2 and [x["name"] for x in lists][:2] == ["Demo (2)", "Demo (3)"]
    assert next(x for x in lists if x["name"] == "Demo")["points"] == ["x"]
    # replace: a file import overwrites the list with that name and keeps its id
    demo = next(x for x in store.all() if x["name"] == "Demo")
    lists, added = store.import_([_list("Demo", "from file")], "replace")
    assert added == 1 and lists[0]["id"] == demo["id"] and lists[0]["points"] == ["from file"]
    assert len(lists) == 5
    with pytest.raises(ListsError, match="too_many_lists"):
        store.import_([_list("Six")])
    assert len(store.all()) == 5  # nothing changed


def test_a_damaged_lists_file_is_set_aside_not_overwritten(tmp_path):
    from talkcheck.storage import SavedLists

    path = tmp_path / "lists.json"
    path.write_text("{broken")
    store = SavedLists(path, 10)
    assert store.all() == []
    store.create(_list("A"))
    assert [p.name.split("-")[0] for p in tmp_path.glob("lists.json.bad-*")] == ["lists.json.bad"]
    assert [x["name"] for x in store.all()] == ["A"]


def test_saved_list_input_is_cleaned():
    from pydantic import ValidationError
    from talkcheck import protocol as p

    m = p.SavedListIn(name="  Quartal   Q4 ", points=[" a  b ", "", "  "], target_min=12.345)
    assert (m.name, m.points, m.target_min) == ("Quartal Q4", ["a b"], 12.3)
    assert p.SavedListIn(name="x" * 100, points=["p"], target_min=-1).model_dump() == {
        "name": "x" * 60,
        "points": ["p"],
        "target_min": None,
    }
    assert p.SavedListIn(name="x", points=["p"], target_min=9999).target_min == 600
    for bad in ({"name": " ", "points": ["p"]}, {"name": "x", "points": [" "]}, {"name": "x", "points": []}):
        with pytest.raises(ValidationError):
            p.SavedListIn(**bad)


# ---------------------------------------------------------------- typed answers


def test_answers_follow_their_point_through_edits():
    s = session()
    assert s.answer("b0", "five days ") and s.answer("b1", "x") and not s.answer("b9", "y")
    s.set_points([(None, "new"), ("b0", "a, reworded")])  # b1 removed, b0 reworded and moved
    assert s.answers == {"b0": "five days "}
    assert s.to_report()["answers"] == {"b1": "five days"}  # by its place in the final list
    s.answer("b0", "  ")
    assert s.to_report()["answers"] == {}


def test_answers_from_the_browsers_copy_tick_their_points():
    s = SessionState({"bullets": ["a", "b"], "answers": {"b1": "yes", "b0": " ", "b7": "?"}})
    assert s.answers == {"b1": "yes"} and list(s.open_points()) == ["b0"]


def test_an_answer_after_the_talk_ticks_the_point_once():
    s = session()
    r = s.to_report()
    assert answer_report(r, "b0", " yes ") and r["answers"] == {"b0": "yes"}
    assert r["status"]["b0"]["status"] == "explained" and r["status"]["b0"]["manual"]
    r["status"]["b0"]["status"] = "mentioned"
    answer_report(r, "b0", "yes, more")  # only a new answer ticks
    assert r["status"]["b0"]["status"] == "mentioned"
    answer_report(r, "b0", "")
    assert r["answers"] == {} and not answer_report(r, "b9", "x")


def test_summary_prompt_uses_typed_answers():
    assert "typed" not in summaries.summary_prompt(report(), "m", False)
    p = summaries.summary_prompt({**report(), "answers": {"b2": "six\npeople"}}, "m", False)
    assert "- Point 2 (automatic check: not covered)\n  Answer typed by the speaker: six people\n" in p
    assert "it is reliable" in p
