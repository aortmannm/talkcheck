# talkcheck

Open-source live checklist for talks: the browser streams microphone audio,
the app sends it to a Whisper service (faster-whisper, OpenAI transcription API)
and a local LLM via Ollama decides which talking points are covered. The app has
no AI models itself; both services are reached over HTTP. See README.md for the user view.

## Layout

| Path | |
|---|---|
| `app/talkcheck/` | The app as a package; module map and where new features go in [ARCHITECTURE.md](ARCHITECTURE.md). `protocol.py` is the contract for every REST and WebSocket message |
| `stt/server.py`, `stt/Dockerfile` (CPU, slim, amd64+arm64), `stt/Dockerfile.cuda` | The Whisper service: OpenAI-compatible `/v1/audio/transcriptions`, `/status`, keeps the model loaded; `small` on the CPU by default, `WHISPER_DEVICE=cuda` (compose profile `whisper-gpu`) for `large-v3-turbo` on the GPU, which retries when the GPU is full |
| `web/` | The web app: SvelteKit 3 + Svelte 5 + TypeScript, built to static files (no SSR) that the app serves. `src/lib/core/` is framework-free (talk/WebSocket/resume, IndexedDB buffer, capture worklet), `src/lib/state/` the rune stores, `src/lib/i18n/` the typed `t` over `locales/*.json`, `src/styles/tokens.css` the design tokens |
| `tests/` | `test_unit`, `test_server` (the real Whisper service with a fake model, fake Ollama, in `fakes.py`), `test_stt_service`, `test_browser` (Playwright against the built web app, marker `browser`; phone/tablet/desktop sizes; WebKit test marker `webkit`) |
| `tools/regress.py`, `tests/regress/` | Replay regression at 1× on the GPU host with expected results and delay limits; own recordings in `cases.local.json` |
| `tools/check.sh` | Pre-commit checks (privacy guard, ruff, contract up to date, Biome, svelte-check, Vitest, unit tests); `all` adds the build, server and browser tests |
| `locales/` | Every UI text, one JSON file per language (`en.json` is the reference); the web app bundles all of them, the server takes its English messages from `en.json` (`app/talkcheck/i18n.py`). `npm run gen:i18n` in `web/` checks every file against `en.json` and writes `messages.gen.ts` |
| `tools/export_schema.py` | `protocol.py` → `web/src/lib/api/openapi.json`; `npm run gen:api` in `web/` makes `types.gen.ts` |
| `entrypoint.sh` | Self-signed cert on first start, then uvicorn on 8443 |
| `tools/deploy.sh` | Deploy a git ref to the installation on this machine (`/opt/talkcheck`): keeps `:previous` images, rebuilds, warms the judge, runs the 1x regression, prints the version |
| `tools/dev.py` | Dev server without GPU: HTTPS on 8444, fake Whisper/Ollama (or `--real`), `--watch` rebuilds the web app |
| `tools/judge_eval.py`, `tests/judge_cases/` | Text-only judge check against the real Ollama: short transcript windows with traps, small talk and real hits, a few seconds each; run it before and after any prompt change |
| `tools/hourtest/` | 1-hour talk with 10 points on a known timeline (Piper, offline), run at 1x with load/RAM/GPU samples; `make_judge_cases.py` cuts eval cases from a run |
| `tools/screenshots.py`, `docs/` | README screenshots from `tools/dev.py` (fake models, no real data) |
| `tools/demo_gif.py` | `docs/demo.gif` for the README: an invented talk with the fake models, needs ffmpeg |
| `.github/workflows/images.yml` | On every release: app and CPU Whisper images for amd64 + arm64 to ghcr.io (`compose.yaml` pulls them, `--build` builds the checkout) |
| `tools/replay.py` | Stream a 16 kHz mono WAV into a running server, print ticks and delays |
| `tools/make_test_talk.py` | Synthesise a test talk with Piper |
| `examples/` | Sample German talk and its points |

## Protocol

