#!/usr/bin/env python3
"""Stream a long WAV into a running talkcheck at real time and log every server message.

Usage: run.py hour.wav bullets.txt OUT.jsonl [url]   (url default wss://localhost:8443/ws)
Reads the WAV piece by piece (never all of it), sends 250 ms every 250 ms by the wall clock,
and writes one JSON line per server message with `t` = seconds of audio sent so far.
Needs: websockets. The session is saved with mode "replay" and without audio.
"""

import asyncio
import json
import ssl
import sys
import time
import wave
from pathlib import Path

import websockets

STEP = 4000  # samples: 250 ms


async def main(wav, bullets_file, out, url="wss://localhost:8443/ws"):
    bullets = [b.strip() for b in Path(bullets_file).read_text().splitlines() if b.strip()]  # noqa: ASYNC240
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    sent = 0
    with wave.open(wav) as w, open(out, "w") as log:  # noqa: ASYNC230 - a CLI tool, nothing else runs here
        total = w.getnframes()

        def note(m):
            log.write(json.dumps({"t": round(sent / 16000, 2), "wall": round(time.time(), 2), **m}) + "\n")
            log.flush()

        async with websockets.connect(url, ssl=ctx, max_size=None, ping_interval=20) as ws:
            await ws.send(json.dumps({"bullets": bullets, "language": "de", "keep_audio": False, "mode": "replay"}))
            while (m := json.loads(await ws.recv()))["type"] != "ready":
                note(m)
            note(m)

            async def feed():
                nonlocal sent
                t0 = time.time()
                while sent < total:
                    await ws.send(w.readframes(STEP))
                    sent = min(total, sent + STEP)
                    await asyncio.sleep(max(0, t0 + sent / 16000 - time.time()))
                await ws.send(json.dumps({"type": "stop"}))

            feeder = asyncio.create_task(feed())
            async for raw in ws:
                m = json.loads(raw)
                if m["type"] == "transcript":
                    m["segments"] = m["segments"][-2:]
                note(m)
                if m["type"] == "done":
                    break
            await feeder


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
