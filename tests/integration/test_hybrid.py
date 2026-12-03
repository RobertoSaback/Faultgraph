from pathlib import Path

import pytest

from faultgraph.domain.errors import BundleError, ConfigurationError
from faultgraph.ingestion.bundle import build_bundle, load_current_bundle, load_dense_matrix
from faultgraph.retrieval.contracts import RetrievalConfig
from faultgraph.wiring import build_searcher
from tests.conftest import FakeEmbedder, FakeReranker


def test_dense_vectors_get_their_own_version_and_round_trip(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    index_root = tmp_path / "indexes"
    lexical = build_bundle(corpus, index_root)
    dense = build_bundle(corpus, index_root, embedder=embedder)
    assert lexical.embedding is None and dense.embedding is not None
    assert dense.index_version != lexical.index_version
    assert dense.embedding.truncated_chunk_ids == ()

    bundle = load_current_bundle(index_root)
    assert load_dense_matrix(bundle).shape == (len(bundle.chunks), embedder.dimension)
    # A rebuild reuses the bundle on disk, embedding metadata included.
    assert build_bundle(corpus, index_root, embedder=embedder) == dense


def test_tampered_dense_vectors_are_refused(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    index_root = tmp_path / "indexes"
    manifest = build_bundle(corpus, index_root, embedder=embedder)
    path = index_root / manifest.index_version / "dense.npy"
    path.write_bytes(path.read_bytes()[:-4] + b"\x00\x00\x80\x3f")
    with pytest.raises(BundleError, match="checksum"):
        load_current_bundle(index_root)


def test_a_bundle_is_never_searched_with_another_embedding_model(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    build_bundle(corpus, tmp_path, embedder=embedder)
    other = FakeEmbedder()
    other.revision = "r2"
    with pytest.raises(ConfigurationError):
        build_searcher(load_current_bundle(tmp_path), other)


def test_hybrid_search_records_every_stage(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder, reranker: FakeReranker
) -> None:
    build_bundle(corpus, tmp_path, embedder=embedder)
    bundle = load_current_bundle(tmp_path)
    result = build_searcher(bundle, embedder, reranker).search("gamma text")

    assert not result.degraded and result.warnings == ()
    assert set(result.lists) == {"bm25", "dense"}
    assert set(result.timings_ms) == {"bm25", "dense", "fusion", "rerank"}
    top = bundle.chunk(result.selected[0])
    assert top is not None and top.section_id == "doc-one#second"
    first = result.candidates[0]
    assert first.rank == 1 and first.rrf_score is not None and first.rerank_score is not None
    assert first.rank_before_rerank is not None and set(first.method_ranks) <= {"bm25", "dense"}
    assert [c.rank for c in result.candidates] == list(range(1, len(result.candidates) + 1))
    assert len(set(result.selected)) == len(result.selected)


def test_single_method_modes_skip_fusion_scores(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    build_bundle(corpus, tmp_path, embedder=embedder)
    searcher = build_searcher(load_current_bundle(tmp_path), embedder)
    result = searcher.search("alpha", RetrievalConfig(mode="bm25", rerank=False))
    assert set(result.lists) == {"bm25"}
    assert all(c.rrf_score is None and c.rerank_score is None for c in result.candidates)
    assert [c.chunk_id for c in result.candidates] == [h.chunk_id for h in result.lists["bm25"]]


def test_missing_components_degrade_and_say_so(corpus: Path, tmp_path: Path) -> None:
    build_bundle(corpus, tmp_path)
    searcher = build_searcher(load_current_bundle(tmp_path))
    result = searcher.search("alpha")
    assert result.degraded
    assert result.warnings == ("dense_unavailable", "reranker_unavailable")
    assert set(result.lists) == {"bm25"} and result.selected

    dense_only = searcher.search("alpha", RetrievalConfig(mode="dense", rerank=False))
    assert dense_only.selected == () and dense_only.warnings == ("dense_unavailable",)


def test_a_failing_reranker_falls_back_to_the_fused_order(
    corpus: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    class Broken(FakeReranker):
        def score(self, query: str, texts: list[str]) -> list[float]:
            return [float("nan")] * len(texts)

    build_bundle(corpus, tmp_path, embedder=embedder)
    bundle = load_current_bundle(tmp_path)
    plain = build_searcher(bundle, embedder).search("text", RetrievalConfig(rerank=False))
    broken = build_searcher(bundle, embedder, Broken()).search("text")
    assert broken.warnings == ("reranker_failed",) and broken.degraded
    assert broken.selected == plain.selected
    assert all(c.rerank_score is None for c in broken.candidates)
