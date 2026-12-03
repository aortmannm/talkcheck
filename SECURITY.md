# Security

## Reporting a vulnerability

Please report security problems privately through GitHub: on the repository page,
**Security → Report a vulnerability**. Do not open a public issue for them. You will
get an answer within a few days; this is a hobby project without a security team.

## What talkcheck is built for

talkcheck is meant for your own computer or a home network you trust:

- The web page and its API have **no login**. Anyone who can reach port 8443 can
  start talks, read every saved transcript, listen to recordings and delete them.
- The bundled Whisper service listens on `127.0.0.1` only, unless `WHISPER_BIND` is
  set; it checks a bearer token if `WHISPER_API_KEY` is set. Ollama has no login.
- The HTTPS certificate is self-signed unless you provide your own.

Do not forward its ports to the internet. For access from outside use a VPN
(Tailscale, WireGuard) or a reverse proxy that adds a login. Reports about the
missing login itself are known; reports about anything that breaks these limits
(for example reading files outside `data/`, or reaching other hosts through
talkcheck) are very welcome.
