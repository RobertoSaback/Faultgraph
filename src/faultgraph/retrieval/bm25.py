from collections.abc import Sequence

import bm25s

from faultgraph.retrieval.contracts import SearchHit
from faultgraph.retrieval.tokenize import tokenize


class Bm25Index:
    """Lexical index over a fixed list of texts. Built in memory; cheap at this scale."""

    def __init__(self, chunk_ids: Sequence[str], texts: Sequence[str]) -> None:
        if len(chunk_ids) != len(texts) or len(set(chunk_ids)) != len(chunk_ids):
            raise ValueError("chunk ids and texts must align and ids must be unique")
        self._chunk_ids = list(chunk_ids)
        self._bm25 = bm25s.BM25()
        if self._chunk_ids:
            self._bm25.index([tokenize(text) for text in texts], show_progress=False)

    def search(self, query: str, k: int) -> list[SearchHit]:
        """Return up to `k` chunks that share at least one term with the query."""
        tokens = tokenize(query)
        if not tokens or not self._chunk_ids or k <= 0:
            return []
        result = self._bm25.retrieve([tokens], k=len(self._chunk_ids), show_progress=False)
        scored = [
            (self._chunk_ids[int(position)], float(score))
            for position, score in zip(result.documents[0], result.scores[0], strict=True)
            if score > 0
        ]
        scored.sort(key=lambda item: (-item[1], item[0]))
        return [
            SearchHit(chunk_id=chunk_id, rank=rank, raw_score=score, method="bm25")
            for rank, (chunk_id, score) in enumerate(scored[:k], 1)
        ]
