"""A Replay is reproduced by a Scenario Run exactly like a simulation, and says so."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from faultgraph.api.main import create_app
from faultgraph.domain.enums import EvidenceOrigin, ToolStatus
from faultgraph.domain.errors import ConfigurationError
from faultgraph.domain.models import TimeRange
from faultgraph.domain.settings import Settings
from faultgraph.providers.stored_telemetry import StoredTelemetryProvider
from faultgraph.scenarios.config import ScenarioConfig
from faultgraph.scenarios.engine import MetricPoint, ObservableEvent, simulate
from faultgraph.scenarios.replay import (
    Replay,
    ReplayManifest,
    leaks,
    load_replay,
    load_replays,
    write_replay,
)

API = "/api/v1"


def _replay(period_s: int = 60) -> Replay:
    """A snapshot with one-minute metric periods, as CloudWatch would give."""
    result = simulate(
        ScenarioConfig(
            incoming_requests_per_min=30,
            execution_duration_s=12,
            worker_timeout_s=10,
            virtual_duration_s=300,
        )
    )
    metrics = tuple(p for p in result.metrics if p.virtual_offset_ms % (period_s * 1000) == 0)
    return Replay(
        manifest=ReplayManifest(
            replay_id="lab-timeout",
            title="Worker timeouts in the lab",
            description="Twelve-second work against a ten-second timeout.",
            origin="simulation",
            captured_from="2026-12-01T10:00:00Z",
            captured_to="2026-12-01T10:05:00Z",
            exported_at="2026-12-01T11:00:00Z",
            duration_s=300,
            metric_period_s=period_s,
            event_count=0,
            metric_point_count=0,
            unavailable={"logs": [], "deployments": True, "metrics": []},
        ),
        events=result.events,
        metrics=metrics,
    )


def test_a_snapshot_round_trips_and_is_verified(tmp_path: Path) -> None:
    replay = _replay()
    directory = write_replay(replay, tmp_path)
    loaded = load_replay(directory)
    assert loaded.events == replay.events and loaded.metrics == replay.metrics
    assert loaded.manifest.event_count == len(replay.events)
    assert load_replays(tmp_path).keys() == {"lab-timeout"}
    assert load_replays(tmp_path / "missing") == {}

    events = directory / "events.jsonl"
    events.write_text(events.read_text("utf-8").replace("order-worker", "order-api", 1), "utf-8")
    with pytest.raises(ConfigurationError, match="checksum"):
        load_replay(directory)


def test_a_snapshot_that_leaks_an_identifier_is_refused(tmp_path: Path) -> None:
    replay = _replay()
    leaking = ObservableEvent(
        seq=replay.events[-1].seq + 1,
        virtual_offset_ms=replay.events[-1].virtual_offset_ms,
        event_type="order.processing_failed",
        resource_id="order-worker",
        channel="log",
        severity="error",
        correlation_id=None,
        payload={"message": "User: arn:aws:sts::123456789012:assumed-role/x is not authorized"},
    )
    directory = write_replay(
        replay.model_copy(update={"events": (*replay.events, leaking)}), tmp_path
    )
    with pytest.raises(ConfigurationError, match="arn, aws_account_id"):
        load_replay(directory)
    assert leaks("from 10.0.3.17 with AKIAABCDEFGHIJKLMNOP") == ["access_key", "ipv4"]
    assert leaks("order-worker Duration 30000 ms at T+02:10") == []
    assert leaks("sent to ops@example.org from fe80::1ff:fe23:4567:890a") == ["email", "ipv6"]
    assert leaks("2001:db8:0:0:0:0:2:1 and ::1") == ["ipv6"]
    # Clock times and durations are not addresses.
    assert leaks("captured 2026-12-04T10:09:35+00:00, T+01:30, 12:30:45.123") == []


def test_a_record_outside_the_capture_is_refused(tmp_path: Path) -> None:
    replay = _replay()
    late = MetricPoint(
        virtual_offset_ms=301_000,
        resource_id="order-queue",
        metric="ApproximateNumberOfMessagesVisible",
        statistic="Maximum",
        unit="Count",
        value=1.0,
        sample_count=1,
    )
    directory = write_replay(
        replay.model_copy(update={"metrics": (*replay.metrics, late)}), tmp_path
    )
    with pytest.raises(ConfigurationError, match="outside the capture"):
        load_replay(directory)


async def test_a_run_reproduces_a_replay_and_labels_its_evidence(tmp_path: Path) -> None:
    write_replay(_replay(), tmp_path / "replays")
    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "fg.sqlite3",
        index_root=tmp_path / "indexes",
        replays_dir=tmp_path / "replays",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        client.post(f"{API}/sessions")
        catalogue = client.get(f"{API}/scenarios/presets").json()
        assert [r["replay_id"] for r in catalogue["replays"]] == ["lab-timeout"]
        assert catalogue["replays"][0]["origin"] == "simulation"

        assert client.post(f"{API}/scenarios/runs", json={"replay_id": "nope"}).status_code == 404
        both = {"replay_id": "lab-timeout", "preset_id": "healthy"}
        assert client.post(f"{API}/scenarios/runs", json=both).status_code == 422

        run = client.post(f"{API}/scenarios/runs", json={"replay_id": "lab-timeout"}).json()
        assert run["data_mode"] == "replay" and run["replay_id"] == "lab-timeout"
        assert run["horizon_ms"] == 300_000 and run["metric_period_s"] == 60
        assert run["unavailable"]["deployments"] is True
        run_id = run["scenario_run_id"]

        control = {"action": "pause", "expected_revision": 0}
        paused = client.post(f"{API}/scenarios/runs/{run_id}/control", json=control).json()
        control = {
            "action": "advance",
            "expected_revision": paused["revision"],
            "advance_ms": 130_000,
        }
        client.post(f"{API}/scenarios/runs/{run_id}/control", json=control)

        # Nothing past the clock is served, as in a simulation.
        series = client.get(f"{API}/scenarios/runs/{run_id}/series").json()
        assert series["period_s"] == 60
        offsets = {point[0] for item in series["series"] for point in item["points"]}
        assert offsets and max(offsets) <= 130_000

        service = app.state.scenarios
        session = service.resolve_session(client.cookies["fg_session"])
        context, as_of = service.observation_scope(session, run_id)
        assert context.data_mode == "replay"
        provider = StoredTelemetryProvider(settings.db_path)
        window = TimeRange(start=datetime.fromtimestamp(0, UTC), end=as_of)
        logs = await provider.get_recent_logs(context, "order-worker", window, 20)
        assert logs.status is ToolStatus.OK
        assert {item.origin for item in logs.evidence} == {EvidenceOrigin.REPLAY}
        assert logs.evidence[0].source == "replay.order-worker"
        metrics = await provider.get_metrics(context, "order-worker", ("Errors",), window, 60)
        assert "60s periods" in metrics.evidence[0].text
        deployments = await provider.get_deployments(context, "order-worker", window)
        assert deployments.error_code == "SOURCE_UNAVAILABLE"

        # A reset starts the same replay again, not a simulation.
        latest = client.get(f"{API}/scenarios/runs/{run_id}").json()
        control = {"action": "reset", "expected_revision": latest["revision"]}
        fresh = client.post(f"{API}/scenarios/runs/{run_id}/control", json=control).json()
        assert fresh["replay_id"] == "lab-timeout" and fresh["scenario_run_id"] != run_id
        assert fresh["virtual_now_ms"] == 0

        # No route gives away more than the manifest.
        assert "answer_key" not in json.dumps(catalogue)
