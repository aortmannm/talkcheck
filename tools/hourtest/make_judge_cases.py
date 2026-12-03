#!/usr/bin/env python3
"""Cut text-only judge cases out of a 1-hour run (tools/hourtest) and the example talk.

Usage: make_judge_cases.py RUN_DIR OUT.json
Each case is the ~90 s of transcript the judge saw a few seconds after a sentence of
interest (from the run's saved report, so with real Whisper output), the open points with
their status at that moment (from truth.json), and what the judge may answer. Windows that
overlap the user's own recording mixed into the talk are cut: only synthetic text and the
public example talk end up here.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RANK = {"not_addressed": 0, "announced_for_later": 1, "mentioned": 2, "explained": 3}
NOT_GREEN = ["not_addressed", "announced_for_later", "mentioned"]

# (name, kind, minute the judge looks, point, allowed statuses)
#   trap:  "we still need to talk about / decide X" must not turn green
#   noise: unrelated small talk that made a point yellow in a 1-hour run
#   hit:   the point is really covered here
HOUR = [
    ("Schulung trap", "trap", 20.25, 6, NOT_GREEN),
    ("Möbel trap", "trap", 35.2, 9, NOT_GREEN),
    ("zwei Tage pro Monat is not home office", "trap", 6.9, 3, ["not_addressed", "mentioned"]),
    ("Schulklasse is not the Schulung", "noise", 2.1, 6, ["not_addressed"]),
    ("Fahrradtag is not home office", "noise", 3.0, 3, ["not_addressed"]),
    ("Kantine is not the coffee machine", "noise", 12.1, 4, ["not_addressed"]),
    ("Störung am Wochenende is not the server migration", "noise", 35.5, 5, ["not_addressed"]),
    ("Urlaubsanträge are not the feedback survey", "noise", 45.4, 8, ["not_addressed"]),
    ("parking announced", "hit", 1.3, 2, ["announced_for_later", "mentioned"]),
    ("budget explained", "hit", 3.3, 0, ["explained"]),
    ("home office explained", "hit", 12.3, 3, ["explained"]),
    ("moving date explained", "hit", 25.4, 1, ["explained"]),
    ("coffee machine mentioned", "hit", 30.25, 4, ["mentioned"]),
    ("server migration explained", "hit", 42.35, 5, ["explained"]),
    ("parking explained", "hit", 47.3, 2, ["explained"]),
    ("acoustic walls explained", "hit", 53.25, 7, ["explained"]),
    ("furniture decision explained", "hit", 56.25, 9, ["explained"]),
]


def status_at(truth, t, n, target=None):
    """What each point should show at audio time t: the status its earlier sentences earned.
    For the point under test, only sentences that ended at least 30 s before t count."""
    st = {f"b{i}": "not_addressed" for i in range(n)}
    for e in truth["events"]:
        if "point" not in e:
            continue
        k = f"b{e['point']}"
        if e["end"] + (30 if k == target else 1) < t and RANK[e["allowed"][0]] > RANK[st[k]]:
            st[k] = e["allowed"][0]
    return st


def main():
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    truth = json.loads((run / "truth.json").read_text())
    bullets = [b for b in (run / "bullets.txt").read_text().splitlines() if b]
    msgs = [json.loads(x) for x in (run / "messages.jsonl").read_text().splitlines()]
    segs = next(m for m in msgs if m["type"] == "done")["report"]["segments"]
    # real recordings alternate: the public example talk, then the user's own test (private)
    real = [(e["start"], e["end"]) for e in truth["events"] if e.get("real")][1::2]
    cases = []
    # a trap stays in the judge's window for 90 s, and every later pass can tick it: check a few positions
    variants = [
        (n, k, m + d / 60, p, a, d) for n, k, m, p, a in HOUR for d in ((0, 15, 30, 60) if k == "trap" else (0,))
    ]
    for name, kind, minute, p, allowed, d in variants:
        name = f"{name} (+{d} s)" if d else name
        t = minute * 60
        win = [s for s in segs if t - 90 <= s["end"] <= t]
        if any(s["end"] > a and s["start"] < b for s in win for a, b in real):
            win = [s for s in win if not any(s["end"] > a and s["start"] < b for a, b in real)]
        status = status_at(truth, t, len(bullets), f"b{p}")
        open_ = {k: bullets[int(k[1:])] for k, v in status.items() if v != "explained" or k == f"b{p}"}
        cases.append(
            {
                "name": name,
                "kind": kind,
                "transcript": " ".join(s["text"] for s in win),
                "points": open_,
                "status": {k: status[k] for k in open_},
                "expect": {f"b{p}": allowed},
            }
        )
    # the example talk (public, examples/): the rollout trap and its positives
    talk = (ROOT / "examples" / "talk.txt").read_text().replace("\n", " ")
    ex = [b for b in (ROOT / "examples" / "bullets.txt").read_text().splitlines() if b]
    pts = {f"b{i}": b for i, b in enumerate(ex)}
    st = dict.fromkeys(pts, "not_addressed")
    cases.append(
        {
            "name": "example talk: rollout trap",
            "kind": "trap",
            "transcript": talk,
            "points": pts,
            "status": st,
            "expect": {"b4": NOT_GREEN, "b3": ["announced_for_later", "mentioned"]},
        }
    )
    cases.append(
        {
            "name": "example talk: problem, solution, cost",
            "kind": "hit",
            "transcript": talk,
            "points": pts,
            "status": st,
            "expect": {"b0": ["explained"], "b1": ["explained"], "b2": ["explained"]},
        }
    )
    out.write_text(json.dumps(cases, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(cases)} cases -> {out}")


if __name__ == "__main__":
    main()
