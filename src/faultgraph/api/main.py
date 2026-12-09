import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from faultgraph import __version__
from faultgraph.api import errors
from faultgraph.api.admission import Admission
from faultgraph.api.routes import (
    evaluations,
    health,
    investigations,
    knowledge,
    retrieval,
    scenarios,
    sessions,
)
from faultgraph.application.investigation_jobs import InvestigationService
from faultgraph.application.scenario_runs import ScenarioService
from faultgraph.domain.errors import BundleError
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import load_current_bundle
from faultgraph.retrieval.contracts import EmbeddingProvider, Reranker
from faultgraph.scenarios.presets import load_presets
from faultgraph.scenarios.replay import load_replays
from faultgraph.storage import db
from faultgraph.wiring import build_searcher, load_embedder, load_reranker

logger = logging.getLogger("uvicorn.error")


def create_app(
    settings: Settings | None = None,
    embedder: EmbeddingProvider | None = None,
    reranker: Reranker | None = None,
) -> FastAPI:
    """Build the API. Models can be injected; otherwise `local_models` decides."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        conn = db.connect(settings.db_path)
        try:
            db.migrate(conn)
        finally:
            conn.close()
        try:
            bundle = load_current_bundle(settings.index_root)
            models = (embedder, reranker)
            if settings.local_models and embedder is None and reranker is None:
                models = (load_embedder(settings), load_reranker(settings))
            app.state.searcher = build_searcher(bundle, *models)
            app.state.bundle = bundle
        except BundleError as exc:
            # Readiness reports the missing index; the process still starts.
            logger.warning("no index bundle loaded: %s", exc)
            app.state.bundle = None
            app.state.searcher = None
        yield

    app = FastAPI(title="FaultGraph API", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.bundle = None
    app.state.searcher = None
    app.state.scenarios = ScenarioService(
        settings,
        load_presets(settings.presets_dir),
        replays=load_replays(settings.replays_dir),
    )
    app.state.investigations = InvestigationService(
        settings,
        app.state.scenarios,
        lambda: app.state.bundle.manifest.index_version if app.state.bundle else None,
    )
    app.state.streams = {}
    app.state.admission = Admission(settings)
    errors.install(app, settings.allowed_origins)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(knowledge.router, prefix="/api/v1")
    app.include_router(retrieval.router, prefix="/api/v1")
    app.include_router(sessions.router, prefix="/api/v1")
    app.include_router(scenarios.router, prefix="/api/v1")
    app.include_router(investigations.router, prefix="/api/v1")
    app.include_router(evaluations.router, prefix="/api/v1")
    return app
