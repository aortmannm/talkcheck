# The talkcheck app: web page, sessions, history. No AI models, no GPU, no CUDA.
# Whisper and Ollama are reached over HTTP (WHISPER_URL, OLLAMA_URL).
# Images pinned by digest; Dependabot proposes updates.
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

# The web app: built here, only its static files go into the final image (no Node at runtime).
FROM node:26.15.1-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# the UI texts, one file per language; src/lib/i18n reads ../../../../locales = /locales
COPY locales /locales
RUN npm run build

FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
RUN apt-get update && apt-get install -y --no-install-recommends openssl curl \
 && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv

# Exactly the packages in uv.lock (with hashes), without the Whisper extra and dev tools.
ENV UV_PYTHON_PREFERENCE=only-system UV_PROJECT_ENVIRONMENT=/venv \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1
WORKDIR /src
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app /app
# the same texts for the server's English messages (app/talkcheck/i18n.py: /app/talkcheck/../../locales)
COPY locales /locales
COPY --from=web /web/build /app/web
ENV WEB_DIR=/app/web
COPY entrypoint.sh /entrypoint.sh
WORKDIR /app
# Liveness only; whether Whisper and Ollama are ready is /api/status.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -skf https://localhost:8443/api/health || exit 1
ENTRYPOINT ["/bin/sh", "/entrypoint.sh"]
