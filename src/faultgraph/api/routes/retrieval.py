from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from faultgraph.api.admission import Admission, admission, busy
from faultgraph.ingestion.bundle import Bundle
from faultgraph.retrieval.contracts import RetrievalConfig, RetrievalMode, RetrievalResult
from faultgraph.retrieval.hybrid import HybridSearcher

router = APIRouter(prefix="/retrieval", tags=["retrieval"])

LISTED_PER_STAGE = 10


class SearchBody(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    mode: RetrievalMode = "hybrid"
    rerank: bool = True
    final_top_k: int = Field(default=8, ge=1, le=20)


class Excerpt(BaseModel):
    chunk_id: str
    section_id: str
    title: str
    section_path: tuple[str, ...]
    text: str


class SearchResponse(BaseModel):
    capabilities: dict[str, bool]
    result: RetrievalResult
    excerpts: tuple[Excerpt, ...]


@router.post("/search")
def search(
    request: Request, body: SearchBody, gate: Annotated[Admission, Depends(admission)]
) -> SearchResponse:
    """Run one query and return every stage of the ranking, not only the final list.

    Needs no session, so it is bounded per client and by the number of searches in flight.
    """
    searcher: HybridSearcher | None = request.app.state.searcher
    bundle: Bundle | None = request.app.state.bundle
    if searcher is None or bundle is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "no index bundle is loaded")
    gate.check(gate.searches, request, "searches")
    config = RetrievalConfig(mode=body.mode, rerank=body.rerank, final_top_k=body.final_top_k)
    with gate.searches_in_flight.hold() as admitted:
        if not admitted:
            raise busy("the search service is busy; try again in a moment")
        result = searcher.search(body.query, config)
    # Everything a reader can see in the ranking columns, so each row can show its text.
    shown = dict.fromkeys(result.selected)
    for hits in result.lists.values():
        shown.update(dict.fromkeys(hit.chunk_id for hit in hits[:LISTED_PER_STAGE]))
    shown.update(dict.fromkeys(c.chunk_id for c in result.candidates[:LISTED_PER_STAGE]))
    excerpts = []
    for chunk_id in shown:
        chunk = bundle.chunk(chunk_id)
        if chunk is not None:
            excerpts.append(
                Excerpt(
                    chunk_id=chunk.chunk_id,
                    section_id=chunk.section_id,
                    title=chunk.title,
                    section_path=chunk.section_path,
                    text=chunk.text,
                )
            )
    return SearchResponse(
        capabilities={"dense": searcher.has_dense, "reranker": searcher.has_reranker},
        result=result,
        excerpts=tuple(excerpts),
    )
