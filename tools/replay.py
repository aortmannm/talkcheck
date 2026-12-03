#!/usr/bin/env python3
"""Replay a 16 kHz mono WAV against a running talkcheck server and print every tick.

Usage: replay.py talk.wav bullets.txt [speed] [language] [url] [--drop AT:FOR]
  speed     1 = real time (default 20)
  url       default wss://localhost:8443/ws
  --drop    cut the connection AT seconds into the audio for FOR seconds, like a
            WLAN dropout; audio keeps "recording" meanwhile and is resent on resume.
            Repeatable.
Needs: pip install websockets"""

import asyncio
import json
import ssl
import sys
import wave
from pathlib import Path

import websockets


async def main(wav, bullets_file, speed=20.0, lang="de", url="wss://localhost:8443/ws", drops=(), log=print):
    """Returns the final report (None if nothing was recorded)."""
    bullets = [line.strip() for line in Path(bullets_file).read_text().splitlines() if line.strip()]  # noqa: ASYNC240
    with wave.open(wav) as w:  # noqa: ASYNC230 - a CLI tool, nothing else runs in this loop
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        pcm = w.readframes(w.getnframes())
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    drops = sorted(drops)
    st = {"captured": 0, "sent": 0, "id": None, "done": False, "t0": None}
    step = 8000  # 250 ms of Int16 audio

    async def capture():
        """The 'microphone': audio becomes available at the chosen speed, connected or not."""
        while st["captured"] < len(pcm):
            await asyncio.sleep(0.25 / speed)
            st["captured"] = min(len(pcm), st["captured"] + step)

    cap = None
    while not st["done"]:
        kw = {"ssl": ctx} if url.startswith("wss") else {}
        async with websockets.connect(url, max_size=None, **kw) as ws:
            if st["id"]:
                await ws.send(json.dumps({"type": "resume", "session_id": st["id"]}))
            else:
                await ws.send(json.dumps({"bullets": bullets, "language": lang, "keep_audio": False, "mode": "replay"}))
            # wait until the server wants audio
            while True:
                m = json.loads(await ws.recv())
                if m["type"] == "session":
                    st["id"] = m["session_id"]
                elif m["type"] == "ready":
                    break
                elif m["type"] == "resumed":
                    log(
                        f"RESUMED at {st['captured'] / 32000:.1f}s audio: server had {m['received'] / 16000:.1f}s, "
                        f"resending {(st['captured'] - m['received'] * 2) / 32000:.1f}s"
                    )
                    st["sent"] = m["received"] * 2
                    if m["ready"]:
                        break
                elif m["type"] == "done":
                    st["done"] = True
                    st["report"] = m["report"]
                    report(m["report"], log)
                    if cap:
                        cap.cancel()
                    return st["report"]
                elif m["type"] != "tick":
                    log(m)
            if cap is None:
                cap = asyncio.create_task(capture())

            async def feed():
                stop_sent = False
                while True:
                    if drops and st["captured"] / 32000 >= drops[0][0]:
                        at, dur = drops.pop(0)
                        log(f"DROP at {at}s for {dur}s")
                        ws.transport.abort()  # like the WLAN going away: no close handshake
                        return dur
                    if st["sent"] < st["captured"]:
                        chunk = pcm[st["sent"] : min(st["captured"], st["sent"] + step)]
                        await ws.send(chunk)
                        st["sent"] += len(chunk)
                    elif st["captured"] >= len(pcm) and not stop_sent:
                        await ws.send(json.dumps({"type": "stop"}))
                        stop_sent = True
                    else:
                        await asyncio.sleep(0.02)

            feeder = asyncio.create_task(feed())
            try:
                async for raw in ws:
                    m = json.loads(raw)
                    if m["type"] == "transcript":
                        last = m["segments"][-1]["text"] if m["segments"] else ""
                        log(f"STT {m['stt_s']}s/{m['chunk_s']}s backlog {m['backlog_s']}s :: {last}")
                    elif m["type"] == "status":
                        log(f"JUDGE {m['judge_s']}s", {k: v["status"] for k, v in m["status"].items()})
                    elif m["type"] == "done":
                        st["done"] = True
                        st["report"] = m["report"]
                        report(m["report"], log)
                        break
                    elif m["type"] != "tick":
                        log(m)
            except websockets.ConnectionClosed:
                pass
            if not st["done"]:
                # dropped on purpose (feeder returns the outage length) or by the server
                try:
                    dur = await asyncio.wait_for(asyncio.shield(feeder), 1)
                except (TimeoutError, websockets.ConnectionClosed):
                    dur = 1.0
                log(f"reconnecting in {dur}s (audio time)")
                await asyncio.sleep(dur / speed)
            feeder.cancel()
    if cap:
        cap.cancel()
    return st.get("report")


def report(r, log=print):
    if not r:
        log("done, nothing recorded")
        return
    for i, b in enumerate(r["bullets"]):
        v = r["status"][f"b{i}"]
        log(f"{v['status']:20} at={v['at']} lag={v['lag']} | {b} | {v['quote']}")
    if r.get("reconnects"):
        log(f"reconnects at {r['reconnects']}s, audio {r['audio_s']}s, session {r['id']}")


def cli():
    a = [x for x in sys.argv[1:] if not x.startswith("--drop")]
    drops = []
    for i, x in enumerate(sys.argv):
        if x == "--drop":
            at, dur = sys.argv[i + 1].split(":")
            drops.append((float(at), float(dur)))
            a.remove(sys.argv[i + 1])
    asyncio.run(
        main(
            a[0],
            a[1],
            float(a[2]) if len(a) > 2 else 20.0,
            a[3] if len(a) > 3 else "de",
            a[4] if len(a) > 4 else "wss://localhost:8443/ws",
            drops,
        )
    )


if __name__ == "__main__":
    cli()
