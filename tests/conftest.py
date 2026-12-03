from pathlib import Path

import pytest

SOURCES = """\
schema_version: 1
sources:
  - source_id: doc-one
    path: docs/one.md
    type: internal_runbook
    services: [sqs]
    language: en
    parser: markdown
    enabled: true
    rights_review: project_owned
  - source_id: doc-off
    path: docs/off.md
    type: official_docs
    services: [lambda]
    language: en
    parser: markdown
    enabled: false
    rights_review: pending
"""

DOC_ONE = """\
# Doc one

Opening paragraph.

## First

Alpha text.

### Nested

Beta text.

## Second

Gamma text.
"""


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    """A tiny corpus directory. Returns the path of its sources file."""
    root = tmp_path / "data"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "one.md").write_text(DOC_ONE, "utf-8")
    (root / "docs" / "off.md").write_text("# Off\n\nNever ingested.\n", "utf-8")
    sources_file = root / "sources.yaml"
    sources_file.write_text(SOURCES, "utf-8")
    return sources_file
