import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.application.scenario_runs import ScenarioService
from faultgraph.domain.enums import DataMode, ToolStatus
from faultgraph.domain.models import TimeRange
from faultgraph.domain.settings import Settings
from faultgraph.providers.simulated_telemetry import SimulatedTelemetryProvider
from faultgraph.providers.telemetry import ObservationContext
from faultgraph.scenarios.presets import load_presets
from faultgraph.scenarios.topology import RESOURCE_IDS
from faultgraph.storage import db

REPO = Path(__file__).resolve().parents[2]
API = "/api/v1"
AppClient = tuple[FastAPI, TestClient]


class FakeTime:
    def __init__(self) -> None:
        self.ms = 1_800_000_000_000

    def __call__(self) -> int:
        return self.ms


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        db_path=tmp_path / "fg.sqlite3",
        index_root=tmp_path / "indexes",
        presets_dir=REPO / "data" / "scenarios" / "presets",
        max_scenario_runs_per_session_per_day=4,
    )


@pytest.fixture
def clock() -> FakeTime:
    return FakeTime()


@pytest.fixture
def app_client(settings: Settings, clock: FakeTime) -> Iterator[AppClient]:
    app = create_app(settings)
    with TestClient(app) as client:
        app.state.scenarios = ScenarioService(settings, load_presets(settings.presets_dir), clock)
        yield app, client


def _visitor(app: FastAPI) -> TestClient:
    client = TestClient(app)
    assert client.post(f"{API}/sessions").status_code == 201
    return client


def test_the_four_starting_presets_load_and_hide_their_configuration(app_client: AppClient) -> None:
    _, client = app_client
    body = client.get(f"{API}/scenarios/presets").json()
    assert {p["preset_id"] for p in body["presets"]} == {
        "healthy",
        "sqs-backlog",
        "lambda-timeout",
        "insufficient-evidence",
    }
    assert all(set(p) == {"preset_id", "version", "title", "description"} for p in body["presets"])
    assert "worker_timeout_s" in body["config_schema"]["properties"]


def test_opening_a_session_twice_keeps_the_first(app_client: AppClient) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    again = visitor.post(f"{API}/sessions")
    assert again.status_code == 200 and "set-cookie" not in again.headers
    conn = db.connect(app.state.settings.db_path)
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    conn.close()
    stale = TestClient(app, cookies={"fg_session": "not-a-session"})
    assert stale.post(f"{API}/sessions").status_code == 201


def test_scenario_routes_need_a_session(app_client: AppClient) -> None:
    app, _ = app_client
    anonymous = TestClient(app)
    assert anonymous.get(f"{API}/session").status_code == 401
    assert anonymous.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"}).status_code == 401
    anonymous.cookies.set("fg_session", "forged")
    assert anonymous.get(f"{API}/session").status_code == 401


def test_the_session_cookie_is_http_only_and_the_token_is_not_stored(
    app_client: AppClient, settings: Settings
) -> None:
    app, _ = app_client
    client = TestClient(app)
    response = client.post(f"{API}/sessions")
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    token = client.cookies["fg_session"]
    conn = db.connect(settings.db_path)
    stored = [row["id"] for row in conn.execute("SELECT id FROM sessions")]
    conn.close()
    assert stored and token not in stored
    assert "fg_session" not in response.text


def test_a_run_reveals_events_and_metrics_only_as_the_clock_advances(
    app_client: AppClient, clock: FakeTime
) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    run = visitor.post(f"{API}/scenarios/runs", json={"preset_id": "lambda-timeout"}).json()
    run_id = run["scenario_run_id"]
    assert run["status"] == "running" and run["virtual_now_ms"] == 0
    assert run["config"] is None and run["data_mode"] == "simulated"

    def events() -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = visitor.get(
            f"{API}/scenarios/runs/{run_id}/events", params={"limit": 500}
        ).json()["events"]
        return found

    def errors() -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = visitor.get(
            f"{API}/scenarios/runs/{run_id}/metrics",
            params={"resource_id": "order-worker", "metric": "Errors"},
        ).json()["points"]
        return found

    assert all(e["virtual_offset_ms"] == 0 for e in events()) and errors() == []

    clock.ms += 2_500  # 25 virtual seconds at the default 10x
    seen = events()
    assert seen and max(e["virtual_offset_ms"] for e in seen) <= 25_000
    assert any(e["event_type"] == "order.processing_failed" for e in seen)
    assert [p["virtual_offset_ms"] for p in errors()] == [10_000, 20_000]

    clock.ms += 60_000
    final = visitor.get(f"{API}/scenarios/runs/{run_id}").json()
    assert final["status"] == "finished" and final["virtual_now_ms"] == final["horizon_ms"]


