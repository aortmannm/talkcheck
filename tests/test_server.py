"""The whole server over its real WebSocket and HTTP interface, with fake Whisper and Ollama."""

import json
import re
import time
import wave

import httpx
import pytest
from conftest import SR, Talk, config, services, settings, speech, wait_for
from talkcheck.config import CATCHUP_CHUNK_S
from websockets.exceptions import ConnectionClosed

# Words from examples/talk.txt; the fake Whisper model hands them out at 2.5 words per second.
EARLY = "zwei komplette Arbeitstage"  # ~ 10 s into the talk
LATER = "Strecke jede Nacht"  # ~ 25 s
LATE = "fünf Personentage"  # ~ 55 s
NEVER = "Schulung der Kollegen"


def get(base, path):
    return httpx.get(base + path, timeout=10)


def test_health(base):
    assert get(base, "/api/health").json() == {"ok": True}


def test_speech_service_away_then_back(ws_url, stt, monkeypatch):
    """The Whisper service is unreachable for a while: the talk records and catches up."""
    good = settings.whisper_url
    monkeypatch.setattr(settings, "whisper_url", "http://127.0.0.1:9")  # nothing listens there
    wait_for(lambda: services.stt.state == "unreachable", 5)
    t = Talk(ws_url, config([EARLY]))
    assert t.until("ready")["stt"] == "unreachable"
    t.send_pcm(speech(15))
    monkeypatch.setattr(settings, "whisper_url", good)
    r = t.stop()["report"]
    assert r["status"]["b0"]["status"] == "explained"


def test_prompt_and_silence_filter(ws_url, stt):
    """The points go to Whisper as a glossary; segments Whisper marks as silence are dropped."""
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(8))
    r = t.stop()["report"]
    assert stt.prompts and stt.prompts[0].startswith(EARLY)
    assert not any("Untertitel" in s["text"] for s in r["segments"])


def test_a_long_listening_stretch_cannot_lock_whisper_into_dots(ws_url, stt):
    """Whisper answers quiet audio with "… … …" and imitates its prompt: if those dots go back
    in as the previous text, every later piece comes back as dots too (a 1-hour interview,
    the last 8 minutes lost). Dots are dropped and never reach the prompt."""
    t = Talk(ws_url, config([EARLY, LATE]))
    t.until("ready")
    t.send_pcm(speech(8))
    wait_for(lambda: len(stt.calls) == 1)
    for n in range(2, 6):  # 40 s of listening, digital silence, in live-sized pieces
        t.send_pcm(bytes(2 * SR * 10))
        wait_for(lambda n=n: len(stt.calls) == n)
    t.send_pcm(speech(60, seed=2))
    r = t.stop()["report"]
    texts = [s["text"] for s in r["segments"]]
    assert texts and all(re.search(r"\w", x) for x in texts)
    assert not any("…" in (p or "") for p in stt.prompts)
    assert any(s["start"] > 48 and re.search(r"\w", s["text"]) for s in r["segments"])  # speech after it is heard
    assert r["status"]["b1"]["status"] == "explained"


def test_status_endpoint(base):
    s = get(base, "/api/status").json()
    assert s["stt"] == "ready" and s["judge"] == "ready" and s["talks_running"] == 0


def test_a_whole_talk(ws_url, base):
    t = Talk(ws_url, config([EARLY, LATER, NEVER]))
    sid = t.until("session")["session_id"]
    ready = t.until("ready", 5)  # at once, the models are not awaited
    assert ready["session_id"] == sid and ready["stt"] == "ready"
    pcm = speech(30)
    t.send_pcm(pcm)
    r = t.stop()["report"]
    t.close()
    assert r["id"] == sid and r["audio_s"] == 30.0
    assert r["whisper_model"] == services.stt.model == "small"  # as the Whisper service reports it
    st = [r["status"][f"b{i}"]["status"] for i in range(3)]
    assert st == ["explained", "explained", "not_addressed"]
    assert r["has_audio"] and (services.reports.dir / f"{sid}.wav").exists()
    with wave.open(str(services.reports.dir / f"{sid}.wav")) as w:  # the audio went via disk, unchanged
        assert w.readframes(w.getnframes()) == pcm and w.getframerate() == SR
    assert not services.reports.spool_path(sid).exists()
    assert any(s["id"] == sid for s in get(base, "/api/sessions").json()["sessions"])
    # the summary follows by itself, one line per point
    done = wait_for(lambda: (s := get(base, f"/api/sessions/{sid}/summary").json())["state"] == "done" and s)
    assert done["summary"].count("- point ") == 3


