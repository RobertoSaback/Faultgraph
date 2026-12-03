from typing import Literal, Protocol

import numpy as np
from numpy.typing import NDArray
from pydantic import Field

from faultgraph.domain.models import Chunk, StrictModel

RetrievalMethod = Literal["bm25", "dense"]
RetrievalMode = Literal["bm25", "dense", "hybrid"]
Vector = NDArray[np.float32]


def index_text(chunk: Chunk) -> str:
    """The text every retriever and the reranker see for a chunk."""
    heading = " > ".join((chunk.title, *chunk.section_path))
    return f"{heading}\n{chunk.text}"


class EmbeddingProvider(Protocol):
    """Turns text into unit-length vectors. Queries and documents may be encoded differently."""

    model_id: str
    revision: str
    dimension: int
    max_tokens: int

    def encode_documents(self, texts: list[str]) -> Vector: ...

    def encode_query(self, text: str) -> Vector: ...

    def count_tokens(self, text: str) -> int: ...


class Reranker(Protocol):
    """Scores `(query, text)` pairs. Scores are raw model outputs, not probabilities."""

    model_id: str
    revision: str

    def score(self, query: str, texts: list[str]) -> list[float]: ...


class SearchHit(StrictModel):
    chunk_id: str
    rank: int = Field(ge=1)
    raw_score: float
    method: RetrievalMethod


class RetrievalConfig(StrictModel):
    mode: RetrievalMode = "hybrid"
    rerank: bool = True
    bm25_top_k: int = Field(default=40, ge=1, le=200)
    dense_top_k: int = Field(default=40, ge=1, le=200)
    fusion_top_k: int = Field(default=40, ge=1, le=200)
    rerank_candidates: int = Field(default=25, ge=1, le=100)
    final_top_k: int = Field(default=8, ge=1, le=50)
    rrf_k: int = Field(default=60, ge=1)


class RankedCandidate(StrictModel):
    """One chunk in the final ordering, with the trail of how it got there."""

    chunk_id: str
    rank: int = Field(ge=1)
    method_ranks: dict[RetrievalMethod, int]
    rrf_score: float | None = None
    rank_before_rerank: int | None = None
    rerank_score: float | None = None


class RetrievalResult(StrictModel):
    query: str
    index_version: str
    config: RetrievalConfig
    lists: dict[RetrievalMethod, tuple[SearchHit, ...]]
    candidates: tuple[RankedCandidate, ...]
    selected: tuple[str, ...]
    timings_ms: dict[str, float]
    warnings: tuple[str, ...] = ()
    degraded: bool = False
