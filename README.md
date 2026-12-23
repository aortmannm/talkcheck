# talkcheck

A live checklist for talks, presentations and interviews that ticks itself.
You write down the points you want to make; talkcheck listens while you speak
and marks each point as soon as you have **actually covered it**, not just
said a matching word.

```
☐  not covered yet
⏳  announced for later ("I'll get to costs in a minute")
🟡  mentioned: the topic came up, the substance did not
✅  covered: you delivered the point, in whatever words or language
```

![Five talking points of an invented talk tick themselves while the transcript grows](docs/demo.gif)

*Demo with an invented talk and fake models (`tools/demo_gif.py`), so the ticks come faster
than in real use. How long real ticks take: [Speed](#speed).*

It runs on your own hardware: Whisper for speech to text and a local language model in
[Ollama](https://ollama.com). No audio or text leaves your network, unless you point it
at a hosted speech service yourself.

## Quick start

You need `docker compose` ([which tool?](#step-1-install-a-container-tool)), git, and about
16 GB of RAM (8 GB with a [smaller model](#which-model)). The first start downloads the
released images; if that fails, it builds them.

**Linux** (everything in containers):

```sh
git clone https://github.com/aortmannm/talkcheck.git
cd talkcheck
cp .env.example .env      # NVIDIA GPU: set COMPOSE_PROFILES=whisper,ollama-gpu in it
docker compose up -d
```

**Mac and Windows:** install and start the [Ollama app](https://ollama.com/download), then do
the same, but before the last command set these two lines in `.env`:

```
COMPOSE_PROFILES=whisper
OLLAMA_URL=http://host.docker.internal:11434
```

Open <https://localhost:8443>, accept the [certificate warning](#the-certificate-warning) and
allow the microphone. The first start downloads the models (about 6 GB); the light next to
Start shows the progress. Then type your points, press Start and talk.

Step by step: [Mac](#setup-on-a-mac-apple-silicon-or-intel) ·
[Windows](#setup-on-windows-1011) · [Linux](#setup-on-linux). talkcheck has no login, so keep
it on your own computer or a home network you trust ([Security](#security)).

## Speed

Seconds from the end of a sentence to its tick, measured with synthetic and test recordings
on a 6-core desktop CPU:

| Judge model runs on | |
|---|---|
| 8 GB NVIDIA card, `qwen3:8b` | 5-7 s with two points, 5-17 s with five to seven; more open points take longer |
| CPU only, `qwen3:4b-instruct` | one check of up to five points took 12-72 s: in a one-minute talk every tick came after the end |

So without a GPU, talkcheck can tell you afterwards what you missed, but it is too slow to
follow live. On a Mac the Ollama app uses the Mac's GPU; that has not been measured yet.

## Screenshots

<p>
  <img src="docs/setup.png" alt="Start screen: talking points, status light, Start" width="230">
  <img src="docs/live.png" alt="During a talk: three points covered, two open, timer" width="230">
</p>
<img src="docs/history.png" alt="History: a talk with its checklist, quotes and summary" width="700">

(From `tools/screenshots.py`, also with fake models.)

## How it works

```
Browser (laptop)              talkcheck app (no GPU)         models (same or other PC)
┌─────────────────┐ WebSocket ┌────────────────────┐  HTTP  ┌──────────────────────┐
│ microphone ─────┼──────────►│ sessions, history, ├───────►│ Whisper service      │
│                 │           │ checklist logic    │        │ (stt/, OpenAI API)   │
│ ✅ Problem      │◄──────────┤                    ├───────►│ Ollama (judge model) │
│ 🟡 Cost         │  status   └────────────────────┘        └──────────────────────┘
└─────────────────┘
```

talkcheck itself has no AI models. It talks to a Whisper service and to Ollama
over HTTP, so they can run on the same machine or on a separate GPU machine.

- **Speech-to-text:** the bundled Whisper service (`stt/`,
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper)) speaks the
  OpenAI transcription API, so any compatible server works too. By default it
  runs `small` on the CPU, which leaves any GPU to the judge; profile
  `whisper-gpu` runs `large-v3-turbo` on an NVIDIA GPU instead. Audio goes there in
  chunks of about 5 seconds.
- **Judge:** a small local LLM via [Ollama](https://ollama.com) (`qwen3:8b` by
  default). For every open point it quotes the best-matching words from the
  last 90 seconds and picks one of the four states above. Quotes that do not
  appear in the transcript are discarded, and a point never moves backwards.
- **Page:** paste your points, press Start. The microphone works alongside Teams,
  Zoom etc. Only your microphone is recorded, not the call's audio, so with a headset
  what the others say is missing. You can also play a recording to rehearse or test.
- **Dropouts:** if WLAN or the server is gone for a moment, the browser keeps
  recording, reconnects and sends what the server missed; the checklist then
  catches up. If the server lost the session (restart), the recording is still
  in the browser and can be evaluated afterwards or downloaded as WAV.
- **History:** every session is kept with its transcript, the checklist result
  and a summary written by the same local model. Search across all sessions
  (parts of words, "exact phrases"), open a match right where it was said, listen to
  the recording, jump to a sentence.

You can also tick or untick a point yourself (tap it; hold for every state), type the answer to a
question under it (✎, during the talk or later in the history), add or change points
while you talk, see a timer against your planned length, and save point lists on the
server (every device sees them), export or import them. The interface is in English or German.

## What you need

talkcheck is three parts that run on your own computer:

- **talkcheck**: the web page and its server (in a container)
- **Whisper**: speech to text (in a container)
- **Ollama**: the language model that checks your points (the Ollama app on Mac and
  Windows, a container on Linux)

You need:

- a container tool, see [Step 1](#step-1-install-a-container-tool)
- Ollama (Mac and Windows: the normal desktop app)
- free disk: about 10 GB, or 16 GB on Linux with Ollama in a container (its image alone
  takes 7 GB)
- 16 GB of RAM (8 GB with a smaller model, see [Which model?](#which-model))
- a browser: Chrome, Edge or Firefox (Safari is not supported)

A graphics card is optional, but without one the ticks come too late to follow live, see
[Speed](#speed).

The Mac and Windows setups below have **not been tested on a real Mac or Windows PC yet**,
only the same configuration on Linux; reports of what worked or did not are very welcome.

## Step 1: Install a container tool

talkcheck runs in containers, so you need a tool that runs them and understands
`docker compose`. All of these are free for private use; the first one is free for
companies too:

| Tool | |
|---|---|
| [Rancher Desktop](https://rancherdesktop.io) (Mac, Windows) | **Recommended.** Free for everyone, companies included (open source, Apache 2.0) |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Mac, Windows) | Free for personal use, education and small companies (fewer than 250 employees and less than $10 million revenue); larger companies need a paid subscription. Fine if you already have it |
| [Podman Desktop](https://podman-desktop.io) (Mac, Windows) | Free; should work, not tested |
| Docker Engine (Linux) | Free; install it with your distribution's packages or [Docker's guide](https://docs.docker.com/engine/install/), with the Compose plugin |

**Rancher Desktop:**

1. Install it from [rancherdesktop.io](https://rancherdesktop.io) and start it.
2. On the first start, choose the container engine **dockerd (moby)**, not
   containerd (later: Preferences → Container Engine).
3. Untick **Enable Kubernetes** (Preferences → Kubernetes). talkcheck does not need
   it, and it costs memory.
4. Memory: on a Mac, give the virtual machine at least 8 GB in Preferences → Virtual
   Machine. On Windows, Rancher Desktop runs in WSL 2, which by default may use half
   of the computer's RAM; that is enough. To change it, put a `[wsl2]` section with
   `memory=8GB` in `%UserProfile%\.wslconfig` and run `wsl --shutdown`.
5. Open a **new** Terminal or PowerShell window: `docker` and `docker compose` now
   work there. `docker compose version` shows it.

## Setup on a Mac (Apple Silicon or Intel)

1. Install a container tool ([step 1](#step-1-install-a-container-tool)) and start it.
2. Install [Ollama](https://ollama.com/download) and start it. (Ollama on the Mac itself
   uses the Mac's GPU, which Docker on a Mac cannot.) talkcheck downloads the model into
   it on the first start.
3. Get talkcheck:
   ```sh
   git clone https://github.com/aortmannm/talkcheck.git
   cd talkcheck
   cp .env.example .env
   ```
4. In `.env`, set these two lines:
   ```
   COMPOSE_PROFILES=whisper
   OLLAMA_URL=http://host.docker.internal:11434
   ```
5. `docker compose up -d`. The first start downloads the images and the models; this
   takes a few minutes.
6. Open <https://localhost:8443>, accept the [certificate warning](#the-certificate-warning)
   once and allow the microphone.

## Setup on Windows 10/11

1. Install a container tool ([step 1](#step-1-install-a-container-tool)) and start
   it. Both Rancher Desktop and Docker Desktop use WSL 2; if Windows asks for a
   restart to turn it on, restart.
2. Install [Ollama for Windows](https://ollama.com/download) and start it (it uses an
   NVIDIA or AMD GPU by itself). talkcheck downloads the model into it on the first start.
3. Install [Git for Windows](https://git-scm.com/download/win) (or download the
   repository as a ZIP and unpack it), then in PowerShell:
   ```powershell
   git clone https://github.com/aortmannm/talkcheck.git
   cd talkcheck
   copy .env.example .env
   ```
4. Open `.env` in Notepad and set the same two lines as on the Mac:
   `COMPOSE_PROFILES=whisper` and `OLLAMA_URL=http://host.docker.internal:11434`.
5. `docker compose up -d`
6. Open <https://localhost:8443>, accept the certificate warning once and allow the
   microphone.

## Setup on Linux

```sh
git clone https://github.com/aortmannm/talkcheck.git
cd talkcheck
cp .env.example .env
```

Then set `COMPOSE_PROFILES` in `.env` to match your machine and run
`docker compose up -d`:

| Your machine | `.env` |
|---|---|
| NVIDIA GPU (needs the driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)) | `COMPOSE_PROFILES=whisper,ollama-gpu` |
| no GPU | `COMPOSE_PROFILES=whisper,ollama` |
| Ollama already installed on this machine | `COMPOSE_PROFILES=whisper` and `OLLAMA_URL=http://talkcheck-host:11434` (`talkcheck-host` is this machine, seen from the container); Ollama must listen on more than 127.0.0.1 for that (`OLLAMA_HOST=0.0.0.0` in its service) |

On first start talkcheck downloads the judge model into Ollama if it is missing
(`qwen3:8b`, ~5 GB; the status light next to Start shows the progress;
`JUDGE_AUTO_PULL=0` turns this off). Whisper `small` runs on the CPU and leaves the
GPU to the judge, which made checkmarks appear about twice as fast on an 8 GB card.
With a GPU to spare, `whisper-gpu` instead of `whisper` runs `large-v3-turbo` there
(~1.5 GB of GPU memory).

Open <https://localhost:8443>, or `https://<IP>:8443` from a phone or another
laptop. Put that IP in `HOST_IP` in `.env` before the first start, so the
certificate matches it.

## Updating

```sh
git pull
docker compose pull
docker compose up -d
```

Your sessions in `data/` are kept. With the `whisper-gpu` profile, whose image is always built
on your machine, or to run your own changes, use `docker compose up -d --build` instead of the
last two lines. To stay on one version, set for example `TALKCHECK_VERSION=v0.6.1` in `.env`.

## The certificate warning

Browsers only allow the microphone on HTTPS pages. talkcheck makes its own
certificate on first start (`data/certs/`), so the browser warns once; that is
expected. To get rid of the warning, use your own certificate, mkcert or a reverse
proxy, see [Certificates](#certificates).

## Which model?

| Your computer | `JUDGE_MODEL` |
|---|---|
| 16 GB of RAM or more, or a GPU with 8 GB | `qwen3:8b` (default) |
| 8 GB of RAM | `qwen3:4b-instruct`: smaller, but a 4B model takes points more literally and misses more |

Do not use plain `qwen3:4b`: that name now stands for a model that always reasons first. In
test runs on the CPU its summaries were not finished after several minutes and contained the
reasoning.

After a change run `docker compose up -d`. talkcheck downloads the new model by itself, also
into the Ollama app on a Mac or Windows PC.

## Using models on another computer

Run only talkcheck here and point it at the models elsewhere, for example a PC with
a GPU in your network. In `.env`:

```
COMPOSE_PROFILES=
WHISPER_URL=http://gpu-box:8001
OLLAMA_URL=http://gpu-box:11434
```

On the GPU computer, `docker compose --profile whisper up -d whisper` runs only the
Whisper service, and Ollama runs as usual. Whisper listens only on its own machine
unless you set `WHISPER_BIND=0.0.0.0` there. Neither Ollama nor the Whisper service
has a login of their own: set the same `WHISPER_API_KEY` on both sides and keep the
ports inside your network.

The Whisper service speaks the OpenAI speech-to-text API, so a compatible hosted
service should also work with `WHISPER_URL` and `WHISPER_API_KEY`, if it supports
`response_format=verbose_json`. **With a hosted service your audio and transcript
are sent to that provider.** Hosted language models for the judge are planned; today
the judge needs an Ollama server.

## Certificates

The self-signed certificate works, but every browser warns once, and phones
will not install the page as an app with it. Three ways around it:

- **Your own certificate:** put `cert.pem` (full chain) and `key.pem` into
  `data/certs/` before the first start, or replace them and restart
  (`docker compose restart talkcheck`). talkcheck only creates a certificate
  when there is none.
- **A local CA** with [mkcert](https://github.com/FiloSottile/mkcert): on any
  machine, `mkcert -install`, then
  `mkcert -cert-file data/certs/cert.pem -key-file data/certs/key.pem talkcheck.home <server-ip>`
  and restart (on Linux, `data/` belongs to root after the first start, so this may
  need `sudo`). Install mkcert's root CA (`mkcert -CAROOT`) on every device you
  use, including phones.
- **A reverse proxy** that already has a trusted certificate (for example
  through a Let's Encrypt DNS challenge for a name in your network). The proxy
  must pass WebSockets through. With Caddy:

  ```
  talkcheck.example.com {
      reverse_proxy https://talkcheck-host:8443 {
          transport http {
              tls_insecure_skip_verify   # talkcheck's own certificate is self-signed
          }
      }
  }
  ```

  With nginx, `proxy_pass https://talkcheck-host:8443;` plus
  `proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade;
  proxy_set_header Connection "upgrade"; proxy_read_timeout 1h;`.

## Writing good points

Write **claims, not keywords**. The judge checks whether you delivered the
content, so it needs to know what the content is.

| Weak | Strong |
|---|---|
| Costs | Cost: one-time effort ~5 days, pays for itself in 3 months |
| Risks | Risk: what happens if a data source changes its format |
| Ask about team | Ask how the team splits on-call duty |

Points and speech may be in different languages.

## Privacy

talkcheck has no telemetry and makes no outside calls, except downloading the
models, and the services you point it to.

Sessions are stored in `data/sessions/` (JSON with name, transcript, points, typed answers and summary,
plus a WAV of the recording if kept) and indexed in `data/talkcheck.db`; saved point lists
are in `data/lists.json`. After each
talk you choose: keep audio and text, text only, or delete everything. Each session
can be deleted later on the history page. While recording, the browser keeps a copy
of the audio in its own storage until the server has the whole session.

**Recording other people:** tell them and get their OK first. In many countries,
recording someone's spoken words without consent is illegal, at work too (in
Germany, for example, § 201 StGB). Check your employer's rules before using it in
work meetings. Rehearsing on your own is fine.

## Security

talkcheck has **no login**. Anyone who can open the page can see and delete your
history. Use it on your own computer or a home network you trust. Do not forward
port 8443 to the internet; for access from outside use a VPN (Tailscale,
WireGuard) or a reverse proxy with a login in front of it. See
[SECURITY.md](SECURITY.md) for reporting a vulnerability.

## Browser support

| Browser | |
|---|---|
| Chrome, Edge (desktop, Android) | main development browser |
| Firefox (desktop) | should work; the automated tests cover a rehearsal from a file, the live microphone is not regularly tested |
| Safari (Mac, iPhone, iPad) | not supported; the WebKit smoke test in CI may catch gross breakage, nothing more |

## Troubleshooting

- **"Microphone blocked":** the page must be opened with `https://`. Allow the
  microphone with the lock icon next to the address.
- **Points never turn green:** look at `docker compose logs talkcheck`. On Mac and
  Windows, check that the Ollama app runs and `ollama list` shows the model.
- **`docker: command not found`:** open a new terminal window after installing the
  container tool. On Rancher Desktop, check that the container engine is dockerd
  (moby): Preferences → Container Engine.
- **Points never turn green on Mac or Windows, and the log says Ollama is not
  reachable:** the Ollama app must run on the computer itself, and `.env` must have
  `OLLAMA_URL=http://host.docker.internal:11434`. Rancher Desktop and Docker Desktop
  both provide that name. If it is still not reachable (seen with some WSL 2
  setups), let Ollama listen on more than 127.0.0.1: set the environment variable
  `OLLAMA_HOST=0.0.0.0` for it (Windows: in the system settings, then quit and restart
  the Ollama app) and allow it through the firewall for private networks only.
- **Slow on first use:** the judge model loads with the first talk and again after
  30 minutes without one; talks in between start faster.

## Testing without speaking

`tools/replay.py` streams a WAV file (16 kHz mono) into a running server and
prints each tick with its delay. `--drop 30:10` cuts the connection 30 s into
the audio for 10 s to test reconnecting. `tools/make_test_talk.py` synthesises a test
talk with [Piper](https://github.com/rhasspy/piper); `examples/` has a German
sample talk and its points.

## Development

See also [CONTRIBUTING.md](CONTRIBUTING.md). You need [uv](https://docs.astral.sh/uv/)
and Node 26 (see `.nvmrc`).

```sh
uv sync                              # Python 3.13 and locked dependencies
(cd web && npm ci)                   # the web app: Node 26, see .nvmrc
git config core.hooksPath .githooks  # privacy guard, lint, types, unit tests before each commit
uv run playwright install chromium-headless-shell   # add `--with-deps webkit` for the WebKit test
tools/check.sh all                   # everything that runs without a GPU (~5 min)
```

To try the app without a GPU, `uv run tools/dev.py` starts it with fake models
on `https://<this machine>:8444` (phones on the LAN too; accept the self-signed
certificate once). `--watch` rebuilds the web app on every change, `--real`
uses `WHISPER_URL`/`OLLAMA_URL` instead of the fakes. The fakes "hear"
`examples/talk.txt`, so the points in `examples/bullets.txt` get ticked.

`tools/deploy.sh <ref>` updates a running installation (a checkout in
`/opt/talkcheck`, or `TALKCHECK_DIR`): it keeps the current images as `:previous`,
rebuilds, waits for Whisper, warms the judge model and runs the replay regression
at real speed.

The server is Python (FastAPI, `app/talkcheck/`); the pages are a Svelte app
(`web/`) built to static files that the server serves. For frontend work run
the server, then `npm run dev` in `web/` (Vite on port 5173, `/api` and `/ws`
proxied to `https://127.0.0.1:8443`). [ARCHITECTURE.md](ARCHITECTURE.md) has
the module map and where new features go.

The API contract is `app/talkcheck/protocol.py`. After changing it, run
`uv run tools/export_schema.py` and `npm run gen:api` in `web/`; the TypeScript
types follow, and CI fails if they are out of date.

Tests use a fake Whisper and a fake Ollama (`tests/fakes.py`), so they run
on any machine. Vitest covers the browser-side logic (`web/src/**/*.test.ts`);
the browser tests run the built app in Chromium with a fake microphone on
phone, tablet and desktop sizes, with a proxy that can be cut to play a WLAN
dropout, and the main flow in WebKit as a smoke test. GitHub Actions runs the same on
every push. With a GPU, `tools/judge_eval.py` checks the judge on short text cases
(`tests/judge_cases/`, a few minutes), and `tools/regress.py tests/regress/cases.json` replays
recordings at real speed against a running server and checks the results and
delays.

## Configuration

| Variable | Default | |
|---|---|---|
| `WHISPER_URL` | `http://whisper:8000` | Whisper service (OpenAI transcription API) |
| `WHISPER_API_KEY` | empty | sent as `Bearer` token; the bundled service checks it if set |
| `COMPOSE_PROFILES` | `whisper,ollama` (in `.env.example`) | which parts run in Docker here: `whisper` or `whisper-gpu`, `ollama` or `ollama-gpu` |
| `WHISPER_PORT` | `8001` | port of the bundled Whisper service for other machines |
| `WHISPER_BIND` | `127.0.0.1` | `0.0.0.0` makes the Whisper port reachable from other machines |
| `OLLAMA_URL` | `http://ollama:11434` | Ollama API |
| `JUDGE_MODEL` | `qwen3:8b` | see [Which model?](#which-model) |
| `JUDGE_AUTO_PULL` | `1` | download the judge model at start if Ollama does not have it |
| `WHISPER_MODEL` | `small` (`large-v3-turbo` with `whisper-gpu`) | any faster-whisper model; on the CPU `medium` and `large-v3-turbo` are too slow for live use (3-4 s per 5 s) |
| `WHISPER_CPU_THREADS` | `4` | Whisper service on the CPU: threads (6 were no faster than 4) |
| `OLLAMA_CACHE_RAM_MIB` | `0` | bundled Ollama: RAM for llama.cpp's prompt cache (its default of 8 GiB ran a 10 GB machine out of memory in a 1-hour talk) |
| `JUDGE_WINDOW_S` | `90` | seconds of transcript the judge sees |
| `WHISPER_IDLE_UNLOAD_S` | `0` | Whisper service: free its memory after this idle time; `0` keeps the model loaded so other GPU users cannot take its memory |
| `WHISPER_RETRY_S` | `10` | Whisper service on the GPU: if the GPU is full, retry loading this often; talks are recorded meanwhile and caught up |
| `VERIFY` | `0` | experimental second check before ✅ (too strict so far) |
| `RESUME_GRACE_S` | `600` | how long a session waits for a dropped browser to come back |
| `SUMMARY_CHUNK_CHARS` | `6000` | longer transcripts are summarised in parts first |
| `TALKCHECK_VERSION` | `latest` | version of the released images, for example `v0.6.1` |
| `PORT` | `8443` | |
| `HOST_IP` | empty | IP of this computer, added to the self-signed certificate; set it before the first start |

## Status

Early prototype. Works well in real calls with a handful of points and a GPU; delay
grows with the number of open points. Ideas and pull requests welcome.

## Licence

MIT, see [LICENSE](LICENSE).
