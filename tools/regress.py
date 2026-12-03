#!/usr/bin/env python3
"""Replay regression on the GPU host: real models, real time, fixed expectations.

Usage: regress.py cases.json [more.json ...] [--url wss://localhost:8443/ws] [--out results.jsonl]

A cases file is a JSON list of
  {"name": "...", "wav": "path", "bullets": "path", "lang": "de",
   "drop": [25, 10],                         # optional: cut at 25 s audio for 10 s
   "expect": {"0": ["explained"], "4": ["mentioned", "announced_for_later"]},
   "max_lag_s": 30,                          # every point that ticked, sentence end -> tick
   "min_audio_ratio": 0.99}                  # report audio / wav length, catches lost audio
Paths are relative to --root (default: the repository). Exit code 1 if any case fails.
The private cases (your own recordings) belong in *.local.json, which git ignores.
"""

import argparse
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import replay  # noqa: E402


def check(case, r, wav_s):
    problems = []
    if not r:
        return ["no report"]
    for idx, allowed in case.get("expect", {}).items():
        got = r["status"][f"b{idx}"]["status"]
        if got not in allowed:
            problems.append(f"point {idx} ({r['bullets'][int(idx)][:40]}): {got}, expected {'/'.join(allowed)}")
    max_lag = case.get("max_lag_s")
    if max_lag is not None:
        for k, v in r["status"].items():
            if v["lag"] is not None and v["lag"] > max_lag:
                problems.append(f"point {k[1:]}: tick {v['lag']} s after the sentence, limit {max_lag} s")
    ratio = r["audio_s"] / wav_s if wav_s else 1
    if ratio < case.get("min_audio_ratio", 0.99):
        problems.append(f"audio {r['audio_s']} s of {wav_s:.1f} s arrived")
    return problems


async def run(cases, url, out):
    failed = 0
    for case in cases:
        with wave.open(str(case["wav"])) as w:
            wav_s = w.getnframes() / w.getframerate()
        drops = [tuple(case["drop"])] if case.get("drop") else []
        t0 = time.time()
        r = await replay.main(
            str(case["wav"]), str(case["bullets"]), 1.0, case.get("lang", "de"), url, drops, log=lambda *a: None
        )
        problems = check(case, r, wav_s)
        failed += bool(problems)
        lags = {k: v["lag"] for k, v in (r or {}).get("status", {}).items()}
        print(
            f"{'FAIL' if problems else 'ok  '} {case['name']}: "
            + " ".join(f"{r['status'][k]['status'][:4]}/{lags[k]}" for k in sorted(lags))
            if r
            else "no report"
        )
        for p in problems:
            print(f"     - {p}")
        if out:
            with open(out, "a") as f:  # noqa: ASYNC230 - a CLI tool, nothing else runs in this loop
                f.write(
                    json.dumps(
                        {
                            "case": case["name"],
                            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            "took_s": round(time.time() - t0),
                            "ok": not problems,
                            "problems": problems,
                            "status": {k: v["status"] for k, v in r["status"].items()} if r else None,
                            "lags": lags,
                        }
                    )
                    + "\n"
                )
    return failed


def load(paths, root):
    cases, base = [], Path(root)
    for p in paths:
        for c in json.loads(Path(p).read_text()):
            c["wav"], c["bullets"] = base / c["wav"], base / c["bullets"]
            if not c["wav"].exists():
                print(f"skip {c['name']}: {c['wav']} not found")
                continue
            cases.append(c)
    return cases


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="+")
    ap.add_argument("--url", default="wss://localhost:8443/ws")
    ap.add_argument("--out")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    a = ap.parse_args()
    cases = load(a.cases, a.root)
    if not cases:
        sys.exit("no cases to run")
    failed = asyncio.run(run(cases, a.url, a.out))
    print(f"{len(cases) - failed} of {len(cases)} cases ok")
    sys.exit(1 if failed else 0)
