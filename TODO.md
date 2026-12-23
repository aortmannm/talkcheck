# TODO

The open work for v1. Tick items off here when done and move them to "Done";
CLAUDE.md points here instead of keeping its own list.

## Bugs

No open bugs.

## Open for v1

- [ ] **Faster ticks with many points** – judge only the newest text (earlier text
      as context) and return only the points it touches. Today a tick comes
      15-30 s after the sentence with 5 points, ~6 s with 2. Measure with a 5+
      point replay at 1× (`tools/regress.py`). Tried 2026-11-18: judging only the
      new text is fast but ticks wrong points (CLAUDE.md, "Tried and rejected").
- [ ] **Test with 8-10 real points over several minutes.** Synthetic so far: 9 points
      over 2.4 min at 1× (example talk + own test + 2 points never said): all right,
      ticks 12-34 s after the sentence, 11.8 s per judge pass. Needs a real talk.
- [ ] **Firefox on a real device** – automated so far: Chromium (phone, tablet,
      desktop sizes), WebKit and Firefox (rehearsal flow from a file) in CI, plus Chrome
      on Android by hand. The live microphone in Firefox is untested: headless Firefox
      never starts an AudioContext (no audio device), so the capture context is created
      inside the Start click. Safari is not a goal (owner's decision 2026-12-03); the
      WebKit test stays as a smoke test.
- [ ] **The other side of a video call** – the microphone hears only the user when the
      other person is in a headset (and echo cancellation removes them from speakers):
      a 90 min interview had digital silence where the answers were. Suggesting answers
      from the transcript needs that audio first; tried without it, the model filled
      several with the user's own words. Idea: also capture the call's
      tab or system audio (`getDisplayMedia`, desktop Chrome/Edge only).
- [ ] **PWA: installable app** (manifest, icons, app-shell service worker) – needs a
      trusted certificate first (own domain + Let's Encrypt DNS challenge, or a
      local CA); with the self-signed one Android will not install it and iOS
      runs no service worker. The app is ready for it: static SPA build with
      hashed assets, no SSR, everything self-hosted, safe-area insets and
      theme-color, every route survives a reload, the recording buffer works
      offline (IndexedDB).
- [ ] **Clean-machine test on a real Mac and Windows PC** – done 2026-12-03 on Linux
      from a fresh clone, following the Mac/Windows steps literally (`COMPOSE_PROFILES=whisper`,
      Ollama outside Docker): built, started without a GPU, a fake-mic talk ticked as
      expected; a Windows-style checkout (`core.autocrlf=true`) and a CRLF + BOM `.env`
      built and ran too. Base images and all compiled wheels/npm binaries exist for arm64,
      but no image was built or run on arm64. Still open on real machines: Apple Silicon
      (build and Whisper speed), Rancher Desktop on Windows reaching an Ollama that listens
      on 127.0.0.1 via host.docker.internal, Windows firewall prompts, Docker Desktop with
      the `-gpu` profiles under WSL 2.
- [ ] **Hosted language models** for the judge (an API key for Ollama's own cloud,
      or an OpenAI-compatible chat API with JSON-schema output).

## Housekeeping

- [ ] Dependabot pull requests: merge only with green CI and a GPU replay
      (`tools/deploy.sh` runs the regression).

## Done

2026-12-03:
- Long points are shown whole, wrapped (also one long word), in the editor, the live
  checklist, while editing live and in the history; a browser test checks phone, tablet
  and desktop.
- Saved point lists are on the server (`data/lists.json`, `/api/lists`), the same on every
  device; save, rename, replace and delete ask in an in-app dialog instead of the
  browser's prompt()/confirm(). Lists an older version kept in the browser move to the
  server once.

2026-11-19:
- A manual untick hands the point back to the judge, judged only on speech after the
  untick (PR #23).
- Live transcript box keeps the speaker's open/closed choice through every update
  and shows the newest text on top (PR #21).

2026-11-18:
- Manual check/uncheck during a talk: tap a point to tick/untick it, hold for every state
  or "automatic"; the override sticks and the judge never changes it back.
- Add, edit and remove points while a talk runs; keys stay with their points, an edited
  point starts over unless it was set by hand.
- Timer during a talk; optional planned length on the start screen (saved with a list),
  amber from 80 %, red with "+m:ss over" past it.
- Point lists: export all as JSON, import JSON or a text file (one point per line).
- "Announced for later": a quote from a sentence that puts the topic off ("dazu sage
  ich später", "müssen wir noch über X reden", "we still need to talk about X") is ⏳,
  not 🟡 or ✅ (`judge.defers`).
- German UI: follows the browser's language, EN/DE switch in the header (remembered).
- Easier setup: the judge model is pulled by itself on first start (progress in the
  status light, `JUDGE_AUTO_PULL`); README section on certificates (own certificate,
  mkcert, reverse proxy); `.env.example` covers models on another machine.
- README screenshots (`tools/screenshots.py`, fake models); Firefox in the browser tests
  (rehearsal flow).
- `frontend-svelte` merged (2026-11-17).

2026-11-18 (branch `memory-leaks`):
- Memory over long talks: the server spools a talk's audio to disk and keeps only the
  untranscribed tail in RAM (was +110 MiB per hour of talk); the browser frees frames
  the server acknowledged and IndexedDB stored; a crashing session loop no longer
  leaves the other loops (and the talk's audio) running.

2026-11-17 (branch `frontend-svelte`):
- Backend as a package (`app/talkcheck/`) with a typed protocol (Pydantic);
  OpenAPI + WebSocket schema → generated TypeScript types, checked in CI.
- Web app in Svelte 5 / SvelteKit 3 / TypeScript (`web/`), built in the Docker
  image; recording core framework-free with Vitest tests; phone, tablet and
  desktop layouts (two columns from 640 px); system/light/dark switch; texts in
  one file; browser tests on four screen sizes and in WebKit.

2026-11-16:
- History: every talk stored (JSON + WAV, SQLite FTS index), search, audio
  player, keep/text-only/discard dialog, automatic summary with progress and cancel.
- Connection drops: the browser keeps recording (memory + IndexedDB),
  reconnects and resends; a lost session can be evaluated from the browser's copy.
- Full GPU: talks start anyway and catch up; Whisper stays loaded.
- New start screen (mobile first, point editor, saved lists, mic level meter,
  status light, light mode); mic picker hidden for a phone's built-in mic.
- Tests: unit, server (real Whisper service, fake model), browser (Playwright,
  phone and desktop, dropout proxy); GPU replay regression; pre-commit guard;
  GitHub Actions; Dependabot.
- Stack: Python 3.13, CUDA 12.9.2, everything pinned (uv.lock with hashes,
  images by digest), FastAPI lifespan, healthchecks; frontend as checked ES modules.
- talkcheck without AI models: Whisper as its own service (OpenAI-compatible API),
  Ollama and Whisper reached over HTTP; compose profiles for one or several machines.