Client sends one JSON config (`bullets`, `language`, `keep_audio` (default
true), `mode`), then binary Int16 PCM at 16 kHz, then `{"type":"stop"}`. During the
talk it may send `override` (a point set by hand; it sticks, the judge skips it; `status:
null` hands it back; an untick, `not_addressed`, hands it back from scratch and the
judge then sees only the speech after it for that point) and `points` (the whole list; points keep their key `bN`, new ones get
a fresh key, an edited point starts over, also one set by hand, judged only on speech after the edit) and `answer`
(what the speaker typed for a point so far, whole; the browser is the only writer, so the server
does not reply, and the browser resends all of them after a reconnect; beginning one also sends
an `override`). After the talk: `PUT /api/sessions/<id>/answers/<key>`. Server
sends `session` (id), `ready` (at once; audio is welcome even before the
models are loaded), `transcript`, `status`, `error`, `tick` (every 2 s, with
samples received, `stt` state and backlog) and finally `done` with the report.

The Whisper service loads its model at start and keeps it
(`WHISPER_IDLE_UNLOAD_S=0`), so another GPU user cannot take its memory between
talks. If loading fails with out-of-memory, its `/status` says `gpu_full`, it
answers 503 and retries every `WHISPER_RETRY_S`; the app polls `/status`, shows
the reason, records meanwhile and catches up. Any OpenAI-compatible server
without `/status` counts as ready while it answers. `GET /api/status` feeds the
start page's status light. If Ollama lacks the judge model, the app pulls it at start
(`JUDGE_AUTO_PULL`) and the light shows the download.

Reconnect: after a drop the browser keeps recording into memory + IndexedDB and
opens a new socket with `{"type":"resume","session_id":...}`. The server answers
`resumed` with `received` (samples) and the client resends from there. The
server keeps a detached session for `RESUME_GRACE_S`, then finishes it. Unknown
id: `error` with `code: unknown_session`; the browser then offers to evaluate
its own copy as a new session with `mode: "upload"`.

Storage: `data/sessions/<id>.json` (+ `.wav`) is the source of truth;
`data/talkcheck.db` (SQLite) is only an index, rebuilt on every start; the search
(`search.py`) is a plain substring search (300 one-hour talks: 14-275 ms), no FTS5.
Saved point lists are global, in `data/lists.json` (`/api/lists`); the browser keeps none.
During a talk the audio goes to `data/sessions/.<id>.pcm.part` (only when kept;
leftovers are removed at start); RAM holds just the untranscribed tail, and the browser
frees frames once the server acknowledged them and IndexedDB stored them.
After `done` the summary runs in the background (`/api/sessions/<id>/summary`,
cancel with `.../summary/cancel`); the page asks whether to keep audio + text,
text only, or nothing.

## Rules

- **Before each commit** `tools/check.sh` runs as the git hook (`git config
  core.hooksPath .githooks`); run `tools/check.sh all` for anything beyond
  docs. CI on GitHub runs the same without a GPU.
- **Dependencies** only through `uv.lock` (Python, with hashes), `web/package.json`
  (exact versions, `web/package-lock.json`) and digests in `Dockerfile`/`compose.yaml`. Dependabot
  proposes updates; take them only with green CI and a GPU replay.

- **Public repository.** Never commit recordings, transcripts, `.env`, IPs,
  hostnames or anything personal. Machine-specific notes go in
  `CLAUDE.local.md` and `*.local.*` (git-ignored).
- **Only the user's own microphone is recorded** (owner's decision 2026-12-23, privacy):
  no tab, system or call audio, and keep echo cancellation on. In a video call the other
  person's answers are therefore missing from the transcript; the user types them. Do not
  suggest answers from the transcript: tried, the model passed off the user's own words as
  the other person's.
- **Measure, don't guess.** Every judge or STT change gets a replay of the
  example talk at real speed (`tools/replay.py ... 1`) before and after, and
  the result (ticks, delays, wrong calls) goes in the commit message.
- Status only moves forward: not_addressed → announced_for_later → mentioned → explained.
  The one exception is the speaker's own override, which may go back.