def test_events_page_with_a_cursor(app_client: AppClient, clock: FakeTime) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    run_id = visitor.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"}).json()[
        "scenario_run_id"
    ]
    clock.ms += 60_000
    url = f"{API}/scenarios/runs/{run_id}/events"
    first = visitor.get(url, params={"limit": 50}).json()
    second = visitor.get(url, params={"limit": 50, "after_seq": first["next_after_seq"]}).json()
    assert [e["seq"] for e in first["events"]] == list(range(50))
    assert [e["seq"] for e in second["events"]] == list(range(50, 100))


def test_the_latest_events_can_be_filtered_and_all_series_come_at_once(
    app_client: AppClient, clock: FakeTime
) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    run_id = visitor.post(f"{API}/scenarios/runs", json={"preset_id": "lambda-timeout"}).json()[
        "scenario_run_id"
    ]
    clock.ms += 9_000  # T+01:30
    url = f"{API}/scenarios/runs/{run_id}"
    everything = visitor.get(f"{url}/events", params={"limit": 500}).json()["events"]
    latest = visitor.get(f"{url}/events", params={"latest": 5}).json()["events"]
    assert [e["seq"] for e in latest] == [e["seq"] for e in everything[-5:]]
    errors = visitor.get(
        f"{url}/events", params={"latest": 200, "severity": "error", "resource_id": "order-worker"}
    ).json()["events"]
    assert errors and all(e["severity"] == "error" for e in errors)
    assert errors == [
        e for e in everything if e["severity"] == "error" and e["resource_id"] == "order-worker"
    ]
    assert visitor.get(f"{url}/events", params={"severity": "loud"}).status_code == 422

    body = visitor.get(f"{url}/series").json()
    assert body["period_s"] == 10 and body["run"]["virtual_now_ms"] == 90_000
    by_name = {(s["resource_id"], s["metric"], s["statistic"]): s for s in body["series"]}
    worker_errors = by_name[("order-worker", "Errors", "Sum")]
    assert [offset for offset, _ in worker_errors["points"]] == list(range(10_000, 100_000, 10_000))
    single = visitor.get(
        f"{url}/metrics", params={"resource_id": "order-worker", "metric": "Errors"}
    ).json()["points"]
    assert [value for _, value in worker_errors["points"]] == [p["value"] for p in single]
    duration = by_name[("order-worker", "Duration", "Average")]
    assert duration["points"][0][1] is None  # no sample is not zero
    assert _visitor(app).get(f"{url}/series").status_code == 404


def test_controls_use_optimistic_revisions(app_client: AppClient, clock: FakeTime) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    run = visitor.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"}).json()
    url = f"{API}/scenarios/runs/{run['scenario_run_id']}/control"

    clock.ms += 1_000
    paused = visitor.post(url, json={"action": "pause", "expected_revision": 0}).json()
    assert paused["status"] == "paused" and paused["virtual_now_ms"] == 10_000
    assert paused["revision"] == 1
    clock.ms += 30_000
    assert (
        visitor.get(f"{API}/scenarios/runs/{run['scenario_run_id']}").json()["virtual_now_ms"]
        == 10_000
    )

    stale = visitor.post(url, json={"action": "resume", "expected_revision": 0})
    assert stale.status_code == 409
    moved = visitor.post(
        url, json={"action": "advance", "expected_revision": 1, "advance_ms": 60_000}
    ).json()
    assert moved["virtual_now_ms"] == 70_000 and moved["status"] == "paused"
    bad_speed = visitor.post(url, json={"action": "set_speed", "expected_revision": 2, "speed": 7})
    assert bad_speed.status_code == 409
    fast = visitor.post(url, json={"action": "set_speed", "expected_revision": 2, "speed": 30})
    assert fast.json()["speed"] == 30


