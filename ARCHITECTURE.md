# Architecture

talkcheck is one small web app plus two model services it reaches over HTTP.

```
 Browser ──HTTPS + WebSocket──► talkcheck app (Python, no GPU)
                                   ├─HTTP─► Whisper service (stt/, or any OpenAI-compatible STT)
                                   └─HTTP─► Ollama (judge and summaries)
                                   └─files─► data/sessions/*.json + *.wav, data/talkcheck.db, data/lists.json
```

## The app: `app/talkcheck/`

| Module | Does | Depends on |
|---|---|---|
| `config.py` | Every setting (`settings`, from the environment) and fixed constants | – |
| `protocol.py` | **The contract**: every REST response and every WebSocket message as a Pydantic model | – |
| `storage.py` | `Reports`: JSON + WAV per session (the truth), `SearchIndex` (SQLite, rebuilt on start); `SavedLists`: the saved point lists in `data/lists.json` | config, search |
| `search.py` | How a query is read, what matches, the excerpts per session. **Pure**, no I/O | – |
| `services/stt.py` | `SttClient`: transcription API, follows the service's `/status` | config |
| `services/ollama.py` | `Ollama`: JSON-constrained chat, streaming, warm-up, model state, pulling a missing judge model at start | config |
| `services/judge.py` | `Judge` interface, `OllamaJudge` (quote, then classify), pure helpers (`judge_candidates`, `quote_is_real`) | ollama |
| `services/summaries.py` | `Summaries`: background summary per session, yields to live talks | storage, ollama |
| `sessions/model.py` | `SessionState`: a talk's state and its rules. **Pure**, no I/O | config, judge helpers |
| `sessions/live.py` | `LiveSession`: the asyncio loops (transcribe, judge, keepalive), connection, grace period; `LiveSessions` registry | everything above |
| `services/__init__.py` | `Services`: the container the routers use | – |
| `api/status.py`, `api/sessions.py`, `api/lists.py` | Thin REST routers with `response_model`s from `protocol` | services |
| `api/ws.py` | WebSocket `/ws`: start or resume a talk, feed audio, stop | sessions, protocol |
| `api/web.py` | Serves the built web app: hashed assets cached for good, `200.html` for every page path, gzip (not for audio) | config |
| `main.py` | `create_app()`: builds `Services`, lifespan, includes the routers | all |

Rules that keep it that way:

- Routers stay thin. Logic goes into a service or into `SessionState`.
- `SessionState` has no I/O, so every rule about points and audio can be unit-tested
  without a server.
- Code reads `settings.x` when it needs it and never copies it, so tests can monkeypatch
  one attribute.
- Every message that crosses the network is a model in `protocol.py`. Nothing sends a
  hand-built dict.

## Data flow of a talk

1. The browser opens `/ws` and sends a `StartConfig`. `api/ws.py` creates a `LiveSession`,
   registers it and answers `session`, then `ready`.
2. Binary frames (Int16 PCM, 16 kHz) are appended to `pcm`. `transcribe_loop` cuts 5-12 s
   pieces at a quiet spot (`_cut_point`), sends them to `SttClient` and appends `segments`.
   It then sends `transcript` and wakes the judge.
3. `judge_loop` gives the recent window and the still-open points to the `Judge`.
   `judge_candidates` keeps only real quotes and forward moves, and `advance` applies them.
   Then it sends `status`.
4. Every 2 s `keepalive` sends a `tick` (samples received, STT state, backlog).
5. The speaker may tick a point by hand (`Override`) or change the list (`SetPoints`). The
   point keys (`b0`, `b1`, … plus new ones) stay with their point; `StatusMsg` always carries
   the current list. A point set by hand is out of the judge's hands; a judge answer for a
   point that was changed meanwhile is dropped. The report lists the final points as `b0…`.
6. If the connection drops, the session waits `resume_grace_s`. The browser reconnects
   with `Resume`, gets `resumed.received` and resends from there.
7. On `stop` the rest is transcribed and judged. `Reports.write` saves JSON (+ WAV), the
   server sends `done` with the `Report`, and `Summaries.start` begins in the background.

## The contract and generated types

`tools/export_schema.py` writes `web/src/lib/api/openapi.json` (REST routes plus all WS
messages, with `ServerMessage` as a discriminated union). The frontend generates
TypeScript from it. CI fails if the file is out of date, so a protocol change is always
seen by the frontend's type check.

## Where new features go

| Feature | Where |
|---|---|
| A new rule about point status (e.g. a manual override that sticks) | A method on `SessionState` plus a unit test |
| A new browser → server message (e.g. `override`, `points`) | A model in `protocol.py`, a branch in the `api/ws.py` receive loop that calls the `SessionState` method, then `send(status_msg())` |
| A new server → browser message | A model in `protocol.py`, added to `ServerMessage` |
| Another judge strategy | A class with `judge`/`verify` in `services/judge.py`, chosen in `main.create_services`, compared with `tools/regress.py` |
| A new REST endpoint | A router function with a `response_model`, logic in a service |
| A new setting | A field on `Settings` (env name = field name in upper case), plus `compose.yaml` and `.env.example` |

## The web app: `web/`

