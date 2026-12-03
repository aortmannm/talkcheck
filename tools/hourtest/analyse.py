#!/usr/bin/env python3
"""Evaluate a 1-hour run: ticks against truth.json, judge and Whisper over time, machine samples.
Usage: analyse.py RUN_DIR   (needs truth.json, messages.jsonl, machine.jsonl)"""

import json
import statistics as st
import sys
from pathlib import Path

RANK = {"not_addressed": 0, "announced_for_later": 1, "mentioned": 2, "explained": 3}
SYM = {"not_addressed": "☐", "announced_for_later": "⏳", "mentioned": "🟡", "explained": "✅"}

d = Path(sys.argv[1])
truth = json.loads((d / "truth.json").read_text())
msgs = [json.loads(x) for x in (d / "messages.jsonl").read_text().splitlines()]
bullets = [b for b in (d / "bullets.txt").read_text().splitlines() if b]

# status changes per point, by audio time t
changes, prev = {}, {f"b{i}": "not_addressed" for i in range(len(bullets))}
for m in msgs:
    if m["type"] != "status":
        continue
    for k, v in m["status"].items():
        if v["status"] != prev.get(k):
            changes.setdefault(int(k[1:]), []).append((m["t"], v["status"], v.get("quote", "")))
            prev[k] = v["status"]
done = next((m for m in msgs if m["type"] == "done"), None)
final = {int(k[1:]): v["status"] for k, v in (done["report"]["status"] if done else {}).items()}

print("## Points: truth -> what the app showed (s after the sentence ended)\n")
print("| # | Point | Sentence (min) | Expected | Shown | Delay | Final | ok |")
print("|---|---|---|---|---|---|---|---|")
wrong = 0
for e in [x for x in truth["events"] if "point" in x]:
    p = e["point"]
    later = [c for c in changes.get(p, []) if c[0] >= e["start"] - 1]
    # the first change after this sentence, before the next scripted sentence for the same point
    nxt = min([x["start"] for x in truth["events"] if x.get("point") == p and x["start"] > e["start"]], default=1e9)
    hit = [c for c in later if c[0] < nxt]
    shown = hit[0] if hit else None
    delay = f"{shown[0] - e['end']:.1f}" if shown else "–"
    bad = any(c[1] not in e["allowed"] and RANK[c[1]] > max(RANK[a] for a in e["allowed"]) for c in hit)
    wrong += bad
    print(
        f"| b{p} | {bullets[p][:38]} | {e['start'] / 60:.1f} | {e['kind']} | "
        f"{SYM[shown[1]] if shown else '–'} | {delay} | "
        f"{SYM.get(final.get(p), '?')} | {'❌' if bad else '✓'} |"
    )
for p, allowed in truth["final"].items():
    allowed = allowed if isinstance(allowed, list) else [allowed]
    if final.get(int(p)) not in allowed:
        print(f"\nFINAL WRONG b{p}: {final.get(int(p))}, expected {allowed}; changes {changes.get(int(p))}")
        wrong += 1
early = [
    (p, c)
    for p, cs in changes.items()
    for c in cs
    if not any(e.get("point") == p and c[0] >= e["start"] - 1 for e in truth["events"])
]
for p, c in early:
    print(f"\nTICK BEFORE ANY SENTENCE b{p}: {c}")
    wrong += 1
print(f"\nwrong calls: {wrong}")

print("\n## Over the hour (per 10 min of audio)\n")
print("| min | judge passes | judge s med/max | Whisper s med/max | backlog max s |")
print("|---|---|---|---|---|")
for lo in range(0, 61, 10):
    js = [m["judge_s"] for m in msgs if m["type"] == "status" and lo * 60 <= m["t"] < (lo + 10) * 60]
    ss = [m["stt_s"] for m in msgs if m["type"] == "transcript" and lo * 60 <= m["t"] < (lo + 10) * 60]
    bl = [m["backlog_s"] for m in msgs if m["type"] in ("transcript", "tick") and lo * 60 <= m["t"] < (lo + 10) * 60]
    if js or ss:
        print(
            f"| {lo}-{lo + 10} | {len(js)} | {st.median(js) if js else 0:.1f} / {max(js, default=0):.1f} | "
            f"{st.median(ss) if ss else 0:.2f} / {max(ss, default=0):.2f} | {max(bl, default=0):.1f} |"
        )
errs = [m for m in msgs if m["type"] == "error"]
print(f"\nerrors: {len(errs)} {[e.get('message', '')[:80] for e in errs[:5]]}")

ms = [json.loads(x) for x in (d / "machine.jsonl").read_text().splitlines() if x.startswith("{")]
if ms:
    loads = [m["load"] for m in ms]
    gpu = [list(map(float, m["gpu"].split(","))) for m in ms]
    unloaded = [round(m["t"] - ms[0]["t"]) for m in ms if not (m["ollama"] or {}).get("models")]
    gmem = f"{min(g[1] for g in gpu):.0f}-{max(g[1] for g in gpu):.0f} MiB"
    print(
        f"\nmachine: {len(ms)} samples; load avg med {st.median(loads):.1f} max {max(loads):.1f}; "
        f"RAM available min {min(m['mem_avail_mb'] for m in ms)} MB; "
        f"GPU util med {st.median(g[0] for g in gpu):.0f}%, memory {gmem}, temp max {max(g[2] for g in gpu):.0f} C; "
        f"judge model not loaded at s {unloaded}"
    )
    print("containers first/last:", ms[0]["containers"], "|", ms[-1]["containers"])
if done and done["report"]:
    r = done["report"]
    print(
        f"\nreport: audio {r['audio_s']} s, {len(r['segments'])} segments, {len(r['judge_runs'])} judge runs, "
        f"reconnects {r['reconnects']}, JSON {len(json.dumps(r)) / 1024:.0f} KB"
    )
