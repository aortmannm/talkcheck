#!/bin/sh
# Self-signed certificate: browsers only allow the microphone on HTTPS.
set -e
mkdir -p /data/certs
if [ ! -f /data/certs/cert.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=talkcheck" \
    -addext "subjectAltName=DNS:localhost,DNS:talkcheck${HOST_IP:+,IP:$HOST_IP}" \
    -keyout /data/certs/key.pem -out /data/certs/cert.pem 2>/dev/null
fi
exec /venv/bin/uvicorn talkcheck.main:app --host 0.0.0.0 --port 8443 \
  --ssl-keyfile /data/certs/key.pem --ssl-certfile /data/certs/cert.pem --ws-max-size 1048576
