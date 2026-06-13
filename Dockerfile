# syntax=docker/dockerfile:1
# uv-managed image. The vector index is baked in at build time (no API key
# needed), so `docker run` serves a populated /healthz immediately; /ask only
# needs ANTHROPIC_API_KEY passed at runtime.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Install dependencies first for layer caching (source changes don't re-resolve).
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

# Copy the source (incl. the committed PDF corpus) and install the project.
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Build the Chroma index from the committed PDFs (downloads the embedding model
# only; no API key, and no network fetch of documents).
RUN uv run python -m policy_assistant.ingest

EXPOSE 8000
CMD ["uv", "run", "uvicorn", "policy_assistant.api:app", "--host", "0.0.0.0", "--port", "8000"]
