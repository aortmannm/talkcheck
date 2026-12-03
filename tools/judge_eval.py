#!/usr/bin/env python3
"""Text-only judge check: short transcript windows against the real Ollama, no audio.

Usage: judge_eval.py [cases.json ...] [--runs 3] [--ollama URL]
       (default: tests/judge_cases/cases.json, plus cases.local.json next to it if present)
Each case is ~90 s of transcript, the open points with their status so far, and the
statuses a point may end up with. The case goes through the app's own judge and rules
(prompt, quote check, status only moves forward), `--runs` times. A few seconds per case.
Exit code 1 if any run of any case ends outside what is allowed.

Kinds: trap ("we still need to talk about X" must not turn green), noise (unrelated
small talk must not tick anything), hit (really covered: must reach the expected status).
"""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

SYM = {"not_addressed": "☐", "announced_for_later": "⏳", "mentioned": "🟡", "explained": "✅"}


async def run_case(judge, case):
    from talkcheck.services.judge import judge_candidates

    status = {k: {"status": v} for k, v in case["status"].items()}
    window = [{"text": case["transcript"], "end": 0.0}]
    t0 = time.time()
    res = await judge.judge(case["points"], case["transcript"])
    for k, st, _q, _i in judge_candidates(status, res, case["transcript"], window):
        status[k]["status"] = st
    got = {k: status[k]["status"] for k in case["expect"]}
    quotes = {k: (res.get(k) or {}).get("quote", "") for k in case["expect"]}
    return got, quotes, time.time() - t0


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--ollama")
    ap.add_argument("--only", help="substring of case names")
    a = ap.parse_args()
    if a.ollama:
        os.environ["OLLAMA_URL"] = a.ollama
    files = a.cases or [ROOT / "tests/judge_cases/cases.json"]
    local = ROOT / "tests/judge_cases/cases.local.json"
    if not a.cases and local.exists():
        files.append(local)
    cases = [c for f in files for c in json.loads(Path(f).read_text())]  # noqa: ASYNC240 - before any I/O
    if a.only:
        cases = [c for c in cases if a.only.lower() in c["name"].lower()]

    import httpx
    from talkcheck.services.judge import OllamaJudge
    from talkcheck.services.ollama import Ollama

    fails, times = 0, []
    print("| case | kind | expected | runs | ok |")
    print("|---|---|---|---|---|")
    async with httpx.AsyncClient() as client:
        judge = OllamaJudge(Ollama(client))
        for c in cases:
            results = []
            for _ in range(a.runs):
                got, quotes, dt = await run_case(judge, c)
                times.append(dt)
                ok = all(got[k] in allowed for k, allowed in c["expect"].items())
                results.append((ok, got, quotes))
            bad = [r for r in results if not r[0]]
            fails += len(bad)
            exp = " ".join(f"{k}:{'/'.join(SYM[s] for s in v)}" for k, v in c["expect"].items())
            runs = " ".join("".join(SYM[r[1][k]] for k in c["expect"]) for r in results)
            print(f"| {c['name']} | {c['kind']} | {exp} | {runs} | {len(results) - len(bad)}/{len(results)} |")
            for _, got, quotes in bad[:1]:
                for k in c["expect"]:
                    if got[k] not in c["expect"][k]:
                        print(f'|   ↳ {k} {got[k]}: "{quotes[k][:90]}" | | | | |')
    print(f"\n{len(cases)} cases x {a.runs}: {fails} wrong runs; judge {sum(times) / len(times):.1f} s per call")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