def test_reset_cancels_the_run_and_starts_a_fresh_one(
    app_client: AppClient, clock: FakeTime
) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    custom = {"incoming_requests_per_min": 700, "execution_duration_s": 3}
    old = visitor.post(f"{API}/scenarios/runs", json={"config": custom}).json()
    assert old["config"]["incoming_requests_per_min"] == 700
    clock.ms += 5_000
    new = visitor.post(
        f"{API}/scenarios/runs/{old['scenario_run_id']}/control",
        json={"action": "reset", "expected_revision": 0},
    ).json()
    assert new["scenario_run_id"] != old["scenario_run_id"]
    assert new["virtual_now_ms"] == 0 and new["config"] == old["config"]
    cancelled = visitor.get(f"{API}/scenarios/runs/{old['scenario_run_id']}").json()
    assert cancelled["status"] == "cancelled"
    again = visitor.post(
        f"{API}/scenarios/runs/{old['scenario_run_id']}/control",
        json={"action": "resume", "expected_revision": cancelled["revision"]},
    )
    assert again.status_code == 409


def test_one_session_cannot_reach_another_sessions_run(app_client: AppClient) -> None:
    app, _ = app_client
    alice, bob = _visitor(app), _visitor(app)
    run_id = alice.post(f"{API}/scenarios/runs", json={"preset_id": "healthy"}).json()[
        "scenario_run_id"
    ]
    base = f"{API}/scenarios/runs/{run_id}"
    assert bob.get(base).status_code == 404
    assert bob.get(f"{base}/events").status_code == 404
    assert (
        bob.get(
            f"{base}/metrics", params={"resource_id": "order-worker", "metric": "Errors"}
        ).status_code
        == 404
    )
    assert (
        bob.post(f"{base}/control", json={"action": "reset", "expected_revision": 0}).status_code
        == 404
    )
    assert alice.get(base).json()["status"] == "running"
    assert bob.get(f"{API}/scenarios/runs/scn_does_not_exist").status_code == 404


def test_invalid_requests_and_the_daily_quota(app_client: AppClient) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    url = f"{API}/scenarios/runs"
    assert visitor.post(url, json={}).status_code == 422
    assert visitor.post(url, json={"preset_id": "healthy", "config": {}}).status_code == 422
    assert visitor.post(url, json={"config": {"worker_concurrency": 500}}).status_code == 422
    assert visitor.post(url, json={"config": {"unknown_knob": 1}}).status_code == 422
    assert visitor.post(url, json={"preset_id": "nope"}).status_code == 404
    for _ in range(4):
        assert visitor.post(url, json={"preset_id": "healthy"}).status_code == 201
    assert visitor.post(url, json={"preset_id": "healthy"}).status_code == 429
    assert _visitor(app).post(url, json={"preset_id": "healthy"}).status_code == 201


def test_the_answer_key_never_leaves_the_private_table(
    app_client: AppClient, settings: Settings, clock: FakeTime
) -> None:
    app, _ = app_client
    visitor = _visitor(app)
    run = visitor.post(f"{API}/scenarios/runs", json={"preset_id": "insufficient-evidence"}).json()
    run_id = run["scenario_run_id"]
    clock.ms += 60_000
    conn = db.connect(settings.db_path)
    private = conn.execute(
        "SELECT answer_key_json FROM scenario_answer_keys WHERE scenario_run_id = ?", (run_id,)
    ).fetchone()
    conn.close()
    key = json.loads(private["answer_key_json"])
    assert key["conditions"] == ["timeout", "arrivals_exceed_capacity"]

    events = visitor.get(f"{API}/scenarios/runs/{run_id}/events", params={"limit": 500}).text
    exposed = json.dumps(run) + events
    for secret in ("TASK_TIMEOUT", "timed out", "answer_key", "conditions", "v42", "seed"):
        assert secret not in exposed, secret
    # The gap itself is observable: the visitor is told which sources are down.
    assert run["unavailable"] == {
        "logs": ["order-worker"],
        "deployments": True,
        "metrics": [["order-worker", "Duration"]],
    }


def _context(session_id: str, run_id: str, visible_until_ms: int) -> ObservationContext:
    return ObservationContext(
        session_id=session_id,
        scenario_run_id=run_id,
        snapshot_id="snap_1",
        data_mode=DataMode.SIMULATED,
        visible_until_ms=visible_until_ms,
        allowed_resource_ids=RESOURCE_IDS,
    )


def _whole_run(clock: FakeTime) -> TimeRange:
    return TimeRange(
        start=datetime.fromtimestamp(clock.ms / 1000, UTC),
        end=datetime.fromtimestamp(clock.ms / 1000 + 600, UTC),
    )