- Write English. UI text goes in `locales/en.json` and, translated, every other
  `locales/*.json`, never inline; then `npm run gen:i18n` in `web/` (a key, placeholder or
  plural form missing in any file fails it, the build and the tests). The server sends
  codes, the browser shows the text for the code.
- The web app must work on a LAN without internet: no CDN, fonts or icons from
  elsewhere (the build fails on external URLs).
- **Stay PWA-ready** (the PWA itself waits for a trusted cert, see TODO.md):
  static SPA build with hashed assets, no SSR, nothing from other hosts,
  every route survives a reload, safe-area insets and theme-color kept, no
  flows that assume a browser tab (no `window.open`, no popups), anything the
  user must not lose goes to IndexedDB first. HTTPS stays mandatory: browsers
  only allow the microphone in a secure context.

## Findings so far

Measured on an entry-level 8 GB NVIDIA card and a 6-core desktop CPU.

- **Whisper on the CPU, judge alone on the GPU (the default since
  2026-11-17):** `small` int8 needs 1.0 s per 5 s piece on 6 cores (1.1 s on 4);
  `medium` 3.1 s and `large-v3-turbo` 4.3 s are too slow. With the GPU to
  itself the judge writes 24 instead of 16 tokens/s and a pass takes 5.5 s
  instead of 11.4 s (median). Real-time replay, s from sentence to tick:
  example talk 17.6/31.2/17.5/22.4y/6.3y -> 12.3/7.8/8.0/16.4y/6.2y; own
  74 s test 6.4/7.5 -> 5.2/6.3; both combined (7 points) 28.8/32.8/27.2/
  37.1y/29.6y/22.8/14.2 -> 11.7/10.0/10.1/13.8y/12.0y/7.9/11.2; 0 wrong calls
  in 28. Load average ~5 on 6 cores during a talk, the app stayed responsive.
  `small` hears some words differently from `large-v3-turbo` (11 % on the
  example talk) but got the user's own test more completely.

- **Judge on the CPU (2026-12-23, 6 cores, example talk at 1x):** one check of up to five
  points takes 12-72 s with `qwen3:4b-instruct` and 16-73 s with `qwen3:4b`, so every tick came
  after the 68 s talk. Use `qwen3:4b-instruct` for 8 GB of RAM: 3 of 3 runs right, summary in about
  a minute. `qwen3:4b` is now a model that always reasons first: its summaries were unfinished
  after minutes and contained the reasoning, and it wrongly ticked "Next step" ✅ in 2 of 5 runs.
  `qwen3:8b` on the CPU was not measured (too little RAM next to the live installation).
- **A failed last check after Stop** came from an earlier talk's unfinished summary that got into
  Ollama first (one request at a time), not from the judge; fixed in 0.6.1
  (`LiveSessions.talk_running`). To reproduce, replay two talks in a row and leave the first
  one's summary running.

- **STT:** `large-v3-turbo` with `int8_float16` handles 5 s of audio in 1.8 s
  with the GPU to itself. `float16` is 4× slower on this card, `medium` is
  slower, and `small` makes German mistakes. VAD costs nothing measurable.
  Whisper always encodes a 30 s window, so cost per call is roughly fixed.
- **1-hour talk, 10 points (`tools/hourtest/`, 2026-11-18):** speed stays
  flat (judge pass 14.5 s with 10 open points, Whisper 1.5-1.8 s per piece,
  ticks 12-25 s after the sentence even after 50 min). Two problems found
  and fixed: Ollama's llama-server prompt cache in RAM (default 8 GiB) ran
  the machine out of memory every ~16 min (runner died, HTTP 500) - now
  `LLAMA_ARG_CACHE_RAM=0`; and the model invented a quote from the point's
  own words whose words were all somewhere in 90 s of transcript - the quote
  must now be a contiguous passage (small Whisper spelling differences
  allowed). Still open: "zwei Tage pro Woche" was ticked from "zwei Tage pro
  Monat" in an unrelated sentence, and unrelated small talk gives a few 🟡.
