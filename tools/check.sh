#!/bin/sh
# Local checks. `tools/check.sh` = what the pre-commit hook runs (fast);
# `tools/check.sh all` adds the server and browser tests (~2 min).
# Needs: uv, and Node 26 for the web app (`npm ci` in web/ once).
set -e
cd "$(dirname "$0")/.."

# 1. Nothing private in what is about to be committed (public repository).
staged=$(git diff --cached --name-only --diff-filter=ACMR)
bad=$(printf '%s\n' "$staged" | grep -E '(^|/)data/|\.(wav|mp3|m4a|ogg|flac)$|(^|/)\.env$|\.local\.' || true)
if [ -n "$bad" ]; then
  echo "refusing to commit private files:"; echo "$bad"; exit 1
fi
if [ -n "$staged" ]; then
  # private IPv4 ranges and e-mail addresses in added lines (127.0.0.1 and noreply addresses are fine)
  leaks=$(git diff --cached -U0 -- . ':!uv.lock' ':!web/package-lock.json' | grep '^+' | grep -v '^+++' |
    grep -nE '\b(10\.[0-9]+\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+)\b|[A-Za-z0-9._%+-]+@(gmail|googlemail|gmx|web|outlook|hotmail|yahoo|icloud)\.[a-z]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.(local|lan|home|internal|localdomain)\b' || true)
  if [ -n "$leaks" ]; then
    echo "refusing to commit what looks like a LAN address or a personal e-mail:"; echo "$leaks"; exit 1
  fi
  # the commit's own author: a personal address or a machine name (an address at a .local host) would be
  # public in the history; use the GitHub noreply address (git config user.email)
  ident=$(git var GIT_AUTHOR_IDENT 2>/dev/null || true)
  if printf '%s' "$ident" | grep -qiE '@(gmail|googlemail|gmx|web|outlook|hotmail|yahoo|icloud)\.[a-z]+>|@[^ >]*\.(local|lan|home|internal|localdomain)>'; then
    echo "refusing to commit as \"${ident%>*}>\": set a public address, for example"
    echo "  git config user.email <id>+<user>@users.noreply.github.com"; exit 1
  fi
fi

# 2. Lint, types, tests.
uv run --frozen ruff check app stt tools tests
uv run --frozen ruff format --check app stt tools tests
uv run --frozen python tools/export_schema.py --check
(cd web && npm run -s gen:api -- --check && npm run -s gen:i18n -- --check && npm run -s lint && npm run -s check && npm test --silent)
if [ "$1" = all ]; then
  (cd web && npm run -s build)  # the browser tests run against the build
  # WebKit and Firefox need system libraries (`playwright install --with-deps webkit firefox`);
  # CI always runs both. Here, a browser that cannot start is left to CI.
  skip=""
  for b in webkit firefox; do
    uv run --frozen python -c "from playwright.sync_api import sync_playwright as p
with p() as pw: pw.$b.launch().close()" 2>/dev/null || { echo "($b cannot start here: its test is left to CI)"; skip="$skip and not $b"; }
  done
  if [ -n "$skip" ]; then
    uv run --frozen pytest -q -m "${skip# and }"
  else
    uv run --frozen pytest -q
  fi
else
  uv run --frozen pytest -q tests/test_unit.py
fi