async def test_the_provider_serves_evidence_up_to_the_frozen_clock(
    settings: Settings, clock: FakeTime
) -> None:
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    conn.close()
    service = ScenarioService(settings, load_presets(settings.presets_dir), clock)
    _, session = service.create_session()
    run = service.create_run(session, "lambda-timeout", None)
    provider = SimulatedTelemetryProvider(settings.db_path)
    window = _whole_run(clock)
    early = _context(session.session_id, run.scenario_run_id, 25_000)

    logs = await provider.get_recent_logs(early, "order-worker", window, 50)
    assert logs.status is ToolStatus.OK
    assert all("T+00:1" in e.text or "T+00:2" in e.text for e in logs.evidence)
    assert any("Task timed out after 10.00 seconds" in e.text for e in logs.evidence)
    assert all(e.origin == "simulated" and e.snapshot_id == "snap_1" for e in logs.evidence)
    assert len({e.evidence_id for e in logs.evidence}) == len(logs.evidence)

    metrics = await provider.get_metrics(early, "order-worker", ("Errors", "Duration"), window, 10)
    errors = next(e for e in metrics.evidence if " Errors " in e.text)
    assert "T+00:20=" in errors.text and "T+00:30" not in errors.text
    assert "no data" in next(e for e in metrics.evidence if "Average" in e.text).text

    late = _context(session.session_id, run.scenario_run_id, 290_000)
    queue = await provider.get_queue_status(late, "order-queue")
    assert "ApproximateNumberOfMessagesVisible=" in queue.evidence[0].text
    assert "approximate" in queue.evidence[0].text
    assert (
        await provider.get_queue_status(
            _context(session.session_id, run.scenario_run_id, 5_000), "order-queue"
        )
    ).status is ToolStatus.EMPTY
    assert len((await provider.list_resources(late)).evidence) == 6
    assert (await provider.get_deployments(late, "order-worker", window)).status is ToolStatus.EMPTY


async def test_the_provider_denies_other_sessions_and_unlisted_resources(
    settings: Settings, clock: FakeTime
) -> None:
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    conn.close()
    service = ScenarioService(settings, load_presets(settings.presets_dir), clock)
    _, owner = service.create_session()
    _, other = service.create_session()
    run = service.create_run(owner, "healthy", None)
    provider = SimulatedTelemetryProvider(settings.db_path)
    window = _whole_run(clock)

    stranger = _context(other.session_id, run.scenario_run_id, 300_000)
    assert (
        await provider.get_recent_logs(stranger, "order-worker", window, 10)
    ).status is ToolStatus.DENIED
    assert (await provider.list_resources(stranger)).status is ToolStatus.DENIED

    narrow = _context(owner.session_id, run.scenario_run_id, 300_000).model_copy(
        update={"allowed_resource_ids": frozenset({"order-queue"})}
    )
    assert (
        await provider.get_recent_logs(narrow, "order-worker", window, 10)
    ).status is ToolStatus.DENIED
    assert (await provider.get_queue_status(narrow, "order-queue")).status is ToolStatus.OK


async def test_an_unavailable_source_is_an_error_not_an_empty_result(
    settings: Settings, clock: FakeTime
) -> None:
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    conn.close()
    service = ScenarioService(settings, load_presets(settings.presets_dir), clock)
    _, session = service.create_session()
    run = service.create_run(session, "insufficient-evidence", None)
    provider = SimulatedTelemetryProvider(settings.db_path)
    context = _context(session.session_id, run.scenario_run_id, 300_000)
    window = _whole_run(clock)

    logs = await provider.get_recent_logs(context, "order-worker", window, 50)
    assert (logs.status, logs.error_code, logs.evidence) == (
        ToolStatus.ERROR,
        "SOURCE_UNAVAILABLE",
        (),
    )
    deployments = await provider.get_deployments(context, "order-worker", window)
    assert deployments.error_code == "SOURCE_UNAVAILABLE"
    metrics = await provider.get_metrics(
        context, "order-worker", ("Errors", "Duration"), window, 10
    )
    assert metrics.status is ToolStatus.PARTIAL
    assert metrics.missing == ("metric Duration of order-worker is unavailable",)
    assert all("Duration" not in e.text for e in metrics.evidence)
    # The order API still logs, so the rest of the system stays observable.
    assert (await provider.get_recent_logs(context, "order-api", window, 5)).status is ToolStatus.OK
