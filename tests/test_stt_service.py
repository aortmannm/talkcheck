"""The Whisper service (stt/server.py) on its own, with a fake model: its OpenAI-compatible
API, the GPU-full behaviour and the API key."""

import io
import wave

import pytest
from conftest import speech, wait_for
from fakes import FakeStt
from fastapi.testclient import TestClient


def wav(seconds):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(speech(seconds))
    return buf.getvalue()


@pytest.fixture
def svc():
    fake = FakeStt()
    with TestClient(fake.app) as client:  # runs the lifespan: the model loads at start
        wait_for(lambda: client.get("/status").json()["state"] == "ready", 5)
        client.fake = fake
        yield client


def post(client, audio, **form):
    return client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", audio, "audio/wav")},
        data={"model": "large-v3-turbo", **form},
    )


def test_verbose_json_like_openai(svc):
    r = post(svc, wav(4), response_format="verbose_json", language="de", prompt="Glossar")
    assert r.status_code == 200
    body = r.json()
    assert body["task"] == "transcribe" and body["language"] == "de" and body["duration"] == 4.0
    seg = body["segments"][0]
    assert {"id", "start", "end", "text", "no_speech_prob"} <= seg.keys()
    assert body["text"].startswith("Guten Morgen")
    assert svc.fake.prompts == ["Glossar"]


def test_json_and_text_formats(svc):
    assert post(svc, wav(2)).json().keys() == {"text"}
    r = post(svc, wav(2), response_format="text")
    assert r.headers["content-type"].startswith("text/plain") and r.text


def test_garbage_is_a_400(svc):
    pytest.importorskip("faster_whisper")  # non-WAV input is decoded with PyAV
    assert post(svc, b"not audio at all").status_code == 400


def test_full_gpu_is_a_503_with_the_reason_and_recovers(svc):
    svc.fake.fill_gpu()
    wait_for(lambda: svc.get("/status").json()["state"] == "gpu_full", 5)
    r = post(svc, wav(2))
    assert r.status_code == 503 and r.json()["error"]["type"] == "gpu_full"
    assert "GPU memory is full" in r.json()["error"]["message"]
    svc.fake.free_gpu()
    wait_for(lambda: svc.get("/status").json()["state"] == "ready", 10)  # retried every WHISPER_RETRY_S
    assert post(svc, wav(2)).status_code == 200


def test_api_key(monkeypatch):
    fake = FakeStt()
    monkeypatch.setattr(fake.server, "API_KEY", "s3cret")
    with TestClient(fake.app) as client:
        wait_for(lambda: client.get("/status").json()["state"] == "ready", 5)
        assert post(client, wav(1)).status_code == 401
        ok = client.post(
            "/v1/audio/transcriptions",
            files={"file": ("a.wav", wav(1), "audio/wav")},
            headers={"Authorization": "Bearer s3cret"},
        )
        assert ok.status_code == 200
        assert client.get("/health").status_code == 200  # liveness needs no key


def test_cpu_by_default_gpu_with_one_setting():
    config = FakeStt().server.config
    assert config({}) == ("cpu", "small", "int8", 4)
    assert config({"WHISPER_DEVICE": "cuda"}) == ("cuda", "large-v3-turbo", "int8_float16", 4)
    assert config({"WHISPER_MODEL": "medium", "WHISPER_CPU_THREADS": "6"}) == ("cpu", "medium", "int8", 6)
    assert config({"WHISPER_MODEL": "", "WHISPER_COMPUTE_TYPE": ""}) == (
        "cpu",
        "small",
        "int8",
        4,
    )  # compose passes empties


def test_out_of_memory_on_the_cpu_is_an_error_not_a_full_gpu(monkeypatch):
    fake = FakeStt()
    fake.gpu_full = True
    with TestClient(fake.app) as client:
        wait_for(lambda: client.get("/status").json()["state"] != "loading", 5)
        assert client.get("/status").json()["state"] == "error"
