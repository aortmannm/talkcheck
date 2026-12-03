# Contributing

Thanks for helping. Bug reports, setup reports from machines we have not tried
(Mac, Windows, other GPUs) and pull requests are all welcome.

## Set up

You need [uv](https://docs.astral.sh/uv/) and Node 26 (see `.nvmrc`).

```sh
uv sync                              # Python 3.13 and the locked dependencies
(cd web && npm ci)                   # the web app
git config core.hooksPath .githooks  # runs tools/check.sh before each commit
uv run playwright install chromium-headless-shell
uv run tools/dev.py --watch          # https://localhost:8444 with fake models, no GPU needed
```

[ARCHITECTURE.md](ARCHITECTURE.md) has the module map and where new features go;
`app/talkcheck/protocol.py` is the contract for every REST and WebSocket message.

## Before a pull request

- `tools/check.sh all` passes (lint, types, unit, server and browser tests, ~2 min;
  no GPU needed). CI runs the same.
- UI text goes into `locales/en.json` and every other `locales/*.json`, never inline;
  then `npm run gen:i18n` in `web/`.
- After changing `protocol.py`: `uv run tools/export_schema.py`, then
  `npm run gen:api` in `web/`.
- New dependencies only through `uv.lock` / `web/package-lock.json` with exact
  versions; Docker images pinned by digest.
- The web app must work without internet: no CDN, fonts or icons from other hosts.
- Changes to the judge prompt or speech-to-text: run `tools/judge_eval.py` and a
  real-time replay (`tools/replay.py <wav> <points> 1`) before and after, and put
  the numbers in the pull request.
- Never commit recordings, transcripts, `.env`, IP addresses or anything personal;
  the pre-commit check refuses the obvious cases.

One topic per pull request, with a short description of what changed and how you
tested it.