def test_without_keep_audio_nothing_reaches_the_disk(ws_url):
    t = Talk(ws_url, config([EARLY], keep_audio=False))
    sid = t.until("session")["session_id"]
    t.until("ready")
    t.send_pcm(speech(5))
    assert not services.reports.spool_path(sid).exists()
    r = t.stop()["report"]
    t.close()
    assert r["audio_s"] == 5.0 and not r["has_audio"]
    assert not (services.reports.dir / f"{sid}.wav").exists()


def test_reconnect_resends_exactly_what_was_lost(ws_url):
    pcm = speech(40)
    t = Talk(ws_url, config([EARLY, LATE]))
    sid = t.until("session")["session_id"]
    t.until("ready")
    t.send_pcm(pcm[: SR * 2 * 15])
    time.sleep(0.5)
    t.drop()  # WLAN gone
    time.sleep(0.5)
    t2 = Talk(ws_url, resume=sid)
    resumed = t2.until("resumed")
    have = resumed["received"] * 2
    assert resumed["ready"] and 0 < have <= SR * 2 * 15
    t2.send_pcm(pcm[have:])  # the browser's buffer from there on
    r = t2.stop()["report"]
    assert r["audio_s"] == 40.0  # nothing missing, nothing twice
    assert len(r["reconnects"]) == 1
    assert r["status"]["b0"]["status"] == "explained"


def test_override_and_live_points_over_the_websocket(ws_url):
    t = Talk(ws_url, config([EARLY, NEVER]))
    t.until("ready")
    t.ws.send(json.dumps({"type": "override", "key": "b1", "status": "explained"}))
    m = t.until("status")
    assert m["status"]["b1"]["status"] == "explained" and m["status"]["b1"]["manual"]
    # unknown messages are answered, the talk goes on
    t.ws.send(json.dumps({"type": "override", "key": "b0", "status": "great"}))
    assert t.until("error")["code"] == "invalid_message"
    t.ws.send(json.dumps({"type": "points", "points": [{"key": "b1", "text": NEVER}, {"key": None, "text": LATER}]}))
    m = t.until("status")
    assert m["points"] == [{"key": "b1", "text": NEVER}, {"key": "b2", "text": LATER}]
    assert set(m["status"]) == {"b1", "b2"}
    t.ws.send(json.dumps({"type": "points", "points": []}))
    assert "at least one point" in t.until("error")["message"]
    t.send_pcm(speech(30))
    r = t.stop()["report"]
    assert r["bullets"] == [NEVER, LATER]
    assert r["status"]["b0"]["status"] == "explained" and r["status"]["b0"]["manual"]  # never said, ticked by hand
    assert r["status"]["b1"]["status"] == "explained"  # the point added during the talk was judged


