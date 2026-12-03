from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import Field, ValidationError, model_validator

from faultgraph.domain.errors import SourceError
from faultgraph.domain.models import StrictModel

RightsReview = Literal["project_owned", "approved", "pending", "rejected"]


class Source(StrictModel):
    """One allowlisted corpus source. Nothing outside this list is ever ingested."""

    source_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    type: Literal["internal_runbook", "internal_reference", "official_docs"]
    services: tuple[str, ...] = Field(min_length=1)
    language: Literal["en"]
    parser: Literal["markdown"]
    enabled: bool
    rights_review: RightsReview
    path: str | None = None
    url: str | None = None
    max_bytes: int = Field(default=200_000, ge=1, le=2_000_000)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.path is None) == (self.url is None):
            raise ValueError("a source needs exactly one of path or url")
        if self.enabled and self.rights_review not in ("project_owned", "approved"):
            raise ValueError("a source cannot be enabled before its rights review passes")
        return self


class SourceList(StrictModel):
    schema_version: Literal[1]
    sources: tuple[Source, ...]

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [source.source_id for source in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("source ids must be unique")
        return self

    @property
    def enabled(self) -> tuple[Source, ...]:
        return tuple(source for source in self.sources if source.enabled)


def load_sources(sources_file: Path) -> SourceList:
    try:
        raw = yaml.safe_load(sources_file.read_text("utf-8"))
        return SourceList.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise SourceError(f"invalid sources file {sources_file}: {exc}") from exc


def read_source(source: Source, root: Path) -> bytes:
    """Return the raw bytes of an enabled local source that lives under `root`."""
    if not source.enabled:
        raise SourceError(f"source {source.source_id} is disabled")
    if source.path is None:
        raise SourceError(f"source {source.source_id} is remote; remote fetch is not implemented")
    resolved_root = root.resolve()
    target = (resolved_root / source.path).resolve()
    if not target.is_relative_to(resolved_root):
        raise SourceError(f"source {source.source_id} points outside the data directory")
    try:
        size = target.stat().st_size
        if size > source.max_bytes:
            raise SourceError(f"source {source.source_id} exceeds {source.max_bytes} bytes")
        return target.read_bytes()
    except OSError as exc:
        raise SourceError(f"source {source.source_id} cannot be read: {exc}") from exc
