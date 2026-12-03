import numpy as np
import pytest

from faultgraph.retrieval.bm25 import Bm25Index
from faultgraph.retrieval.dense import DenseIndex, dense_top_k
from tests.conftest import FakeEmbedder

IDS = ["c1", "c2", "c3"]
TEXTS = [
    "The order-worker timed out after 30 seconds",
    "Messages moved to the dead-letter queue",
    "AccessDeniedException on dynamodb:PutItem",
]


def test_bm25_finds_exact_identifiers() -> None:
    index = Bm25Index(IDS, TEXTS)
    assert index.search("AccessDeniedException", 3)[0].chunk_id == "c3"
    assert index.search("order-worker timeout", 3)[0].chunk_id == "c1"


def test_bm25_returns_only_matching_chunks_ranked_from_one() -> None:
    hits = Bm25Index(IDS, TEXTS).search("dead-letter queue", 3)
    assert [hit.chunk_id for hit in hits] == ["c2"]
    assert hits[0].rank == 1 and hits[0].raw_score > 0 and hits[0].method == "bm25"


def test_bm25_handles_no_match_empty_query_and_empty_index() -> None:
    index = Bm25Index(IDS, TEXTS)
    assert index.search("kubernetes", 3) == []
    assert index.search("the of", 3) == []
    assert Bm25Index([], []).search("queue", 3) == []


def test_bm25_ties_break_by_chunk_id() -> None:
    index = Bm25Index(["b", "a", "c"], ["same words", "same words", "other"])
    assert [hit.chunk_id for hit in index.search("same words", 3)] == ["a", "b"]


def test_bm25_rejects_misaligned_or_duplicate_ids() -> None:
    with pytest.raises(ValueError):
        Bm25Index(["a"], ["x", "y"])
    with pytest.raises(ValueError):
        Bm25Index(["a", "a"], ["x", "y"])


def test_dense_top_k_orders_by_cosine_and_breaks_ties_by_id() -> None:
    matrix = np.array([[1, 0], [0, 1], [1, 0]], dtype=np.float32)
    ranked = dense_top_k(matrix, np.array([2, 0], dtype=np.float32), ["b", "c", "a"], 3)
    assert [item for item, _ in ranked] == ["a", "b", "c"]
    assert ranked[0][1] == pytest.approx(1.0)
    assert dense_top_k(matrix, np.array([0, 0], dtype=np.float32), ["b", "c", "a"], 3) == []


def test_dense_top_k_rejects_mismatched_input() -> None:
    matrix = np.eye(2, dtype=np.float32)
    with pytest.raises(ValueError):
        dense_top_k(matrix, np.ones(3, dtype=np.float32), ["a", "b"], 1)
    with pytest.raises(ValueError):
        dense_top_k(matrix, np.array([np.nan, 0], dtype=np.float32), ["a", "b"], 1)
    with pytest.raises(ValueError):
        dense_top_k(matrix, np.ones(2, dtype=np.float32), ["a"], 1)


def test_dense_index_searches_and_validates_its_matrix(embedder: FakeEmbedder) -> None:
    matrix = embedder.encode_documents(TEXTS)
    hits = DenseIndex(IDS, matrix, embedder).search("dead-letter queue messages", 2)
    assert hits[0].chunk_id == "c2" and hits[0].method == "dense" and len(hits) == 2
    with pytest.raises(ValueError, match="unit length"):
        DenseIndex(IDS, matrix * 2, embedder)
    with pytest.raises(ValueError, match="shape"):
        DenseIndex(IDS[:2], matrix, embedder)
    with pytest.raises(ValueError, match="float32"):
        DenseIndex(IDS, matrix.astype(np.float64), embedder)