def test_an_untick_goes_back_to_the_judge_but_only_for_what_comes_after(ws_url):
    """Issue #22. b1 is ticked and unticked by hand before it is said: the judge ticks it
    when it is said. b0 is said, ticked by the judge, then unticked: it stays unticked,
    because the sentence that ticked it is older than the untick."""
    pcm = speech(60)
    t = Talk(ws_url, config([EARLY, LATE]))
    t.until("ready")
    t.ws.send(json.dumps({"type": "override", "key": "b1", "status": "explained"}))
    t.ws.send(json.dumps({"type": "override", "key": "b1", "status": "not_addressed"}))
    t.send_pcm(pcm[: SR * 2 * 20])
    while (m := t.until("status"))["status"]["b0"]["status"] != "explained":
        pass
    assert m["status"]["b1"] == {"status": "not_addressed", "quote": "", "at": None, "lag": None, "manual": False}
    t.ws.send(json.dumps({"type": "override", "key": "b0", "status": "not_addressed"}))
    t.send_pcm(pcm[SR * 2 * 20 :])
    r = t.stop()["report"]
    b0 = r["status"]["b0"]
    assert not b0["manual"] and (b0["at"] is None or b0["at"] > 20)  # judged again, only on new speech
    assert b0["status"] != "explained"  # "zwei" comes again later (🟡), the whole point does not
    assert r["status"]["b1"]["status"] == "explained" and r["status"]["b1"]["at"] > 50


def test_a_resumed_browser_gets_the_current_points(ws_url):
    t = Talk(ws_url, config([EARLY]))
    sid = t.until("session")["session_id"]
    t.until("ready")
    t.ws.send(json.dumps({"type": "points", "points": [{"key": "b0", "text": EARLY}, {"key": None, "text": NEVER}]}))
    t.until("status")
    t.drop()
    t2 = Talk(ws_url, resume=sid)
    t2.until("resumed")
    assert [p["text"] for p in t2.until("status")["points"]] == [EARLY, NEVER]
    t2.send_pcm(speech(2))
    assert t2.stop()["report"]["bullets"] == [EARLY, NEVER]


def test_a_second_connection_replaces_a_half_open_one(ws_url):
    t = Talk(ws_url, config([EARLY]))
    sid = t.until("session")["session_id"]
    t.until("ready")
    t.send_pcm(speech(3))
    t2 = Talk(ws_url, resume=sid)  # the old socket was never closed
    assert t2.until("resumed")["received"] == 3 * SR
    with pytest.raises((ConnectionClosed, OSError, TimeoutError)):  # the old one is shut by the server
        for _ in range(50):
            t.recv(1)
    t2.send_pcm(speech(2))
    assert t2.stop()["report"]["audio_s"] == 5.0


def test_resume_of_an_unknown_session(ws_url):
    t = Talk(ws_url, resume="2026-01-01_00-00-00_mic_dead")
    m = t.until("error")
    assert m["code"] == "unknown_session"


def test_session_finishes_when_the_browser_stays_away(ws_url, monkeypatch):
    monkeypatch.setattr(settings, "resume_grace_s", 1)
    t = Talk(ws_url, config([EARLY]))
    sid = t.until("session")["session_id"]
    t.until("ready")
    t.send_pcm(speech(12))
    time.sleep(0.3)
    t.drop()
    wait_for(lambda: sid not in services.live, 15)
    back = Talk(ws_url, resume=sid).until("done")  # comes back later: gets the saved result
    assert back["report"]["id"] == sid and back["report"]["audio_s"] == 12.0


def test_stop_twice_is_harmless(ws_url):
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(5))
    t.ws.send(json.dumps({"type": "stop"}))
    t.ws.send(json.dumps({"type": "stop"}))
    assert t.until("done", 30)["report"]["audio_s"] == 5.0


def test_audio_after_stop_is_ignored(ws_url):
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(4))
    t.ws.send(json.dumps({"type": "stop"}))
    t.send_pcm(speech(4))
    assert t.until("done")["report"]["audio_s"] <= 8.0


def test_a_talk_without_audio_is_not_saved(ws_url, base):
    before = len(get(base, "/api/sessions").json()["sessions"])
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    assert t.stop()["report"] is None
    assert len(get(base, "/api/sessions").json()["sessions"]) == before


def test_no_points_is_an_error(ws_url):
    err = Talk(ws_url, config(["  ", ""])).until("error")
    assert err["code"] == "no_points"
    assert err["message"] == "A talk needs at least one point."  # English, from locales/en.json


