"""Replays: frozen, sanitised snapshots of telemetry that a Scenario Run reproduces.

A Replay holds the same two things a simulation produces, events and metric points at
offsets from the start of the capture, plus a manifest that says where they came from.
Reproducing one never invents a point: the run shows what the snapshot holds.
"""

import hashlib
import itertools
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from faultgraph.domain.errors import ConfigurationError
from faultgraph.domain.models import StrictModel
from faultgraph.scenarios.engine import MetricPoint, ObservableEvent
from faultgraph.scenarios.topology import RESOURCE_IDS

EVENTS_FILE = "events.jsonl"
METRICS_FILE = "metrics.jsonl"
MANIFEST_FILE = "manifest.json"

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Full form, or compressed with "::". Clock times such as 10:09:35 have neither shape.
IPV6 = re.compile(
    r"(?<![0-9A-Za-z:])(?:"
    r"(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}"
    r"|(?:[0-9A-Fa-f]{1,4}:){1,6}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,5})?"
    r"|::(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,6})"
    r")(?![0-9A-Za-z:])"
)

# Things a published snapshot must not carry: account ids, ARNs, access keys, addresses
# and e-mail addresses. A pattern is a second line of defence: the exporter keeps only
# allowlisted fields of each log line before this check ever runs.
FORBIDDEN = {
    "aws_account_id": re.compile(r"(?<!\d)\d{12}(?!\d)"),
    "arn": re.compile(r"arn:aws[a-z-]*:"),
    "access_key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "ipv4": re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"),
    "request_id": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    "ipv6": IPV6,
    "email": EMAIL,
}


class ReplayManifest(StrictModel):
    """Public description and provenance of a Replay."""

    schema_version: Literal[1] = 1
    replay_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,40}$")
    title: str
    description: str
    # Where the telemetry was produced. A replay of AWS telemetry is still a replay.
    origin: Literal["aws", "simulation"]
    region: str | None = None
    captured_from: str
    captured_to: str
    exported_at: str
    duration_s: int = Field(ge=10, le=7200)
    metric_period_s: int = Field(ge=10, le=300)
    event_count: int = Field(ge=0)
    metric_point_count: int = Field(ge=0)
    # What was done to produce the incident, as the operator recorded it.
    procedure: tuple[str, ...] = ()
    sanitisation: tuple[str, ...] = ()
    # Telemetry the capture does not have, in the same shape a run reports it.
    unavailable: dict[str, object] = Field(default_factory=dict)
    sha256: dict[str, str] = Field(default_factory=dict)


class Replay(StrictModel):
    manifest: ReplayManifest
    events: tuple[ObservableEvent, ...]
    metrics: tuple[MetricPoint, ...]


def leaks(text: str) -> list[str]:
    """Names of the forbidden patterns found in `text`."""
    return sorted(name for name, pattern in FORBIDDEN.items() if pattern.search(text))


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_replay(replay: Replay, root: Path) -> Path:
    """Write a snapshot under `root/<replay_id>`, with checksums in its manifest."""
    directory = root / replay.manifest.replay_id
    directory.mkdir(parents=True, exist_ok=True)
    events = "".join(
        json.dumps(
            {
                "seq": e.seq,
                "virtual_offset_ms": e.virtual_offset_ms,
                "event_type": e.event_type,
                "resource_id": e.resource_id,
                "channel": e.channel,
                "severity": e.severity,
                "correlation_id": e.correlation_id,
                "payload": e.payload,
            },
            sort_keys=True,
        )
        + "\n"
        for e in replay.events
    ).encode()
    metrics = "".join(
        json.dumps(
            {
                "virtual_offset_ms": p.virtual_offset_ms,
                "resource_id": p.resource_id,
                "metric": p.metric,
                "statistic": p.statistic,
                "unit": p.unit,
                "value": p.value,
                "sample_count": p.sample_count,
            },
            sort_keys=True,
        )
        + "\n"
        for p in replay.metrics
    ).encode()
    manifest = replay.manifest.model_copy(
        update={
            "event_count": len(replay.events),
            "metric_point_count": len(replay.metrics),
            "sha256": {EVENTS_FILE: _digest(events), METRICS_FILE: _digest(metrics)},
        }
    )
    (directory / EVENTS_FILE).write_bytes(events)
    (directory / METRICS_FILE).write_bytes(metrics)
    (directory / MANIFEST_FILE).write_text(manifest.model_dump_json(indent=2) + "\n", "utf-8")
    return directory


def load_replay(directory: Path) -> Replay:
    """Load and verify one snapshot. Anything inconsistent or leaking is refused."""
    try:
        manifest = ReplayManifest.model_validate_json(
            (directory / MANIFEST_FILE).read_text("utf-8")
        )
        raw_events = (directory / EVENTS_FILE).read_bytes()
        raw_metrics = (directory / METRICS_FILE).read_bytes()
    except (OSError, ValidationError) as exc:
        raise ConfigurationError(f"invalid replay in {directory}: {exc}") from exc
    if manifest.replay_id != directory.name:
        raise ConfigurationError(f"replay {directory} is named {manifest.replay_id} inside")
    for name, data in ((EVENTS_FILE, raw_events), (METRICS_FILE, raw_metrics)):
        if manifest.sha256.get(name) != _digest(data):
            raise ConfigurationError(f"replay {manifest.replay_id}: {name} fails its checksum")
        found = leaks(data.decode("utf-8"))
        if found:
            raise ConfigurationError(
                f"replay {manifest.replay_id}: {name} holds {', '.join(found)}"
            )
    horizon = manifest.duration_s * 1000
    try:
        events = tuple(
            ObservableEvent(**json.loads(line)) for line in raw_events.decode().splitlines()
        )
        metrics = tuple(
            MetricPoint(**json.loads(line)) for line in raw_metrics.decode().splitlines()
        )
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"replay {manifest.replay_id}: malformed record: {exc}") from exc
    sequence = [event.seq for event in events]
    if any(later <= earlier for earlier, later in itertools.pairwise(sequence)):
        raise ConfigurationError(f"replay {manifest.replay_id}: event sequence is not increasing")
    offsets = [event.virtual_offset_ms for event in events]
    if offsets != sorted(offsets):
        raise ConfigurationError(f"replay {manifest.replay_id}: events are out of order")
    for offset, resource in [(e.virtual_offset_ms, e.resource_id) for e in events] + [
        (p.virtual_offset_ms, p.resource_id) for p in metrics
    ]:
        if not 0 <= offset <= horizon:
            raise ConfigurationError(
                f"replay {manifest.replay_id}: a record is outside the capture"
            )
        if resource not in RESOURCE_IDS:
            raise ConfigurationError(f"replay {manifest.replay_id}: unknown resource {resource}")
    return Replay(manifest=manifest, events=events, metrics=metrics)


def load_replays(root: Path) -> dict[str, Replay]:
    if not root.is_dir():
        return {}
    return {
        path.name: load_replay(path)
        for path in sorted(root.iterdir())
        if (path / MANIFEST_FILE).exists()
    }
