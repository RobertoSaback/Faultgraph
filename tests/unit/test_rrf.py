import pytest

from faultgraph.retrieval.rrf import rrf


def test_scores_follow_the_formula() -> None:
    fused = rrf({"bm25": ["a", "b"], "dense": ["b", "a", "c"]}, k=60)
    scores = {item: score for item, score, _ in fused}
    assert scores["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert scores["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert scores["c"] == pytest.approx(1 / 63)


def test_ties_break_by_id_and_ranks_are_recorded() -> None:
    fused = rrf({"bm25": ["b", "a"], "dense": ["a", "b"]})
    assert [item for item, _, _ in fused] == ["a", "b"]
    assert fused[0][2] == {"bm25": 2, "dense": 1}


def test_a_missing_item_contributes_once() -> None:
    fused = dict((item, ranks) for item, _, ranks in rrf({"bm25": ["a"], "dense": ["b"]}))
    assert fused == {"a": {"bm25": 1}, "b": {"dense": 1}}


def test_duplicates_count_once_and_do_not_shift_ranks() -> None:
    fused = rrf({"bm25": ["a", "a", "b"]}, k=1)
    assert [(item, ranks["bm25"]) for item, _, ranks in fused] == [("a", 1), ("b", 2)]


def test_weights_scale_a_method() -> None:
    fused = rrf({"bm25": ["a"], "dense": ["b"]}, weights={"bm25": 1.0, "dense": 2.0})
    assert [item for item, _, _ in fused] == ["b", "a"]


def test_empty_input_and_bad_parameters() -> None:
    assert rrf({}) == []
    assert rrf({"bm25": []}) == []
    with pytest.raises(ValueError):
        rrf({"bm25": ["a"]}, k=0)
    with pytest.raises(ValueError):
        rrf({"bm25": ["a"]}, weights={"bm25": -1.0})
