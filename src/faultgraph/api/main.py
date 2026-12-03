import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from faultgraph import __version__
from faultgraph.api.routes import health, knowledge
from faultgraph.domain.errors import BundleError
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import load_current_bundle
from faultgraph.storage import db

logger = logging.getLogger("uvicorn.error")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        conn = db.connect(settings.db_path)
        try:
            db.migrate(conn)
        finally:
            conn.close()
        try:
            app.state.bundle = load_current_bundle(settings.index_root)
        except BundleError as exc:
            # Readiness reports the missing index; the process still starts.
            logger.warning("no index bundle loaded: %s", exc)
            app.state.bundle = None
        yield

    app = FastAPI(title="FaultGraph API", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.bundle = None
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(knowledge.router, prefix="/api/v1")
    return app
