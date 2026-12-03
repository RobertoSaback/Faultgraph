from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel

from faultgraph.domain.models import Chunk
from faultgraph.ingestion.bundle import Bundle, SourceRecord

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class SourcesResponse(BaseModel):
    index_version: str
    created_at: str
    chunker_version: str
    chunk_count: int
    sources: tuple[SourceRecord, ...]


class ChunksResponse(BaseModel):
    index_version: str
    chunks: tuple[Chunk, ...]


def _bundle(request: Request) -> Bundle:
    bundle: Bundle | None = request.app.state.bundle
    if bundle is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "no index bundle is loaded")
    return bundle


@router.get("/sources")
def list_sources(request: Request) -> SourcesResponse:
    bundle = _bundle(request)
    return SourcesResponse(
        index_version=bundle.manifest.index_version,
        created_at=bundle.manifest.created_at,
        chunker_version=bundle.manifest.chunker_version,
        chunk_count=bundle.manifest.chunk_count,
        sources=bundle.sources,
    )


@router.get("/chunks")
def list_chunks(
    request: Request, source_id: str = Query(min_length=1, max_length=64)
) -> ChunksResponse:
    bundle = _bundle(request)
    chunks = tuple(chunk for chunk in bundle.chunks if chunk.doc_id == source_id)
    if not chunks:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown source")
    return ChunksResponse(index_version=bundle.manifest.index_version, chunks=chunks)


@router.get("/chunks/{chunk_id}")
def get_chunk(request: Request, chunk_id: str) -> Chunk:
    chunk = _bundle(request).chunk(chunk_id)
    if chunk is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown chunk")
    return chunk
