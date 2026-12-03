# talkcheck-stt on the CPU: faster-whisper behind the OpenAI transcription API.
# No CUDA, so it is small and builds for linux/amd64 and linux/arm64 (Apple Silicon, Raspberry Pi 5).
# The GPU variant is stt/Dockerfile.cuda (compose profile `whisper-gpu`).
# Build from the repository root: docker build -f stt/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv

FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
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
