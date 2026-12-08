# MODELS=true adds the local embedding and reranking models (CPU-only PyTorch) and builds
# the index with dense vectors. Without it the image is small and search is lexical-only.
ARG MODELS=false

FROM python:3.12-slim AS build
ARG MODELS
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN if [ "$MODELS" = "true" ]; then EXTRA="--extra models"; fi; \
    uv sync --frozen --no-dev --no-install-project $EXTRA
COPY src ./src
RUN if [ "$MODELS" = "true" ]; then EXTRA="--extra models"; fi; \
    uv sync --frozen --no-dev --no-editable $EXTRA

FROM python:3.12-slim
ARG MODELS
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
    FAULTGRAPH_REPLAYS_DIR=/app/data/replays \
    FAULTGRAPH_EVALS_DIR=/app/evals/results \
    FAULTGRAPH_LOCAL_MODELS=$MODELS \
    HF_HOME=/app/models \
    OMP_NUM_THREADS=2 \
    TOKENIZERS_PARALLELISM=false \
    MALLOC_ARENA_MAX=2
# The models, at their pinned revisions, and the bundle are built into the image and
# served read-only. At run time nothing is downloaded.
RUN if [ "$MODELS" = "true" ]; then faultgraph fetch-models && faultgraph index --dense; \
    else faultgraph index; fi \
    && mkdir -p /app/models && chmod -R a-w /app/indexes /app/models
ENV HF_HUB_OFFLINE=1
USER faultgraph
WORKDIR /home/faultgraph
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=60s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready', timeout=2)"]
CMD ["faultgraph", "serve", "--host", "0.0.0.0", "--port", "8000"]
