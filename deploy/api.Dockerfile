FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 faultgraph \
    && mkdir -p /data && chown faultgraph:faultgraph /data
COPY --from=build /app/.venv /app/.venv
COPY data /app/data
COPY evals/results /app/evals/results
ENV PATH="/app/.venv/bin:$PATH" \
    FAULTGRAPH_DB_PATH=/data/faultgraph.sqlite3 \
    FAULTGRAPH_INDEX_ROOT=/app/indexes \
    FAULTGRAPH_SOURCES_FILE=/app/data/sources.yaml \
    FAULTGRAPH_PRESETS_DIR=/app/data/scenarios/presets \
    FAULTGRAPH_EVALS_DIR=/app/evals/results
# The bundle is built into the image and served read-only.
RUN faultgraph index && chmod -R a-w /app/indexes
USER faultgraph
WORKDIR /home/faultgraph
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready', timeout=2)"]
CMD ["faultgraph", "serve", "--host", "0.0.0.0", "--port", "8000"]
