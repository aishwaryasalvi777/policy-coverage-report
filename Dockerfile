# Public demo image: the API + the built web UI. Live AI is off (POLICY_REPORT_PUBLIC=1), except
# for a logged-in user who pastes their own API key (needs APP_USER/APP_PASSWORD set on the host).
# No server key and no Claude CLI are in this image, so nothing else can make an AI call.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 \
    POLICY_REPORT_PUBLIC=1
WORKDIR /app

# dependencies first (cached unless pyproject/uv.lock change)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend ./backend
COPY scripts ./scripts
COPY samples ./samples
COPY saved_ai ./saved_ai
COPY web/dist ./web/dist
RUN uv sync --frozen --no-dev

# the Allstate sample is not redistributed in the repo: download it from the regulator at build time
RUN uv run python scripts/fetch_samples.py

RUN useradd --create-home app && mkdir -p data && chown -R app:app /app
USER app
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 10000
CMD ["sh", "-c", "python scripts/seed_demo.py && exec uvicorn policy_report.api:app --host 0.0.0.0 --port ${PORT:-10000}"]
