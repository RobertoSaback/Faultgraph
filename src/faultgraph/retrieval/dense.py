from collections.abc import Sequence

import numpy as np

from faultgraph.retrieval.contracts import EmbeddingProvider, SearchHit, Vector


def dense_top_k(
    matrix: Vector, query_vector: Vector, chunk_ids: Sequence[str], k: int
) -> list[tuple[str, float]]:
    """Exact cosine search over a matrix whose rows are already unit length."""
    if matrix.ndim != 2 or len(chunk_ids) != matrix.shape[0]:
        raise ValueError("matrix and chunk ids do not align")
    query = np.asarray(query_vector, dtype=np.float32).reshape(-1)
    if query.shape[0] != matrix.shape[1] or not np.isfinite(query).all():
        raise ValueError("query vector does not match the index")
    norm = float(np.linalg.norm(query))
    k = min(max(int(k), 0), len(chunk_ids))
    if norm <= 0 or k == 0:
        return []
    scores = matrix @ (query / norm)
    order = sorted(range(len(chunk_ids)), key=lambda i: (-float(scores[i]), chunk_ids[i]))[:k]
    return [(chunk_ids[i], float(scores[i])) for i in order]


class DenseIndex:
    """Exact vector search. The matrix must come from the same model as the embedder."""

    def __init__(self, chunk_ids: Sequence[str], matrix: Vector, embedder: EmbeddingProvider):
        if matrix.ndim != 2 or matrix.shape != (len(chunk_ids), embedder.dimension):
            raise ValueError("matrix shape does not match the chunks and the embedding model")
        if matrix.dtype != np.float32 or not np.isfinite(matrix).all():
            raise ValueError("matrix must be finite float32")
        if matrix.size and not np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-3):
            raise ValueError("matrix rows must be unit length")
        self._chunk_ids = list(chunk_ids)
        self._matrix = matrix
        self._embedder = embedder

    def search(self, query: str, k: int) -> list[SearchHit]:
        scored = dense_top_k(self._matrix, self._embedder.encode_query(query), self._chunk_ids, k)
        return [
            SearchHit(chunk_id=chunk_id, rank=rank, raw_score=score, method="dense")
            for rank, (chunk_id, score) in enumerate(scored, 1)
        ]
