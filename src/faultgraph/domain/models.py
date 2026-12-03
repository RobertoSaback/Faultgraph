from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from faultgraph.domain.enums import ClaimKind, EvidenceKind, EvidenceOrigin, ToolStatus


class StrictModel(BaseModel):
    """Base model: unknown fields are rejected and instances are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class TimeRange(StrictModel):
    """Half-open interval `[start, end)` in UTC."""

    start: AwareDatetime
    end: AwareDatetime


class Evidence(StrictModel):
    """An item attached to an Investigation: an Observation or a document excerpt."""

    evidence_id: str
    kind: EvidenceKind
    origin: EvidenceOrigin
    source: str
    source_ref: str
    text: str
    observed_at: AwareDatetime
    resource_id: str | None = None
    event_time: AwareDatetime | None = None
    corpus_version: str | None = None
    snapshot_id: str | None = None
    quality_flags: tuple[str, ...] = ()


class ToolResult(StrictModel):
    """Outcome of one read-only tool call."""

    tool_name: str
    status: ToolStatus
    evidence: tuple[Evidence, ...] = ()
    missing: tuple[str, ...] = ()
    latency_ms: int = Field(ge=0)
    error_code: str | None = None


class Claim(StrictModel):
    """One statement in an answer, linked to Evidence by Citations."""

    claim_id: str
    kind: ClaimKind
    text: str
    evidence_ids: tuple[str, ...] = ()


__all__ = ["Claim", "Evidence", "StrictModel", "TimeRange", "ToolResult"]
