import math

import pytest

from faultgraph.evaluation.metrics import (
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)


def test_precision_counts_missing_positions_as_misses() -> None:
    assert precision_at_k(["a", "x"], {"a", "b"}, 5) == pytest.approx(1 / 5)


def test_recall_and_its_undefined_case() -> None:
    assert recall_at_k(["a", "x", "b"], {"a", "b"}, 2) == pytest.approx(0.5)
    assert recall_at_k(["a"], set(), 5) is None


def test_reciprocal_rank() -> None:
    assert reciprocal_rank(["x", "a"], {"a"}, 10) == pytest.approx(0.5)
    assert reciprocal_rank(["x", "a"], {"a"}, 1) == 0.0
    assert reciprocal_rank([], {"a"}, 10) == 0.0


def test_duplicates_are_ignored() -> None:
    assert reciprocal_rank(["x", "x", "a"], {"a"}, 10) == pytest.approx(0.5)
    assert precision_at_k(["a", "a"], {"a"}, 2) == pytest.approx(0.5)


def test_ndcg_matches_a_hand_computed_value() -> None:
    grades = {"a": 3, "b": 2, "c": 1}
    assert ndcg_at_k(["a", "b", "c"], grades, 10) == pytest.approx(1.0)
    dcg = (2**1 - 1) / math.log2(2) + (2**3 - 1) / math.log2(3)
    ideal = (2**3 - 1) / math.log2(2) + (2**2 - 1) / math.log2(3) + (2**1 - 1) / math.log2(4)
    assert ndcg_at_k(["c", "a"], grades, 10) == pytest.approx(dcg / ideal)
    assert ndcg_at_k(["a"], {}, 10) is None


def test_percentile_uses_nearest_rank() -> None:
    values = [1.0, 2.0, 3.0, 4.0]
    assert percentile(values, 50) == 2.0
    assert percentile(values, 95) == 4.0
    with pytest.raises(ValueError):
        percentile([], 50)
