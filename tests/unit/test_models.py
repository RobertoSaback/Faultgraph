from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from faultgraph.domain.enums import EvidenceKind, EvidenceOrigin, InvestigationStatus
from faultgraph.domain.models import Evidence


def _evidence(**overrides: object) -> Evidence:
    fields: dict[str, object] = {
        "evidence_id": "ev_0001",
        "kind": EvidenceKind.LOG,
        "origin": EvidenceOrigin.SIMULATED,
        "source": "simulation.order-worker",
        "source_ref": "evt_42",
        "text": "Invocation ended with TASK_TIMEOUT after 30000 ms",
        "observed_at": datetime(2026, 12, 3, 15, 4, tzinfo=UTC),
    }
    fields.update(overrides)
    return Evidence.model_validate(fields)


def test_evidence_accepts_a_valid_record() -> None:
    assert _evidence().kind is EvidenceKind.LOG


def test_evidence_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        _evidence(answer_key="lambda_timeout")


def test_evidence_rejects_naive_timestamps() -> None:
    with pytest.raises(ValidationError):
        _evidence(observed_at=datetime(2026, 12, 3, 15, 4))


def test_evidence_is_immutable() -> None:
    evidence = _evidence()
    with pytest.raises(ValidationError):
        evidence.text = "changed"  # type: ignore[misc]


def test_only_queued_and_running_are_non_terminal() -> None:
    non_terminal = {s for s in InvestigationStatus if not s.is_terminal}
    assert non_terminal == {InvestigationStatus.QUEUED, InvestigationStatus.RUNNING}
