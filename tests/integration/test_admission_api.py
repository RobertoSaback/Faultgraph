"""Abuse limits of a public deployment, exercised through the API."""

import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.application.scenario_runs import ScenarioService
from faultgraph.domain.errors import QuotaExceededError
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import build_bundle
from faultgraph.scenarios.presets import load_presets
from faultgraph.storage import db, quota, scenario_store

REPO = Path(__file__).resolve().parents[2]
API = "/api/v1"
NOW_MS = 1_800_000_000_000
MakeApp = Callable[..., tuple[FastAPI, TestClient]]


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "db_path": tmp_path / "fg.sqlite3",
        "index_root": tmp_path / "indexes",
        "presets_dir": REPO / "data" / "scenarios" / "presets",
        **overrides,
    }
    return Settings.model_validate({"_env_file": None, **values})


@pytest.fixture
def make_app(tmp_path: Path) -> Iterator[MakeApp]:
    clients: list[TestClient] = []

    def make(**overrides: object) -> tuple[FastAPI, TestClient]:
        app = create_app(_settings(tmp_path, **overrides))
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return app, client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def test_one_client_cannot_open_sessions_without_limit(make_app: MakeApp) -> None:
    app, _ = make_app(max_sessions_per_client_per_hour=2)
    for _ in range(2):
        assert TestClient(app).post(f"{API}/sessions").status_code == 201
    refused = TestClient(app).post(f"{API}/sessions")
    assert refused.status_code == 429
    assert int(refused.headers["Retry-After"]) >= 1
    assert refused.json()["code"] == "quota_exceeded"
    assert refused.json()["retryable"] is True


def test_a_forged_forwarded_for_header_does_not_buy_more_sessions(make_app: MakeApp) -> None:
    app, _ = make_app(max_sessions_per_client_per_hour=1)
    first = TestClient(app).post(f"{API}/sessions", headers={"X-Forwarded-For": "198.51.100.1"})
    second = TestClient(app).post(f"{API}/sessions", headers={"X-Forwarded-For": "198.51.100.2"})
    assert (first.status_code, second.status_code) == (201, 429)


def test_behind_a_trusted_proxy_each_visitor_has_their_own_allowance(make_app: MakeApp) -> None:
    app, _ = make_app(max_sessions_per_client_per_hour=1, trusted_proxy_hops=1)

    def open_session(address: str) -> int:
        client = TestClient(app)
        return client.post(f"{API}/sessions", headers={"X-Forwarded-For": address}).status_code

    assert open_session("198.51.100.1") == 201
    assert open_session("198.51.100.2") == 201
    assert open_session("198.51.100.1") == 429


def test_a_visitor_who_has_a_session_is_not_counted_again(make_app: MakeApp) -> None:
    _, client = make_app(max_sessions_per_client_per_hour=1)
    assert client.post(f"{API}/sessions").status_code == 201
    for _ in range(5):
        assert client.post(f"{API}/sessions").status_code == 200


def test_the_daily_session_total_survives_a_restart(make_app: MakeApp) -> None:
    app, _ = make_app(max_sessions_global_per_day=2, max_sessions_per_client_per_hour=100)
    for _ in range(2):
        assert TestClient(app).post(f"{API}/sessions").status_code == 201
    restarted, _ = make_app(max_sessions_global_per_day=2, max_sessions_per_client_per_hour=100)
    refused = TestClient(restarted).post(f"{API}/sessions")
    assert refused.status_code == 429
    assert "today" in str(refused.json()["message"])


def test_searches_are_limited_per_client(make_app: MakeApp, tmp_path: Path, corpus: Path) -> None:
    build_bundle(corpus, tmp_path / "indexes")
    _, client = make_app(max_searches_per_client_per_minute=3)
    codes = [
        client.post(f"{API}/retrieval/search", json={"query": "alpha"}).status_code
        for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]