SvelteKit 3 + Svelte 5 + TypeScript, built by `npm run build` into `web/build`
(in the image: `/app/web`) as a single-page app without server rendering. The
Python app serves it, so there is still one URL and one port.

| Path | Does |
|---|---|
| `src/lib/api/` | `openapi.json` and `types.gen.ts` (generated, do not edit), `client.ts` (typed REST calls) |
| `src/lib/core/` | **Framework-free TypeScript**: `talk.ts` (one talk: buffer, WebSocket, resend after a drop, backpressure, watchdog), `audio-store.ts` (IndexedDB copy of every frame), `capture.ts` + `capture.worklet.ts` (microphone → 16 kHz Int16 frames, level meter, file decoding, wake lock), `wav.ts`, `format.ts`, `storage.ts` |
| `src/lib/state/` | Svelte rune stores the components share: `settings` (localStorage), `lists` (saved point lists on the server; moves old browser lists there once), `server-status`, `mic`, `talk` (wraps `core/talk.ts` with a reactive view), `history` |
| `src/lib/components/` | `Header`, `ThemeSwitch`, `ActionBar`, `PointsTable`, `SummaryBox`, `AppDialog` (in-app replacement for `prompt()`/`confirm()`); `setup/`, `live/`, `history/` |
| `src/lib/i18n/` | `t` (typed by the generated `messages.gen.ts`) over the files in `/locales`; `catalog.ts` checks and compiles them, `lang.svelte.ts` picks the language |
| `src/routes/` | `/` (setup, then the live checklist), `/history`, `/history/[id]` |
| `src/styles/` | `tokens.css` (colours, radii, breakpoints; dark, light, forced theme), `base.css` (elements and shared building blocks); everything else is scoped in its component |

Rules:

- `core/` never imports Svelte, and components never talk to the WebSocket or
  IndexedDB directly. They use `state/`, which uses `core/`.
- `core/talk.ts` only changes a plain `TalkView` object and is tested with a
  fake socket. The UI turns its `line` and `phase` into text through `i18n`.
- Layout is mobile-first: one column under 640 px with the action bar at the
  bottom (safe-area insets), two columns from 640 px.
- Nothing is loaded from other hosts. The build fails on external URLs.

| Feature (frontend) | Where |
|---|---|
| Tap a point to override it | `live/LivePoints.svelte` → `state/talk` → `Talk.override()` sends `Override`; the rule is `SessionState.override` (done) |
| Edit points during a talk | `live/LivePoints.svelte` → `Talk.setPoints()` sends `SetPoints`; `SessionState.set_points` keeps keys stable (done) |
| Answers typed per point | `AnswerField.svelte`; during a talk `Talk.answer()` sends `Answer` (`SessionState.answer`), afterwards `state/answers.svelte.ts` saves with `PUT /api/sessions/<id>/answers/<key>` (`answer_report`) (done) |
| Search in the history | `search.py` finds and cuts excerpts; `core/search.ts` reads the query the same way and marks (`tests/search_cases.json` checks both), `core/find.ts` + `history/FindBar.svelte` highlight and step through an open session (done) |
| Timer | `live/Timer.svelte` reads `view.recorded_s` and `settings.targetMin`; levels in `core/lists.ts` (done) |
| Point lists as files | `core/lists.ts` (parse/export, pure), `setup/SavedLists.svelte` (done) |
| Saved point lists for every device | `api/lists.py` + `storage.SavedLists` (`data/lists.json`), `state/lists.svelte.ts`, `setup/SavedLists.svelte` (done) |
| Another UI language | `locales/<code>.json` with `en.json`'s keys (see below); no code change |
| Installable app (PWA) | Manifest, icons and a service worker for `_app/immutable` only. This needs a trusted certificate first (see TODO.md) |

## The Whisper service: `stt/server.py`

A separate image for the GPU machine. It offers `POST /v1/audio/transcriptions`
(OpenAI-compatible), `GET /status` and `GET /health`. It keeps the model loaded and retries
while the GPU is full. The app works with any compatible server instead.

## UI languages

Every text the UI shows is in `locales/<code>.json` at the repository root, `en.json` being
the reference. To add a language, copy `en.json` to e.g. `fr.json` (the name must be a code
`Intl` knows: `fr`, `pt-BR`), set `meta.name` to the language's own name, translate every
text and run `npm run gen:i18n` in `web/`: it lists every missing or extra key, a changed
placeholder and a missing plural form. Nothing else changes: the app bundles every file,
picks one from the browser's languages, and the header switch cycles through them.

- `{name}` is a placeholder; `t.setup.point({ n: 3 })`. Keep the same placeholders.
- A plural is an object of CLDR forms picked by `count`: `{"one": "1 list", "other": "{count} lists"}`.
  `gen:i18n` says which forms the language needs (e.g. `few` and `many` for Polish).
- A text that is the same as in English on purpose goes in `meta.sameAsEnglish`.
- New keys go in `en.json` first; `messages.gen.ts` is regenerated from it, so code using a
  key that does not exist, or with the wrong parameters, does not type-check.
- The server sends codes (`ErrorMsg.code`, `ApiErrorBody.code`, `SummaryStatus.step`) and its
  English `message` from `en.json` (`app/talkcheck/i18n.py`); a test checks every code has a text.
