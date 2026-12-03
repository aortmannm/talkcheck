"""tools/judge_eval.py without a GPU: the case files are well formed, and the runner goes
through the app's judge, quote check and status rules (against the fake Ollama) and fails
when a point ends up outside what a case allows. Whether the real model gets the cases
right is checked on the GPU host: `tools/judge_eval.py`."""

import json
import subprocess
import sys

import pytest
from conftest import OLLAMA_PORT, ROOT
from talkcheck.config import RANK

CASES = sorted((ROOT / "tests" / "judge_cases").glob("*.json"))


@pytest.mark.parametrize("path", CASES, ids=[p.name for p in CASES])
def test_cases_are_well_formed(path):
    for c in json.loads(path.read_text()):
        assert c["kind"] in ("trap", "noise", "hit"), c["name"]
        assert 20 < len(c["transcript"].split()) < 400, c["name"]  # about the judge's 90 s window
        assert set(c["status"]) == set(c["points"]), c["name"]
        for k, allowed in c["expect"].items():
            assert k in c["points"] and allowed and set(allowed) <= set(RANK), c["name"]
            if c["kind"] == "trap":
                assert "explained" not in allowed, c["name"]


def run_eval(tmp_path, cases):
    f = tmp_path / "cases.json"
    f.write_text(json.dumps(cases))
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "judge_eval.py"),
            str(f),
            "--runs",
            "1",
            "--ollama",
            f"http://127.0.0.1:{OLLAMA_PORT}",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )


def case(
    expect,
    transcript="Wir haben zwei komplette Arbeitstage pro Monat gespart und die Strecke läuft jede Nacht. "
    "Dazu gibt es noch viel mehr zu erzählen, aber das kommt später, wenn wir Zeit haben.",
):
    pts = {"b0": "zwei komplette Arbeitstage", "b1": "Schulung der Kollegen"}
    return {
        "name": "x",
        "kind": "hit",
        "transcript": transcript,
        "points": pts,
        "status": dict.fromkeys(pts, "not_addressed"),
        "expect": expect,
    }


def test_eval_passes_and_fails_like_the_rules_say(ollama, tmp_path):
    ok = run_eval(tmp_path, [case({"b0": ["explained"], "b1": ["not_addressed"]})])
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "0 wrong runs" in ok.stdout
    bad = run_eval(tmp_path, [case({"b0": ["not_addressed"]})])  # the fake ticks it: a wrong run
    assert bad.returncode == 1 and "1 wrong runs" in bad.stdout
