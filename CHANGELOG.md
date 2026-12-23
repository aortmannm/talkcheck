# Changelog

## 0.6.1 – 2026-12-23

**Added**

- Prebuilt images on ghcr.io for every release: the app and the Whisper service on the CPU,
  for amd64 and arm64. `docker compose up -d` downloads them, or builds them if that fails;
  `docker compose up -d --build` builds your own checkout. `TALKCHECK_VERSION` picks a version.

**Fixed**

- Two talks in a row: if the first one's summary was not finished, it went on as soon as you
  pressed Stop in the second and got ahead of that talk's last check. The check came late or
  failed after two minutes, and points stayed open. Summaries now wait for the last check.

**Changed**

- README: a demo GIF (`tools/demo_gif.py`), a quick start at the top, measured speeds with and
  without a GPU, and what has not been tested (real Mac and Windows PCs).
- For computers with 8 GB of RAM the README and `.env.example` now recommend
  `qwen3:4b-instruct`. The name `qwen3:4b` has moved to a model that always reasons first: its
  summaries took many minutes on the CPU and contained the reasoning.

## 0.6.0 – 2026-12-23

**Added**

- Better search in the history. It finds parts of words ("kosten" finds
  "Personalkosten"), "exact phrases" in quotes, and ignores case, accents and umlaut
  dots. Each session shows up to three excerpts with the time in the talk, or whether it
  is a point, an answer or the summary; matches in its name are marked there. Click an
  excerpt to open the session right there: all matches are highlighted, ↑ ↓ go through
  them, and the recording waits at that place. The search stays in the address, so a
  reload and the back button keep it.

**Changed**

- `GET /api/sessions?q=` returns `hits` and `more_hits` per session instead of `snippet`,
  and no `search` flag: the search no longer needs SQLite's FTS5.

## 0.5.0 – 2026-12-23

**Added**

- Sessions can have a name: in the dialog after a talk or on the session's page in the
  history. The list shows it, the search finds it.

**Changed**

- History: the answer to a point has a visible field across the whole table, so it is
  plain that answers can be typed there afterwards.

## 0.4.0 – 2026-12-23

**Added**

- Type the answer to a point: ✎ opens a field under it, during the talk and
  afterwards on the same page or in the history. Meant for interviews, where the
  answer comes from the other person. Beginning an answer ticks the point. Answers
  are saved while you type and survive a dropped connection; the search finds them,
  the JSON download contains them and the summary uses them ("Write again" after a
  later change).

**Changed**

- The points during a talk are smaller (17-18 px instead of 20-26 px) and closer
  together, the quote takes one line, and covered points are dimmed, so more of the
  list fits on the screen and the open points stand out.

## 0.3.0 – 2026-12-14

**Added**

- "New list" on the start screen removes every talking point at once (after asking),
  instead of one at a time. Saved lists and the planned length stay.
- "⟳ Update “Name”" next to "Save as list": after loading a saved list, or saving
  one, it writes the edited points and planned length back to that same list
  instead of creating a new one. It is greyed out while nothing changed, and gone
  for a new, unsaved list (all points removed).

**Fixed**

- "Save as list" now offers the name of the list that was loaded or last saved,
  not the start of the first point.

## 0.2.1 – 2026-12-06

**Fixed**

- The history showed a talk's start time in the server's time zone (UTC in the
  container), one or two hours off. Start times are now stored in UTC and shown in
  the browser's local time.

**Changed**

- Base images updated to newer digests (Python, Node and Docker images, via
  Dependabot).

## 0.2.0 – 2026-12-03, first public release

talkcheck is a live checklist for talks: write down your points, talk, and each point
ticks itself once you have actually covered it. Everything runs on your own hardware.

**What it does**

- Live checklist with four states: not covered, announced for later, mentioned,
  covered. A point never moves backwards; quotes the judge cannot find in the
  transcript are discarded.
- Tick or untick points by hand (tap, or hold for every state), add and edit points
  while you talk, a timer against a planned length.
- Saved point lists on the server, the same on every device; import and export as
  JSON or plain text.
- Connection drops: the browser keeps recording, reconnects and sends what the server
  missed. A lost session can still be evaluated from the browser's copy.
- History with transcript, checklist result, a summary by the same local model,
  full-text search and the recording; after each talk you choose to keep audio and
  text, text only, or nothing.
- Rehearse from a recording instead of the microphone.
- English and German interface; phone, tablet and desktop layouts; light and dark.

**How it runs**

- Three containers or fewer: the app (no GPU), a Whisper service (faster-whisper,
  OpenAI transcription API; `small` on the CPU by default, `large-v3-turbo` on an NVIDIA
  GPU) and Ollama (`qwen3:8b` by default, pulled on first start).
- Mac and Windows: the Ollama app on the computer, Whisper and talkcheck in Rancher
  Desktop or Docker Desktop. Linux: everything in Docker, with or without an NVIDIA GPU.
- Models can run on another machine in the network (`WHISPER_URL`, `OLLAMA_URL`).
- No telemetry, no outside calls besides the model downloads; the web app loads
  nothing from other hosts.

**Known limits**

- No login: for your own computer or a trusted home network only (see SECURITY.md).
- A point ticks about 5–10 s after you finish it with a few points; with 5 or more
  open points it can take 15–30 s.
- The Mac and Windows setups have been checked on Linux with the same steps, not yet
  on many real machines. Reports are welcome.
- Self-signed certificate by default: browsers warn once; phones cannot install the
  page as an app without a trusted certificate.