def test_rest_errors_carry_a_code(base):
    r = get(base, "/api/sessions/nope")
    assert r.status_code == 404
    assert r.json() == {"detail": "This session does not exist (any more).", "code": "not_found"}


def test_upload_backlog_is_cut_into_pieces_and_judged_along(ws_url, monkeypatch, stt):
    """75 s at once: transcribed in pieces of <= 28 s, judged between them, so with a
    40 s judge window no text is skipped."""
    monkeypatch.setattr(settings, "judge_window_s", 40)
    t = Talk(ws_url, config([EARLY, LATER, LATE, NEVER], mode="upload"))
    t.until("ready")
    t.send_pcm(speech(75))
    r = t.stop()["report"]
    assert max(stt.calls) <= CATCHUP_CHUNK_S + 0.1
    assert len(stt.calls) >= 3
    assert [r["status"][f"b{i}"]["status"] for i in range(4)] == ["explained"] * 3 + ["not_addressed"]
    assert len(r["judge_runs"]) >= 3
    assert all(v["at"] <= 75 for v in r["status"].values() if v["at"] is not None)


def test_a_full_gpu_does_not_stop_the_talk(ws_url, stt):
    stt.fill_gpu()  # stays full until free_gpu(), however slow the machine is
    wait_for(lambda: services.stt.state == "gpu_full", 8)  # the app learns it from the service
    t = Talk(ws_url, config([EARLY, LATER]))
    ready = t.until("ready", 5)
    assert ready["stt"] == "gpu_full"  # recording starts anyway
    t.send_pcm(speech(30))
    tick = t.until("tick", 5)
    while tick["backlog_s"] == 0:  # the first tick may predate the audio
        tick = t.until("tick", 5)
    assert tick["stt"] == "gpu_full" and tick["backlog_s"] > 0
    stt.free_gpu()
    r = t.stop()["report"]  # caught up once Whisper loaded
    assert services.stt.state == "ready"
    assert [r["status"][f"b{i}"]["status"] for i in range(2)] == ["explained", "explained"]


def test_a_failed_transcription_is_retried(ws_url, stt):
    stt.fail_next_transcribe = 1
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(15))
    assert t.until("error", 20)["code"] == "stt_failed"
    r = t.stop()["report"]
    assert r["status"]["b0"]["status"] == "explained"
    assert len(r["segments"]) >= 1


def test_summary_pauses_while_a_talk_runs(ws_url, base, ollama):
    ollama.summary_delay = 0.05  # ~2 s per summary
    a = Talk(ws_url, config([EARLY]))
    a.until("ready")
    a.send_pcm(speech(12))
    sid = a.stop()["report"]["id"]
    wait_for(lambda: ollama.active_streams > 0)
    b = Talk(ws_url, config([EARLY]))  # the next talk starts
    b.until("ready")

    def paused():
        x = get(base, f"/api/sessions/{sid}/summary").json()
        return x if x["state"] == "running" and x["stage"].startswith("paused") else None

    x = wait_for(paused)
    assert x["stage"] == "paused while a talk is running" and x["step"] == "paused"  # step: what the browser translates
    wait_for(lambda: ollama.active_streams == 0, 3)  # the request was really stopped
    b.send_pcm(speech(5))
    b.stop()
    done = wait_for(lambda: get(base, f"/api/sessions/{sid}/summary").json()["state"] == "done", 30)
    assert done


def test_a_talk_the_browser_left_does_not_hold_the_summary(ws_url, base):
    a = Talk(ws_url, config([EARLY]))  # the page is reloaded mid-talk: no stop, no resume
    a_id = a.until("session")["session_id"]
    a.until("ready")
    a.send_pcm(speech(3))
    a.drop()
    b = Talk(ws_url, config([EARLY]))
    b.until("ready")
    b.send_pcm(speech(10))
    sid = b.stop()["report"]["id"]
    assert a_id in services.live  # still waiting for its browser (RESUME_GRACE_S)
    assert wait_for(lambda: get(base, f"/api/sessions/{sid}/summary").json()["state"] == "done", 30)


