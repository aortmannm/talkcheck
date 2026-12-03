# talkcheck-stt on the CPU: faster-whisper behind the OpenAI transcription API.
# No CUDA, so it is small and builds for linux/amd64 and linux/arm64 (Apple Silicon, Raspberry Pi 5).
# The GPU variant is stt/Dockerfile.cuda (compose profile `whisper-gpu`).
# Build from the repository root: docker build -f stt/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f AS uv

FROM python:3.13-slim-trixie@sha256:e48f59cdba69a3cbd9ed2cf0f348d90d45a8d350d98134cf1070bc106ee9ed90
RUN apt-get update && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv

# Exactly the packages in uv.lock (with hashes): the app's few plus the `stt` extra.
ENV UV_PYTHON_PREFERENCE=only-system UV_PROJECT_ENVIRONMENT=/venv \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1
WORKDIR /src
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --extra stt --no-install-project

COPY stt/server.py /stt/server.py
WORKDIR /stt
ENV WHISPER_DEVICE=cpu
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -sf http://localhost:8000/health || exit 1
CMD ["/venv/bin/uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