def test_a_search_beyond_the_in_flight_limit_is_refused_at_once(
    make_app: MakeApp, tmp_path: Path, corpus: Path
) -> None:
    build_bundle(corpus, tmp_path / "indexes")
    app, client = make_app(max_searches_in_flight=1)
    with app.state.admission.searches_in_flight.hold() as held:
        assert held
        busy = client.post(f"{API}/retrieval/search", json={"query": "alpha"})
    assert busy.status_code == 503
    assert busy.headers["Retry-After"] == "1"
    assert client.post(f"{API}/retrieval/search", json={"query": "alpha"}).status_code == 200


def test_one_client_cannot_start_scenario_runs_without_limit(make_app: MakeApp) -> None:
    app, _ = make_app(max_scenario_runs_per_client_per_hour=2)
    codes = []
    for _ in range(3):
        # A new session each time: the per-session limit alone would not stop this.
        visitor = TestClient(app)
        visitor.post(f"{API}/sessions")
        codes.append(
            visitor.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"}).status_code
        )
    assert codes == [201, 201, 429]


def test_the_daily_run_total_is_not_given_back_by_clearing(make_app: MakeApp) -> None:
    app, _ = make_app(max_scenario_runs_global_per_day=2)
    visitor = TestClient(app)
    visitor.post(f"{API}/sessions")
    for _ in range(2):
        assert (
            visitor.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"}).status_code == 201
        )
    assert visitor.post(f"{API}/session/clear", json={"scope": "all"}).status_code == 200
    other = TestClient(app)
    other.post(f"{API}/sessions")
    refused = other.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"})
    assert refused.status_code == 429


def test_concurrent_requests_cannot_exceed_the_run_quota(tmp_path: Path) -> None:
    """The check and the insert are one transaction, so racing requests cannot both pass."""
    settings = _settings(
        tmp_path, max_scenario_runs_per_session_per_day=3, max_scenario_runs_global_per_day=1000
    )
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    conn.close()
    service = ScenarioService(settings, load_presets(settings.presets_dir), lambda: NOW_MS)
    _, session = service.create_session()
    barrier = threading.Barrier(8)
    outcomes: list[str] = []

    def start() -> None:
        barrier.wait()
        try:
            service.create_run(session, "healthy", None)
            outcomes.append("created")
        except QuotaExceededError:
            outcomes.append("refused")

    threads = [threading.Thread(target=start) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert outcomes.count("created") == 3
    conn = db.connect(settings.db_path)
    try:
        stored = conn.execute("SELECT COUNT(*) FROM scenario_runs").fetchone()[0]
        counted = quota.used(conn, quota.SCENARIO_RUNS_GLOBAL, quota.utc_day(NOW_MS))
    finally:
        conn.close()
    assert stored == counted == 3


def test_too_many_open_streams_are_refused(make_app: MakeApp) -> None:
    app, client = make_app(max_event_streams=2)
    client.post(f"{API}/sessions")
    created = client.post(f"{API}/investigations", json={"question": "What is a DLQ?"}).json()
    app.state.streams.update({"ses_a": 1, "ses_b": 1})
    refused = client.get(created["events_url"])
    assert refused.status_code == 503


def test_expired_sessions_are_deleted_with_their_data_but_not_their_counts(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path, session_ttl_seconds=60)
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    conn.close()
    now = [NOW_MS]
    service = ScenarioService(settings, load_presets(settings.presets_dir), lambda: now[0])
    _, old = service.create_session()
    service.create_run(old, "lambda-timeout", None)
    now[0] += 120_000  # `old` has expired
    _, fresh = service.create_session()

    conn = db.connect(settings.db_path)
    try:
        assert scenario_store.purge_expired_sessions(conn, now[0]) == 1
        sessions = {row[0] for row in conn.execute("SELECT id FROM sessions")}
        leftovers = conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
        runs_today = quota.used(conn, quota.SCENARIO_RUNS_GLOBAL, quota.utc_day(NOW_MS))
    finally:
        conn.close()
    assert sessions == {fresh.session_id}
    assert leftovers == 0
    assert runs_today == 1
