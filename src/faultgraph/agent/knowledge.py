"""Document search for the investigator: several query variants, one fused list."""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Protocol

from faultgraph.domain.enums import EvidenceKind, EvidenceOrigin
from faultgraph.domain.models import Chunk, Evidence
from faultgraph.retrieval.contracts import RetrievalConfig, RetrievalResult
from faultgraph.retrieval.rrf import rrf


class Searcher(Protocol):
    index_version: str

    def search(self, query: str, config: RetrievalConfig | None = None) -> RetrievalResult: ...


def search_variants(
    searcher: Searcher,
    queries: Sequence[str],
    top_k: int,
    config: RetrievalConfig | None = None,
) -> tuple[list[str], dict[str, float], tuple[str, ...]]:
    """Search every variant and fuse the final lists by RRF.

    Returns the chunk ids in order, the best rerank score each chunk got from any
    variant, and the warnings of degraded searches.
    """
    rankings: dict[str, list[str]] = {}
    best: dict[str, float] = {}
    warnings: list[str] = []
    for position, query in enumerate(dict.fromkeys(q.strip() for q in queries if q.strip())):
        result = searcher.search(query, config)
        rankings[f"q{position}"] = list(result.selected)
        warnings.extend(result.warnings)
        for candidate in result.candidates:
            if candidate.rerank_score is not None:
                best[candidate.chunk_id] = max(
                    candidate.rerank_score, best.get(candidate.chunk_id, float("-inf"))
                )
    if not rankings:
        return [], {}, ()
    if len(rankings) == 1:
        order = next(iter(rankings.values()))
    else:
        order = [chunk_id for chunk_id, _, _ in rrf(rankings)]
        if best:
            # Every variant was reranked: the cross-encoder score is the better final order.
            order.sort(key=lambda chunk_id: (-best.get(chunk_id, float("-inf")), chunk_id))
    return order[:top_k], best, tuple(dict.fromkeys(warnings))


def document_evidence(
    searcher: Searcher,
    chunks: Mapping[str, Chunk],
    queries: Sequence[str],
    top_k: int,
    observed_at: datetime,
) -> tuple[tuple[Evidence, ...], tuple[str, ...]]:
    order, scores, warnings = search_variants(searcher, queries, top_k)
    evidence = []
    for chunk_id in order:
        chunk = chunks.get(chunk_id)
        if chunk is None:
            continue
        digest = hashlib.sha256(f"{searcher.index_version}:{chunk_id}".encode()).hexdigest()[:10]
        evidence.append(
            Evidence(
                evidence_id=f"ev_{digest}",
                kind=EvidenceKind.DOCUMENT,
                origin=EvidenceOrigin.DOCUMENT,
                source=chunk.doc_id,
                source_ref=" > ".join((chunk.title, *chunk.section_path)),
                text=chunk.text,
                observed_at=observed_at,
                corpus_version=searcher.index_version,
                data={
                    "chunk_id": chunk_id,
                    "section_id": chunk.section_id,
                    "rerank_score": scores.get(chunk_id),
                },
            )
        )
    return tuple(evidence), warnings