def test_summary_can_be_cancelled_and_restarted(ws_url, base, ollama):
    ollama.summary_delay = 0.1
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(10))
    sid = t.stop()["report"]["id"]
    wait_for(lambda: get(base, f"/api/sessions/{sid}/summary").json().get("partial"))
    assert httpx.post(f"{base}/api/sessions/{sid}/summary/cancel").json()["ok"]
    wait_for(lambda: get(base, f"/api/sessions/{sid}/summary").json()["state"] == "cancelled")
    ollama.summary_delay = 0.0
    httpx.post(f"{base}/api/sessions/{sid}/summary")
    wait_for(lambda: get(base, f"/api/sessions/{sid}/summary").json()["state"] == "done")


def test_keep_text_only_then_delete(ws_url, base):
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(8))
    sid = t.stop()["report"]["id"]
    assert get(base, f"/api/sessions/{sid}/audio").status_code == 200
    assert httpx.post(f"{base}/api/sessions/{sid}/keep", json={"audio": False}).json()["has_audio"] is False
    assert get(base, f"/api/sessions/{sid}/audio").status_code == 404
    assert get(base, f"/api/sessions/{sid}").json()["segments"]  # text stays
    assert httpx.delete(f"{base}/api/sessions/{sid}").json()["ok"]
    assert get(base, f"/api/sessions/{sid}").status_code == 404
    assert not (services.reports.dir / f"{sid}.json").exists()
    assert all(s["id"] != sid for s in get(base, "/api/sessions").json()["sessions"])


def test_search_finds_transcript_words(ws_url, base):
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(10))
    sid = t.stop()["report"]["id"]
    [row] = [s for s in get(base, "/api/sessions?q=ollegin").json()["sessions"] if s["id"] == sid]
    assert row["hits"][0]["where"] == "transcript" and row["hits"][0]["at"] >= 0
    assert "Kollegin" in row["hits"][0]["text"]
    assert get(base, "/api/sessions?q=" + "x" * 201).status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        "/api/sessions/..%2F..%2Fetc%2Fpasswd",
        "/api/sessions/a.b",
        "/api/sessions/nope/audio",
        "/api/sessions/nope/summary",
    ],
)
def test_unknown_or_unsafe_ids_are_404(base, path):
    assert get(base, path).status_code == 404


@pytest.fixture
def web_build(tmp_path, monkeypatch):
    """A tiny stand-in for web/build, so these tests do not need Node."""
    (tmp_path / "_app" / "immutable").mkdir(parents=True)
    (tmp_path / "200.html").write_text("<!doctype html><title>app</title>" + "x" * 2000)
    (tmp_path / "_app" / "immutable" / "app.abc123.js").write_text("console.log(1);" * 200)
    (tmp_path / "favicon.svg").write_text("<svg/>")
    monkeypatch.setattr(settings, "web_dir", tmp_path)
    return tmp_path


def test_web_app_routes_cache_and_gzip(base, web_build):
    # app routes get the shell, revalidated on every load
    for path in ["/", "/history", "/history/2026-11-16_20-28-22_mic_ab12", "/some/future/page"]:
        r = get(base, path)
        assert r.status_code == 200 and "<title>app</title>" in r.text
        assert r.headers["cache-control"] == "no-cache"
    # hashed assets are cached for good, and compressed
    r = httpx.get(base + "/_app/immutable/app.abc123.js", headers={"Accept-Encoding": "gzip"})
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["content-encoding"] == "gzip"
    assert get(base, "/favicon.svg").headers["cache-control"] == "no-cache"
    # missing assets and unknown API paths are 404, not the shell; nothing escapes the build folder
    for path in ["/_app/immutable/gone.js", "/api/nope", "/api", "/..%2f..%2fetc/passwd"]:
        r = get(base, path)
        assert r.status_code == 404 or "<title>app</title>" in r.text, path
        assert "root:" not in r.text


