from pathlib import Path

from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import build_bundle


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None, db_path=tmp_path / "fg.sqlite3", index_root=tmp_path / "indexes"
    )


def test_live_reports_ok(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path))) as client:
        response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ready_with_a_migrated_database_and_a_bundle(tmp_path: Path, corpus: Path) -> None:
    settings = _settings(tmp_path)
    build_bundle(corpus, settings.index_root)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "profile": "local",
        "components": {"database": "ok", "index": "ok", "worker": "failed"},
    }


def test_not_ready_when_the_schema_is_missing(tmp_path: Path) -> None:
    # No lifespan: the database is never migrated and no bundle is loaded.
    client = TestClient(create_app(_settings(tmp_path)))
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["components"] == {
        "database": "failed",
        "index": "failed",
        "worker": "failed",
    }
