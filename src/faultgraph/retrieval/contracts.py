from typing import Literal, Protocol

from pydantic import Field

from faultgraph.domain.models import StrictModel

RetrievalMethod = Literal["bm25", "dense"]


class SearchRequest(StrictModel):
    query: str = Field(min_length=1)
    top_k: int = Field(ge=1, le=200)
    index_version: str


class SearchHit(StrictModel):
    chunk_id: str
    rank: int = Field(ge=1)
    raw_score: float
    method: RetrievalMethod


class Retriever(Protocol):
    """One retrieval method over one immutable index version."""

    method: RetrievalMethod

    def search(self, request: SearchRequest) -> list[SearchHit]:
        """Return hits ordered by rank, starting at 1, with no repeated chunk."""
        ...
