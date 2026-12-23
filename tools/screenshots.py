#!/usr/bin/env python3
"""README screenshots from the dev server (fake models, no real data).

    uv run tools/dev.py --port 8455 &
    uv run tools/screenshots.py https://127.0.0.1:8455     # writes docs/*.png

The fake Whisper "hears" examples/talk.txt and the fake judge matches words, so the points
below are worded from that talk: three get ticked, one is only mentioned, one stays open.
"""

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs"
URL = (sys.argv[1] if len(sys.argv) > 1 else "https://127.0.0.1:8444").rstrip("/")
POINTS = [
    "Jeden Monat zwei komplette Arbeitstage",
    "Strecke, die jede Nacht von selbst läuft",
    "Einmalig etwa fünf Personentage",
    "Risiko: Datenquelle ändert Format",
    "Nächster Schritt: Vorgehen beschließen",
]


def main():
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch(
            args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--ignore-certificate-errors"]
        )
        phone = dict(pw.devices["Pixel 7"])
        phone.pop("default_browser_type", None)
        ctx = b.new_context(**phone, permissions=["microphone"], color_scheme="dark", locale="en-US")
        p = ctx.new_page()
        p.goto(URL + "/")
        p.wait_for_selector("html[data-ready]", state="attached")
        for t in POINTS:
            p.fill("#addPoint", t)
            p.press("#addPoint", "Enter")
        p.fill("#target", "5")
        p.press("#target", "Tab")
        p.wait_for_function("document.querySelector('#barText').textContent.startsWith('Ready')", timeout=20000)
        # Tab moved the focus (and the scroll position) further down: show the screen from the top
        p.evaluate("document.activeElement.blur(); window.scrollTo(0, 0)")
        time.sleep(0.5)
        p.screenshot(path=OUT / "setup.png")
        p.click("#start")
        # the fake Whisper hands out examples/talk.txt; wait until the first points are ticked
        p.wait_for_function("document.querySelectorAll('#points li.explained').length >= 3", timeout=120000)
        p.click("#b4 .note")
        p.keyboard.type("Pilot in January, Anna decides")
        p.keyboard.press("Escape")
        time.sleep(1)
        p.screenshot(path=OUT / "live.png")
        p.click("#stop")
        p.wait_for_selector("#keepDlg[open]", timeout=60000)
        p.fill("#keepName", "Report project, kickoff")
        p.click('button[data-keep="text"]')
        sid = p.evaluate("talkcheck.rec.id")
        desk = b.new_context(viewport={"width": 1280, "height": 800}, color_scheme="light", locale="en-US")
        h = desk.new_page()
        h.goto(f"{URL}/history/{sid}")
        h.wait_for_selector("[data-testid=points-table]")
        h.wait_for_function("document.querySelector('#summary, body').textContent.includes('Summary')", timeout=30000)
        time.sleep(2)
        h.screenshot(path=OUT / "history.png")
        b.close()
    print("wrote", ", ".join(str(f.relative_to(ROOT)) for f in sorted(OUT.glob("*.png"))))


if __name__ == "__main__":
    main()
