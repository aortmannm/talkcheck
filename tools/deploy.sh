#!/bin/sh
# Deploy a git ref to the talkcheck that runs on this machine.
#
#   tools/deploy.sh [ref] [--no-regress]      ref defaults to origin/main
#
# 1. keeps the current images as :previous
# 2. checks out <ref> (detached) in $TALKCHECK_DIR (default /opt/talkcheck)
# 3. docker compose up -d --build, waits until Whisper is ready, warms the judge model
# 4. replay regression at 1x (tests/regress/cases.json, plus cases.local.json if present)
# 5. prints the running version; on a failure it tells how to switch back
#
# The test recordings live in $TALKCHECK_DIR/data/test (private, never in git).
set -e
DIR=${TALKCHECK_DIR:-/opt/talkcheck}
REF=origin/main
REGRESS=1
for a in "$@"; do
  case "$a" in
    --no-regress) REGRESS=0 ;;
    -*) echo "unknown option $a"; exit 2 ;;
    *) REF=$a ;;
  esac
done
cd "$DIR"
PORT=$(sed -n 's/^PORT=//p' .env 2>/dev/null); PORT=${PORT:-8443}

# Only a python process running regress.py counts, not a shell whose command line merely
# contains the name (a loop waiting for the regression would otherwise block every deploy).
# "[p]ython" keeps this pattern from matching a command line that quotes it.
if pgrep -f "^[^ ]*[p]ython[^ ]* .*tools/regress.py" >/dev/null; then
  echo "a replay regression is running here; wait until it is done"; exit 3
fi
git fetch -q origin
git rev-parse --verify -q "$REF^{commit}" >/dev/null || { echo "unknown ref: $REF"; exit 2; }
WAS=$(git rev-parse HEAD)
WAS_NAME=$(git describe --tags --always "$WAS")

# The image names of compose.yaml. Always built here from <ref>, never downloaded. Up to 0.6.0
# they were talkcheck:local and talkcheck-stt:local; those stay as they are, so the first
# deploy after that can go back to them.
unset TALKCHECK_VERSION
IMAGES="ghcr.io/aortmannm/talkcheck:latest ghcr.io/aortmannm/talkcheck-stt:latest talkcheck-stt-cuda:local"
for i in $IMAGES; do
  if docker image inspect "$i" >/dev/null 2>&1; then docker tag "$i" "${i%:*}:previous"; fi
done
git checkout -q --detach "$REF"
NOW=$(git describe --tags --always)
echo "deploying $NOW (was $WAS_NAME)"
docker compose up -d --build --remove-orphans 2>&1 | tail -3

ROLLBACK="cd $DIR && git checkout -q --detach $WAS && \
for i in $IMAGES; do if docker image inspect \${i%:*}:previous >/dev/null 2>&1; then docker tag \${i%:*}:previous \$i; fi; done && docker compose up -d --no-build"
fail() {
  echo
  echo "DEPLOY CHECK FAILED: $1"
  echo "back to $WAS_NAME: $ROLLBACK"
  if [ -t 0 ]; then
    printf "Switch back now? [y/N] "; read -r answer
    [ "$answer" = y ] && sh -c "$ROLLBACK" && echo "running $WAS_NAME again"
  fi
  exit 1
}

echo "waiting for the server and Whisper..."
i=0
until curl -sk "https://localhost:$PORT/api/status" | grep -q '"stt":"ready"'; do
  i=$((i + 1)); [ $i -gt 120 ] && fail "server or Whisper not ready after 4 minutes"; sleep 2
done
# the first talk after a start would otherwise wait for the judge model to load
docker exec talkcheck /venv/bin/python -c "
import os, httpx
httpx.post(os.environ['OLLAMA_URL'] + '/api/generate', timeout=600,
           json={'model': os.environ['JUDGE_MODEL'], 'prompt': '', 'keep_alive': '30m'})" \
  || fail "judge model did not load"
curl -sk "https://localhost:$PORT/api/status"; echo

if [ $REGRESS = 1 ]; then
  echo "replay regression at 1x (a few minutes)..."
  rm -rf /tmp/talkcheck-rt && mkdir -p /tmp/talkcheck-rt/tests
  cp -r tools examples /tmp/talkcheck-rt/ && cp -r tests/regress /tmp/talkcheck-rt/tests/
  docker exec talkcheck rm -rf /tmp/rt && docker cp /tmp/talkcheck-rt talkcheck:/tmp/rt
  docker exec talkcheck ln -sfn /data /tmp/rt/data
  LOCAL=""; [ -f tests/regress/cases.local.json ] && LOCAL=/tmp/rt/tests/regress/cases.local.json
  docker exec talkcheck /venv/bin/python /tmp/rt/tools/regress.py /tmp/rt/tests/regress/cases.json $LOCAL \
    --root /tmp/rt --out /data/regress.jsonl || fail "replay regression"
fi
echo "running: $NOW (previous images kept as :previous)"
