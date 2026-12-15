FROM ghcr.io/astral-sh/uv:0.13.14 AS uv

FROM python:3.12.16-slim-trixie AS base
# One thread per calculation: requests already run side by side, and lists are small.
# With more, the threads wait for each other, and a list takes twice as long (FEAT-026).
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    OPENBLAS_NUM_THREADS=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH"
WORKDIR /app
RUN useradd --uid 10001 --create-home app

FROM base AS deps
COPY --from=uv /uv /bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

FROM deps AS dev
RUN uv sync --locked
ENV COVERAGE_FILE=/tmp/.coverage MYPY_CACHE_DIR=/tmp/mypy RUFF_CACHE_DIR=/tmp/ruff
COPY alembic.ini ./
COPY app app
COPY tests tests
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM base AS prod
COPY --from=deps /opt/venv /opt/venv
# Processes of the API, read by uvicorn. Python only uses one processor in each (FEAT-060).
# /metrics adds up what each of them writes in this folder.
ENV WEB_CONCURRENCY=4 PROMETHEUS_MULTIPROC_DIR=/tmp/metrics
RUN install -d -o app /tmp/metrics
COPY alembic.ini ./
COPY app app
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
