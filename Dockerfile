# Container image for Thinko.
# Build:  docker compose build      Run:  docker compose up -d

FROM python:3.14-slim

# uv installs the exact dependency versions from uv.lock.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# Install dependencies first (cached as long as uv.lock does not change).
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project

# Then copy the application code.
COPY . /app

# The SQLite database lives in /app/db, which is mounted as a volume.
RUN mkdir -p /app/db
ENV THINKO_DATABASE_URL=sqlite:////app/db/thinko.db

EXPOSE 8000

# One worker only: rooms are kept in this process's memory.
# --proxy-headers: trust X-Forwarded-* headers from the reverse proxy (HTTPS).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