def test_audio_is_never_gzipped(ws_url, base):
    t = Talk(ws_url, config(["x"]))
    t.until("ready")
    t.send_pcm(speech(3))
    sid = t.stop()["report"]["id"]
    r = httpx.get(f"{base}/api/sessions/{sid}/audio", headers={"Accept-Encoding": "gzip", "Range": "bytes=0-99"})
    assert r.status_code == 206 and "content-encoding" not in r.headers


def test_without_a_build_the_page_says_so(base, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "web_dir", tmp_path / "missing")
    r = get(base, "/history")
    assert r.status_code == 503 and "npm run build" in r.text


def test_a_missing_judge_model_is_pulled_with_progress(base, ollama):
    import asyncio

    from talkcheck.services.ollama import Ollama

    ollama.models.remove("qwen3:8b")
    pulls = ollama.pulls

    async def go():
        async with httpx.AsyncClient() as c:
            o = Ollama(c)
            task = asyncio.create_task(o.ensure_model(every_s=0.1))
            seen = set()
            while not task.done():
                seen.add((await o.model_state(), o.pull_message()))
                await asyncio.sleep(0.05)
            await task
            assert await o.has_model()
            await o.ensure_model()  # there now: nothing to do
            return seen

    try:
        seen = asyncio.run(go())
    finally:
        if "qwen3:8b" not in ollama.models:
            ollama.models.append("qwen3:8b")
    assert ollama.pulls == pulls + 1
    assert ("pulling", "33 %") in seen or ("pulling", "66 %") in seen  # progress is shown
    # the start page's status light learns it from /api/status
    services.ollama.pulling = {"done": 1, "total": 4}
    try:
        s = get(base, "/api/status").json()
    finally:
        services.ollama.pulling = None
    assert s["judge"] == "pulling" and s["judge_message"] == "25 %"


# ---------------------------------------------------------------- saved point lists (global, on the server)
def test_saved_lists_api(base):
    url = base + "/api/lists"
    assert get(base, "/api/lists").json() == {"lists": []}
    r = httpx.post(url, json={"name": " Quartal ", "points": ["A: eins", " ", "B:  zwei"], "target_min": 12})
    assert r.status_code == 201
    a = r.json()
    assert (a["name"], a["points"], a["target_min"]) == ("Quartal", ["A: eins", "B: zwei"], 12)
    assert a["id"] and a["updated"]
    # a taken name, an empty list, an unknown id: answered with a code the browser translates
    r = httpx.post(url, json={"name": "quartal", "points": ["x"]})
    assert r.status_code == 409 and r.json()["code"] == "list_exists"
    assert httpx.post(url, json={"name": "X", "points": [" "]}).status_code == 422
    r = httpx.put(f"{url}/nope", json={"name": "X", "points": ["x"]})
    assert r.status_code == 404 and r.json()["code"] == "list_not_found"
    # rename and update in place
    r = httpx.put(f"{url}/{a['id']}", json={"name": "Q4", "points": ["neu"], "target_min": None})
    assert r.json()["name"] == "Q4" and r.json()["points"] == ["neu"] and r.json()["target_min"] is None
    # "Update": same id and name, new points, a new time stamp, and still only one list
    a["updated"] = "2000-01-01T00:00:00+00:00"
    settings.lists_path.write_text(json.dumps({"version": 1, "lists": [{**a, "name": "Q4", "points": ["neu"]}]}))
    r = httpx.put(f"{url}/{a['id']}", json={"name": "Q4", "points": ["neu", "dazu"], "target_min": 30})
    u = r.json()
    assert r.status_code == 200 and u["id"] == a["id"] and u["name"] == "Q4"
    assert (u["points"], u["target_min"]) == (["neu", "dazu"], 30) and u["updated"] > a["updated"]
    assert get(base, "/api/lists").json()["lists"] == [u]
    # back, for the import below
    httpx.put(f"{url}/{a['id']}", json={"name": "Q4", "points": ["neu"], "target_min": None})
    # import: a copy is skipped, a new list goes first; rename keeps both of two different lists
    r = httpx.post(f"{url}/import", json={"lists": [{"name": "Q4", "points": ["neu"]}, {"name": "B", "points": ["b"]}]})
    assert r.json()["added"] == 1 and [x["name"] for x in r.json()["lists"]] == ["B", "Q4"]
    r = httpx.post(f"{url}/import", json={"lists": [{"name": "B", "points": ["other"]}], "on_conflict": "rename"})
    assert [x["name"] for x in r.json()["lists"]] == ["B (2)", "B", "Q4"]
    # on disk in the data directory: a restart (a new store on the same file) keeps them
    from talkcheck.protocol import MAX_LISTS
    from talkcheck.storage import SavedLists

    assert [x["name"] for x in SavedLists(settings.lists_path, MAX_LISTS).all()] == ["B (2)", "B", "Q4"]
    assert httpx.delete(f"{url}/{a['id']}").json() == {"ok": True}
    assert httpx.delete(f"{url}/{a['id']}").json()["code"] == "list_not_found"
    assert [x["name"] for x in get(base, "/api/lists").json()["lists"]] == ["B (2)", "B"]


