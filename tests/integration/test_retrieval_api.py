from pathlib import Path

from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import build_bundle
from tests.conftest import FakeEmbedder, FakeReranker


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None, db_path=tmp_path / "fg.sqlite3", index_root=tmp_path / "indexes"
    )


def test_search_returns_stages_and_excerpts(
    tmp_path: Path, corpus: Path, embedder: FakeEmbedder, reranker: FakeReranker
) -> None:
    settings = _settings(tmp_path)
    build_bundle(corpus, settings.index_root, embedder=embedder)
    with TestClient(create_app(settings, embedder, reranker)) as client:
        response = client.post("/api/v1/retrieval/search", json={"query": "gamma text"})
    assert response.status_code == 200
    body = response.json()
    assert body["capabilities"] == {"dense": True, "reranker": True}
    assert body["result"]["degraded"] is False
    assert body["excerpts"][0]["section_id"] == "doc-one#second"
    assert [e["chunk_id"] for e in body["excerpts"]] == body["result"]["selected"]


def test_without_models_the_search_is_lexical_and_flagged(tmp_path: Path, corpus: Path) -> None:
    settings = _settings(tmp_path)
    build_bundle(corpus, settings.index_root)
    with TestClient(create_app(settings)) as client:
        body = client.post("/api/v1/retrieval/search", json={"query": "alpha"}).json()
    assert body["capabilities"] == {"dense": False, "reranker": False}
    assert body["result"]["degraded"] is True
    assert body["excerpts"]


def test_invalid_requests_and_missing_index(tmp_path: Path, corpus: Path) -> None:
    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        missing = client.post("/api/v1/retrieval/search", json={"query": "alpha"})
        assert missing.status_code == 503
    build_bundle(corpus, settings.index_root)
    with TestClient(create_app(settings)) as client:
        for payload in ({"query": ""}, {"query": "x" * 501}, {"query": "a", "mode": "magic"}):
            assert client.post("/api/v1/retrieval/search", json=payload).status_code == 422
