from pathlib import Path

from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import build_bundle


def _client(tmp_path: Path, corpus: Path | None) -> TestClient:
    index_root = tmp_path / "indexes"
    if corpus is not None:
        build_bundle(corpus, index_root)
    settings = Settings(_env_file=None, db_path=tmp_path / "fg.sqlite3", index_root=index_root)
    return TestClient(create_app(settings))


def test_sources_and_chunks_are_served_from_the_bundle(tmp_path: Path, corpus: Path) -> None:
    with _client(tmp_path, corpus) as client:
        sources = client.get("/api/v1/knowledge/sources").json()
        assert sources["chunk_count"] == 4
        assert [s["source_id"] for s in sources["sources"]] == ["doc-one"]

        listed = client.get("/api/v1/knowledge/chunks", params={"source_id": "doc-one"}).json()
        assert listed["index_version"] == sources["index_version"]
        first = listed["chunks"][0]
        fetched = client.get(f"/api/v1/knowledge/chunks/{first['chunk_id']}")
        assert fetched.status_code == 200
        assert fetched.json() == first


def test_unknown_ids_return_404(tmp_path: Path, corpus: Path) -> None:
    with _client(tmp_path, corpus) as client:
        assert client.get("/api/v1/knowledge/chunks/chk_missing").status_code == 404
        missing = client.get("/api/v1/knowledge/chunks", params={"source_id": "doc-off"})
        assert missing.status_code == 404


def test_without_a_bundle_the_api_is_not_ready(tmp_path: Path) -> None:
    with _client(tmp_path, None) as client:
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 503
        assert ready.json()["components"] == {
            "database": "ok",
            "index": "failed",
            "worker": "failed",
        }
        assert client.get("/api/v1/knowledge/sources").status_code == 503
