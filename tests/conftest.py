import hashlib
from pathlib import Path

import numpy as np
import pytest

from faultgraph.retrieval.contracts import Vector
from faultgraph.retrieval.tokenize import tokenize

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


class FakeEmbedder:
    """Deterministic bag-of-words vectors. Texts that share words are close."""

    model_id = "fake-embedder"
    revision = "r1"
    dimension = 64
    max_tokens = 512

    def _vector(self, text: str) -> Vector:
        vector = np.zeros(self.dimension, dtype=np.float32)
        for token in tokenize(text):
            vector[int(hashlib.sha256(token.encode()).hexdigest(), 16) % self.dimension] += 1.0
        norm = float(np.linalg.norm(vector))
        if norm == 0:
            vector[0] = 1.0
            return vector
        return vector / norm

    def encode_documents(self, texts: list[str]) -> Vector:
        return np.stack([self._vector(text) for text in texts])

    def encode_query(self, text: str) -> Vector:
        return self._vector(text)

    def count_tokens(self, text: str) -> int:
        return len(tokenize(text))


class FakeReranker:
    """Scores a text by how many query words it contains."""

    model_id = "fake-reranker"
    revision = "r1"

    def score(self, query: str, texts: list[str]) -> list[float]:
        wanted = set(tokenize(query))
        return [float(len(wanted & set(tokenize(text)))) for text in texts]


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def reranker() -> FakeReranker:
    return FakeReranker()
