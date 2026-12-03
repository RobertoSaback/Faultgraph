import math
import time
from collections.abc import Sequence
from typing import cast

from faultgraph.domain.models import Chunk
from faultgraph.retrieval.bm25 import Bm25Index
from faultgraph.retrieval.contracts import (
    RankedCandidate,
    Reranker,
    RetrievalConfig,
    RetrievalMethod,
    RetrievalResult,
    SearchHit,
    index_text,
)
from faultgraph.retrieval.dense import DenseIndex
from faultgraph.retrieval.rrf import rrf


class HybridSearcher:
    """BM25 and dense retrieval, fused by RRF and optionally reranked.

    Every stage is recorded in the result. A missing or failing component degrades the
    search and says so; it never fails silently.
    """

    def __init__(
        self,
        index_version: str,
        chunks: Sequence[Chunk],
        bm25: Bm25Index,
        dense: DenseIndex | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        self.index_version = index_version
        self._texts = {chunk.chunk_id: index_text(chunk) for chunk in chunks}
        self._bm25 = bm25
        self._dense = dense
        self._reranker = reranker

    @property
    def has_dense(self) -> bool:
        return self._dense is not None

    @property
    def has_reranker(self) -> bool:
        return self._reranker is not None

    def search(self, query: str, config: RetrievalConfig | None = None) -> RetrievalResult:
        config = config or RetrievalConfig()
        timings: dict[str, float] = {}
        warnings: list[str] = []
        lists: dict[RetrievalMethod, tuple[SearchHit, ...]] = {}

        if config.mode in ("bm25", "hybrid"):
            started = time.perf_counter()
            lists["bm25"] = tuple(self._bm25.search(query, config.bm25_top_k))
            timings["bm25"] = _elapsed_ms(started)

        if config.mode in ("dense", "hybrid"):
            if self._dense is None:
                warnings.append("dense_unavailable")
            else:
                started = time.perf_counter()
                try:
                    lists["dense"] = tuple(self._dense.search(query, config.dense_top_k))
                except Exception:
                    warnings.append("dense_failed")
                timings["dense"] = _elapsed_ms(started)

        started = time.perf_counter()
        rankings: dict[str, list[str]] = {
            method: [hit.chunk_id for hit in hits] for method, hits in lists.items()
        }
        fused = rrf(rankings, k=config.rrf_k)[: config.fusion_top_k]
        is_fusion = len(lists) > 1
        timings["fusion"] = _elapsed_ms(started)

        order = [chunk_id for chunk_id, _, _ in fused]
        rerank_scores: dict[str, float] = {}
        if config.rerank and order:
            if self._reranker is None:
                warnings.append("reranker_unavailable")
            else:
                started = time.perf_counter()
                head = order[: config.rerank_candidates]
                try:
                    scores = self._reranker.score(query, [self._texts[item] for item in head])
                    if len(scores) != len(head) or not all(math.isfinite(s) for s in scores):
                        raise ValueError("reranker returned unusable scores")
                    rerank_scores = dict(zip(head, scores, strict=True))
                    head.sort(key=lambda item: (-rerank_scores[item], item))
                    order = head + order[config.rerank_candidates :]
                except Exception:
                    warnings.append("reranker_failed")
                timings["rerank"] = _elapsed_ms(started)

        before = {chunk_id: rank for rank, (chunk_id, _, _) in enumerate(fused, 1)}
        trail = {chunk_id: (score, ranks) for chunk_id, score, ranks in fused}
        candidates = tuple(
            RankedCandidate(
                chunk_id=chunk_id,
                rank=rank,
                method_ranks=cast(dict[RetrievalMethod, int], trail[chunk_id][1]),
                rrf_score=trail[chunk_id][0] if is_fusion else None,
                rank_before_rerank=before[chunk_id] if rerank_scores else None,
                rerank_score=rerank_scores.get(chunk_id),
            )
            for rank, chunk_id in enumerate(order, 1)
        )
        return RetrievalResult(
            query=query,
            index_version=self.index_version,
            config=config,
            lists=lists,
            candidates=candidates,
            selected=tuple(order[: config.final_top_k]),
            timings_ms=timings,
            warnings=tuple(warnings),
            degraded=bool(warnings),
        )


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)
