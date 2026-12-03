from pathlib import Path

from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.domain.settings import Settings


def _settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, db_path=tmp_path / "fg.sqlite3")


def test_live_reports_ok(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path))) as client:
        response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ready_after_startup_migration(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path))) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "profile": "local",
        "components": {"database": "ok"},
    }


def test_not_ready_when_the_schema_is_missing(tmp_path: Path) -> None:
    # No lifespan: the database is never migrated.
    client = TestClient(create_app(_settings(tmp_path)))
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["components"] == {"database": "failed"}
