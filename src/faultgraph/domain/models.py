from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue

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
    # Machine-readable form of `text`, for code that checks claims against it.
    data: dict[str, JsonValue] | None = None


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


class Chunk(StrictModel):
    """A retrievable excerpt of one corpus document, tied to one chunker version."""

    chunk_id: str
    doc_id: str
    section_id: str
    section_path: tuple[str, ...]
    ordinal: int = Field(ge=0)
    title: str
    text: str = Field(min_length=1)
    source_type: str
    services: tuple[str, ...]
    language: str
    source_ref: str
    content_hash: str
    chunker_version: str
    token_estimate: int = Field(ge=1)
    visibility: str = "public"


__all__ = ["Chunk", "Claim", "Evidence", "StrictModel", "TimeRange", "ToolResult"]
