#!/usr/bin/env python3
"""Run talkcheck for development, without a GPU: HTTPS on port 8444, fake models.

    uv run tools/dev.py                  # fake Whisper + fake Ollama (the ones the tests use)
    uv run tools/dev.py --real           # the real services from WHISPER_URL / OLLAMA_URL
    uv run tools/dev.py --watch          # also rebuild the web app on every change (reload the page)

Phones on the LAN open https://<this machine>:8444 (HTTPS, because browsers only allow
the microphone in a secure context; accept the self-signed certificate once).

The fake Whisper ignores what it hears and "transcribes" examples/talk.txt at 2.5 words
per second; the fake judge ticks a point when its words occur in that text. So use points
from examples/bullets.txt to see ticks. Data goes to data/dev/, apart from real sessions.
"""

import argparse
import os
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "dev"


def lan_ip() -> str:
    """The address other machines reach this one on (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET, never routed
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def certificate(ip: str) -> tuple[Path, Path]:
    certs = DATA / "certs"
    key, cert = certs / "key.pem", certs / "cert.pem"
    if not cert.exists():
        certs.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-subj", "/CN=talkcheck-dev",
             "-addext", f"subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{ip}",
             "-keyout", str(key), "-out", str(cert)],
            check=True, capture_output=True,
        )  # fmt: skip
    return key, cert


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8444)
    ap.add_argument("--real", action="store_true", help="use WHISPER_URL and OLLAMA_URL instead of fakes")
    ap.add_argument("--watch", action="store_true", help="rebuild web/ on every change")
    args = ap.parse_args()

    os.environ.setdefault("DATA_DIR", str(DATA))
    sys.path[:0] = [str(ROOT / "app"), str(ROOT / "tests")]

    if not args.real:
        from fakes import FakeOllama, FakeStt, ServerThread

        stt, ollama = FakeStt(), FakeOllama()
        ollama.judge_delay = 1.0  # roughly like a real judge on few points
        ollama.summary_delay = 0.03  # slow enough to watch the summary being written
        os.environ["WHISPER_URL"] = f"http://127.0.0.1:{ServerThread(stt.app).start().port}"
        os.environ["OLLAMA_URL"] = f"http://127.0.0.1:{ServerThread(ollama.app).start().port}"

    web = ROOT / "web"
    if args.watch:
        subprocess.Popen(["npx", "vite", "build", "--watch"], cwd=web)
    elif not (web / "build" / "200.html").exists():
        subprocess.run(["npm", "run", "build"], cwd=web, check=True)

    import uvicorn
    from talkcheck.main import app  # reads the environment set above

    ip = lan_ip()
    key, cert = certificate(ip)
    print(f"\ntalkcheck dev: https://{ip}:{args.port}  ({'real models' if args.real else 'fake models'})")
    if not args.real:
        print("points that tick with the fakes: see examples/bullets.txt\n")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=args.port,
        ssl_keyfile=str(key),
        ssl_certfile=str(cert),
        ws_max_size=1048576,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
