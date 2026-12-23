#!/usr/bin/env python3
"""The README's demo GIF: points ticking themselves during a short, invented talk.

    uv run tools/demo_gif.py            # writes docs/demo.gif (needs ffmpeg and the built web app)

Runs the real app with the fake models from tests/fakes.py in a temporary data folder. The
fake Whisper hands out LINES, one per piece of audio, and the fake judge matches words, so
the points are worded from those lines. The ticks therefore come faster than with real models:
say so wherever the GIF is shown.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "demo.gif"
SIZE = {"width": 900, "height": 640}
FPS = 5
LINES = [
    "Welcome everyone. Our garden has forty beds and sixty people on the waiting list.",
    "The water bill doubled last summer. I'll say more about the budget later.",
    "Here is the plan. We dig twelve new plots in March, behind the shed.",
    "Two rain barrels on the roof cut our water costs by a third.",
    "Now the budget. The plots cost nine hundred euros, and the city pays half.",
    "Next step, please sign up for the build day. The sheet is at the door.",
]
POINTS = [
    "Waiting list: sixty people, forty beds",
    "Plan: twelve new plots in March",
    "Rain barrels cut water costs",
    "Budget: nine hundred euros, city pays half",
    "Next step: sign up, build day",
]


class ScriptModel:
    """Stands in for faster_whisper.WhisperModel: the next line of the talk for every piece."""

    def __init__(self):
        self.left = list(LINES)

    def transcribe(self, audio, language=None, **_kw):
        dur = len(audio) / 16000
        text = " " + self.left.pop(0) if self.left else ""
        segs = [SimpleNamespace(start=0.0, end=dur, text=text, no_speech_prob=0.01, avg_logprob=-0.2)] if text else []
        return iter(segs), SimpleNamespace(language=language or "en")


def start_app(data: str) -> str:
    os.environ["DATA_DIR"] = data
    sys.path[:0] = [str(ROOT / "app"), str(ROOT / "tests")]
    from fakes import FakeOllama, FakeStt, ServerThread

    stt, ollama = FakeStt(), FakeOllama()
    stt.server.load_model = ScriptModel
    ollama.judge_delay = 1.0
    os.environ["WHISPER_URL"] = f"http://127.0.0.1:{ServerThread(stt.app).start().port}"
    os.environ["OLLAMA_URL"] = f"http://127.0.0.1:{ServerThread(ollama.app).start().port}"
    from talkcheck.main import app  # reads the environment set above

    return f"http://127.0.0.1:{ServerThread(app).start().port}"  # localhost needs no HTTPS for the microphone


def record(url: str, frames: Path) -> list[tuple[Path, float]]:
    """Screenshots from the start screen until every point is ticked, each with its time."""
    from playwright.sync_api import sync_playwright

    shots: list[tuple[Path, float]] = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        p = b.new_context(viewport=SIZE, permissions=["microphone"], color_scheme="dark", locale="en-US").new_page()

        def shoot(seconds=None, until=None, limit=90):
            t0 = time.time()
            while time.time() - t0 < (seconds or limit):
                t = time.time()
                f = frames / f"{len(shots):04}.png"
                p.screenshot(path=f)
                shots.append((f, t))
                if until and p.evaluate(until):
                    return
                time.sleep(max(0, 1 / FPS - (time.time() - t)))
            if until:
                raise SystemExit("not every point was ticked: do LINES and POINTS still fit together?")

        p.goto(url)
        p.wait_for_selector("html[data-ready]", state="attached")
        for t in POINTS:
            p.fill("#addPoint", t)
            p.press("#addPoint", "Enter")
        p.get_by_text("English", exact=True).first.click()
        p.wait_for_function("document.querySelector('#barText').textContent.startsWith('Ready')", timeout=20000)
        p.evaluate("document.activeElement.blur(); window.scrollTo(0, 0)")
        shoot(seconds=2.5)
        p.click("#start")
        shoot(until=f"document.querySelectorAll('#points li.explained').length === {len(POINTS)}")
        shoot(seconds=3)
        b.close()
    return shots


def main():
    if not (ROOT / "web" / "build" / "200.html").exists():
        subprocess.run(["npm", "run", "build"], cwd=ROOT / "web", check=True)
    with tempfile.TemporaryDirectory() as tmp:
        url = start_app(str(Path(tmp) / "data"))
        shots = record(url, Path(tmp))
        ends = [t for _, t in shots[1:]] + [shots[-1][1] + 1 / FPS]
        concat = Path(tmp) / "frames.txt"
        concat.write_text(
            "".join(f"file '{f}'\nduration {end - t:.3f}\n" for (f, t), end in zip(shots, ends, strict=True))
        )
        palette = f"fps={FPS},split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-vf", palette, str(OUT)],
            check=True,
        )
        print(f"wrote {OUT.relative_to(ROOT)}: {ends[-1] - shots[0][1]:.0f} s, {OUT.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
