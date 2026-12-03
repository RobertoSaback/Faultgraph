from pathlib import Path

import pytest
from pydantic import ValidationError

from faultgraph.domain.errors import SourceError
from faultgraph.ingestion.sources import Source, load_sources, read_source


def _source(**overrides: object) -> Source:
    fields: dict[str, object] = {
        "source_id": "doc-one",
        "path": "docs/one.md",
        "type": "internal_runbook",
        "services": ["sqs"],
        "language": "en",
        "parser": "markdown",
        "enabled": True,
        "rights_review": "project_owned",
    }
    fields.update(overrides)
    return Source.model_validate(fields)


def test_only_reviewed_sources_can_be_enabled() -> None:
    for review in ("pending", "rejected"):
        with pytest.raises(ValidationError, match="rights review"):
            _source(rights_review=review)
    assert _source(rights_review="pending", enabled=False).enabled is False


def test_a_source_needs_exactly_one_location() -> None:
    with pytest.raises(ValidationError):
        _source(url="https://example.com/a")
    with pytest.raises(ValidationError):
        _source(path=None)


def test_load_sources_lists_only_enabled_ones(corpus: Path) -> None:
    sources = load_sources(corpus)
    assert [s.source_id for s in sources.enabled] == ["doc-one"]


def test_duplicate_ids_are_rejected(corpus: Path) -> None:
    corpus.write_text(corpus.read_text("utf-8").replace("doc-off", "doc-one"), "utf-8")
    with pytest.raises(SourceError):
        load_sources(corpus)


def test_a_path_cannot_leave_the_data_directory(corpus: Path) -> None:
    (corpus.parent.parent / "secret.md").write_text("# Secret\n\nx\n", "utf-8")
    with pytest.raises(SourceError, match="outside"):
        read_source(_source(path="../secret.md"), corpus.parent)


def test_disabled_remote_and_oversized_sources_are_refused(corpus: Path) -> None:
    root = corpus.parent
    with pytest.raises(SourceError, match="disabled"):
        read_source(_source(enabled=False), root)
    with pytest.raises(SourceError, match="remote"):
        read_source(_source(path=None, url="https://example.com/a", rights_review="approved"), root)
    with pytest.raises(SourceError, match="exceeds"):
        read_source(_source(max_bytes=5), root)
