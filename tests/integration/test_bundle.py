import json
from pathlib import Path

import pytest

from faultgraph.domain.errors import BundleError, SourceError
from faultgraph.ingestion.bundle import build_bundle, load_current_bundle


def test_build_then_load_round_trips(corpus: Path, tmp_path: Path) -> None:
    index_root = tmp_path / "indexes"
    manifest = build_bundle(corpus, index_root)
    bundle = load_current_bundle(index_root)
    assert bundle.manifest == manifest
    assert [s.source_id for s in bundle.sources] == ["doc-one"]
    assert [c.section_id for c in bundle.chunks] == [
        "doc-one#intro",
        "doc-one#first",
        "doc-one#first/nested",
        "doc-one#second",
    ]
    assert bundle.chunk(bundle.chunks[0].chunk_id) == bundle.chunks[0]
    assert bundle.chunk("chk_missing") is None
    assert not list(index_root.glob(".staging-*"))
    # Built by one user, served by another: the bundle must be world-readable.
    assert (index_root / manifest.index_version).stat().st_mode & 0o005 == 0o005


def test_the_version_depends_only_on_content(corpus: Path, tmp_path: Path) -> None:
    first = build_bundle(corpus, tmp_path / "a")
    assert build_bundle(corpus, tmp_path / "b").index_version == first.index_version
    assert build_bundle(corpus, tmp_path / "a").index_version == first.index_version

    doc = corpus.parent / "docs" / "one.md"
    doc.write_text(doc.read_text("utf-8") + "\nMore text.\n", "utf-8")
    second = build_bundle(corpus, tmp_path / "a")
    assert second.index_version != first.index_version
    assert load_current_bundle(tmp_path / "a").manifest.index_version == second.index_version
    assert (tmp_path / "a" / first.index_version).is_dir()


def test_a_tampered_bundle_is_refused(corpus: Path, tmp_path: Path) -> None:
    index_root = tmp_path / "indexes"
    manifest = build_bundle(corpus, index_root)
    chunks = index_root / manifest.index_version / "chunks.jsonl"
    chunks.write_text(chunks.read_text("utf-8").replace("Alpha", "Omega"), "utf-8")
    with pytest.raises(BundleError, match="checksum"):
        load_current_bundle(index_root)


def test_a_missing_or_hostile_pointer_is_refused(tmp_path: Path) -> None:
    with pytest.raises(BundleError):
        load_current_bundle(tmp_path)
    (tmp_path / "current.json").write_text(json.dumps({"index_version": "../../etc"}), "utf-8")
    with pytest.raises(BundleError, match="invalid index version"):
        load_current_bundle(tmp_path)


def test_a_broken_source_fails_the_build_and_keeps_the_current_bundle(
    corpus: Path, tmp_path: Path
) -> None:
    index_root = tmp_path / "indexes"
    good = build_bundle(corpus, index_root)
    (corpus.parent / "docs" / "one.md").write_text("no heading here\n", "utf-8")
    with pytest.raises(SourceError):
        build_bundle(corpus, index_root)
    assert load_current_bundle(index_root).manifest.index_version == good.index_version
