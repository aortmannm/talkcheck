"""Synthesise a test talk with Piper TTS (pip install piper-tts, plus a voice from
huggingface.co/rhasspy/piper-voices). Writes 16 kHz mono WAV for tools/replay.py.
Usage: make_test_talk.py VOICE.onnx examples/talk.txt talk.wav"""

import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

VOICE, TEXT, OUT = sys.argv[1:4]
cfg = json.loads(Path(VOICE + ".json").read_text())
sr = cfg["audio"]["sample_rate"]
parts = []
with tempfile.TemporaryDirectory() as tmp:
    for i, line in enumerate(x for x in Path(TEXT).read_text().splitlines() if x.strip()):
        piece = Path(tmp) / f"p{i}.wav"
        subprocess.run(["piper", "-m", VOICE, "-f", str(piece)], input=line.encode(), check=True, capture_output=True)
        with wave.open(str(piece)) as w:
            parts.append(np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32))
        parts.append(np.zeros(int(sr * 1.5), np.float32))
a = np.concatenate(parts)
t = np.arange(0, len(a) / sr, 1 / 16000)
b = np.interp(t, np.arange(len(a)) / sr, a).astype(np.int16)
with wave.open(OUT, "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(16000)
    w.writeframes(b.tobytes())
print(f"{len(b) / 16000:.0f}s")