- **Judge traps, text-only eval (`tools/judge_eval.py`, `tests/judge_cases/`,
  2026-11-18):** 28 short cases cut from the 1-hour run and the example talk
  (traps at several window positions, small talk, real hits), a few seconds
  each against the real Ollama, deterministic at temperature 0. Main fails 4:
  "zwei Tage pro Monat" (saved work) ticks "Homeoffice zwei Tage pro Woche"
  green at 2 of 4 window positions, and "Störung am Wochenende behoben" makes
  "server migration" yellow. Tried and rejected: a prompt rule "still has to
  be discussed/decided is never explained" (4 fails, just at other positions)
  and adding "the quote must be about the point's own subject" (12 fails:
  every position of the Homeoffice case and the "risks later" announcement
  lost). The live furniture-trap ✅ from the second hour run does not
  reproduce from its saved window. Run the eval before and after any prompt
  change; it is the quick check, the hour test is for stability.
- **Announced for later (2026-11-18):** the model calls "müssen wir noch über das
  weitere Vorgehen reden" 🟡. A rule after the model fixes it: if the quote's sentence
  defers the topic (German/English phrases in `judge._DEFER`), the status is capped at
  ⏳. "Entscheiden wir noch" is left out on purpose (a decision can be the point).
  judge_eval: 11 → 6 wrong runs of 84/87, but most of the difference is run-to-run
  variance in the "zwei Tage pro Monat" cases (a rerun on main: 0 of 12 wrong);
  affected cases: Next step 🟡 → ⏳ 3/3, "Schulung … müssen wir noch reden" 🟡 → ⏳
  12/12, parking ⏳ 3/3, nothing else changed. 1x replay of the example talk: Next step
  🟡 → ⏳ (2 of 2 runs); Risk stays 🟡 because Whisper `small` drops "dazu sage ich
  später noch etwas" from the transcript. If the model leaves the quote empty ("I will
  come back to the budget later" → ☐), the rule cannot help.
- **Judge prompt:** asking for a bare 0-1 score per point failed: the model
  scored clearly explained points 0. Asking it to *quote first, then
  classify* works. That is the current design.
- **4B vs 8B:** `qwen3:4b` is literal. It missed a point made by example
  (colours listed instead of the word "colourful"), and ticked "next step"
  from "we still need to talk about next steps". `qwen3:8b` gets both right.
- **Tried and rejected:**
  - A second yes/no check before ✅ (`VERIFY=1`): too strict, nothing turned
    green.
  - One-letter A/B/C answers with logprobs via raw prompt and prefilled
    "Answer:": fast (0.5 s per point), but the model says "A" for points not
    yet spoken. Unusable without reasoning.
  - Answering only for points whose status moves up (current status in the
    prompt, a list of changes): fewer tokens, but it promoted "Next step" to
    ✅ on "we still need to talk about how to proceed" in 5 of 6 runs and
    sometimes attached another point's quote (branch `judge-latency`,
    `tools/judge_bench.py` there).
  - Incremental judge (2026-11-18, branch `judge-fast`): only the text since the
    last pass, earlier text as context, answers only for touched points. Passes
    2-3x shorter (9 points: 4.7 instead of 11.8 s, ticks 7-12 instead of 12-34 s
    after the sentence), but with a few seconds of new text the model ticks some
    point from nearly every sentence: 2-3 wrong ✅ per replay with 5, 7 and 9
    points, as an array of hits and as a keyed object.
  - Transcript before the points + a judge window moving in 30 s steps, so
    Ollama reuses its cached prompt: shorter passes only while Whisper shared
    the GPU; with the judge alone the ticks came later. 3 s audio pieces
    instead of 5 s: no earlier ticks, twice the Whisper calls.
- **Delay:** judge time grows with open points, because a quote is written
  for each one. With 2 points a tick comes ~7 s after the sentence; with 5,
  16-36 s. Real calls with a few points felt fast to the user, including
  ☐ → 🟡 → ✅ when a topic was first touched and later delivered.

## Next

The open work lives in [TODO.md](TODO.md); keep it there, not here.