def test_answers_during_and_after_a_talk(ws_url, base):
    t = Talk(ws_url, config([EARLY, NEVER]))
    t.until("ready")
    t.ws.send(json.dumps({"type": "answer", "key": "b1", "text": "Sechs"}))
    t.ws.send(json.dumps({"type": "answer", "key": "b1", "text": "Sechs Leute, Quokkateam"}))
    t.ws.send(json.dumps({"type": "answer", "key": "b1", "text": "x" * 5001}))
    assert t.until("error")["code"] == "invalid_message"
    t.send_pcm(speech(5))
    r = t.stop()["report"]
    t.close()
    assert r["answers"] == {"b1": "Sechs Leute, Quokkateam"}
    url = f"{base}/api/sessions/{r['id']}"
    assert [s["id"] for s in get(base, "/api/sessions?q=Quokkateam").json()["sessions"]] == [r["id"]]
    assert httpx.put(f"{url}/answers/b1", json={"text": ""}).json()["answers"] == {}
    changed = httpx.put(f"{url}/answers/b1", json={"text": "Sieben Leute"}).json()  # a new answer ticks
    assert changed["answers"] == {"b1": "Sieben Leute"} and changed["status"]["b1"]["status"] == "explained"
    assert get(base, f"/api/sessions/{r['id']}").json()["answers"] == {"b1": "Sieben Leute"}
    assert httpx.put(f"{url}/answers/b7", json={"text": "x"}).status_code == 404
    wait_for(lambda: get(base, f"/api/sessions/{r['id']}/summary").json()["state"] == "done")
    assert get(base, f"/api/sessions/{r['id']}").json()["answers"] == {"b1": "Sieben Leute"}  # the summary kept it


def test_a_session_gets_a_name(ws_url, base):
    t = Talk(ws_url, config([EARLY]))
    t.until("ready")
    t.send_pcm(speech(5))
    sid = t.stop()["report"]["id"]
    t.close()
    url = f"{base}/api/sessions/{sid}"
    assert (
        httpx.put(f"{url}/name", json={"name": "  Gespräch \n Zebrafink AG "}).json()["name"] == "Gespräch Zebrafink AG"
    )
    [row] = get(base, "/api/sessions?q=Zebrafink").json()["sessions"]
    assert (row["id"], row["name"]) == (sid, "Gespräch Zebrafink AG")
    wait_for(lambda: get(base, f"/api/sessions/{sid}/summary").json()["state"] == "done")
    assert get(base, f"/api/sessions/{sid}").json()["name"] == "Gespräch Zebrafink AG"  # the summary kept it
    assert httpx.put(f"{url}/name", json={"name": "x" * 101}).status_code == 422
    assert httpx.put(f"{url}/name", json={"name": ""}).json()["name"] == ""
    assert httpx.put(f"{base}/api/sessions/nope/name", json={"name": "x"}).status_code == 404
