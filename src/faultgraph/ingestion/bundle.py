import hashlib
import io
import json
import os
import re
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from faultgraph import __version__
from faultgraph.domain.errors import BundleError, SourceError
from faultgraph.domain.models import Chunk, StrictModel
from faultgraph.ingestion.chunk import CHUNKER_VERSION, ChunkerConfig, chunk_document
from faultgraph.ingestion.parse import parse_markdown
from faultgraph.ingestion.sources import load_sources, read_source
from faultgraph.retrieval.contracts import EmbeddingProvider, Vector, index_text
from faultgraph.retrieval.tokenize import TOKENIZER_VERSION

BUNDLE_SCHEMA_VERSION = 2
_VERSION = re.compile(r"^idx_[0-9a-f]{12}$")
_FILES = ("manifest.json", "chunks.jsonl", "chunk_ids.json", "source_manifest.json")
_DENSE_FILE = "dense.npy"


class SourceRecord(StrictModel):
    source_id: str
    title: str
    type: str
    services: tuple[str, ...]
    source_ref: str
    rights_review: str
    content_hash: str
    size_bytes: int
    chunk_count: int


class EmbeddingInfo(StrictModel):
    """The model that produced `dense.npy`. Vectors of different models never mix."""

    model_id: str
    revision: str
    dimension: int
    max_tokens: int
    truncated_chunk_ids: tuple[str, ...]


class Manifest(StrictModel):
    schema_version: int
    index_version: str
    corpus_hash: str
    chunker_version: str
    chunker_config: ChunkerConfig
    tokenizer_version: str
    embedding: EmbeddingInfo | None
    source_count: int
    chunk_count: int
    created_at: str
    code_version: str


class Bundle(StrictModel):
    """An immutable, verified index bundle loaded in memory."""

    manifest: Manifest
    sources: tuple[SourceRecord, ...]
    chunks: tuple[Chunk, ...]
    directory: Path

    def chunk(self, chunk_id: str) -> Chunk | None:
        return next((chunk for chunk in self.chunks if chunk.chunk_id == chunk_id), None)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def build_bundle(
    sources_file: Path,
    index_root: Path,
    config: ChunkerConfig | None = None,
    embedder: EmbeddingProvider | None = None,
) -> Manifest:
    """Build a bundle from the enabled sources, verify it and make it current.

    With an `embedder` the bundle also carries dense vectors and gets its own version.
    """
    config = config or ChunkerConfig()
    source_list = load_sources(sources_file)
    if not source_list.enabled:
        raise SourceError("no source is enabled")

    records: list[SourceRecord] = []
    chunks: list[Chunk] = []
    for source in sorted(source_list.enabled, key=lambda item: item.source_id):
        raw = read_source(source, sources_file.parent)
        content_hash = "sha256:" + _sha256(raw)
        try:
            document = parse_markdown(raw.decode("utf-8"))
        except (UnicodeDecodeError, SourceError) as exc:
            raise SourceError(f"source {source.source_id} cannot be parsed: {exc}") from exc
        doc_chunks = chunk_document(source, document, content_hash, config)
        chunks.extend(doc_chunks)
        records.append(
            SourceRecord(
                source_id=source.source_id,
                title=document.title,
                type=source.type,
                services=source.services,
                source_ref=source.path or "",
                rights_review=source.rights_review,
                content_hash=content_hash,
                size_bytes=len(raw),
                chunk_count=len(doc_chunks),
            )
        )

    chunk_ids = [chunk.chunk_id for chunk in chunks]
    if len(chunk_ids) != len(set(chunk_ids)):
        raise BundleError("chunk ids are not unique")

    corpus_hash = _sha256(_dump([[r.source_id, r.content_hash] for r in records]))
    identity = [
        BUNDLE_SCHEMA_VERSION,
        corpus_hash,
        CHUNKER_VERSION,
        config.model_dump(),
        TOKENIZER_VERSION,
        [embedder.model_id, embedder.revision] if embedder else None,
    ]
    index_version = "idx_" + _sha256(_dump(identity))[:12]
    index_root.mkdir(parents=True, exist_ok=True)
    final = index_root / index_version
    dense: bytes | None = None
    embedding: EmbeddingInfo | None = None
    if embedder is not None and not final.exists():
        texts = [index_text(chunk) for chunk in chunks]
        matrix = embedder.encode_documents(texts)
        if matrix.shape != (len(chunks), embedder.dimension) or not np.isfinite(matrix).all():
            raise BundleError("the embedding model returned an unusable matrix")
        buffer = io.BytesIO()
        np.save(buffer, matrix.astype(np.float32), allow_pickle=False)
        dense = buffer.getvalue()
        embedding = EmbeddingInfo(
            model_id=embedder.model_id,
            revision=embedder.revision,
            dimension=embedder.dimension,
            max_tokens=embedder.max_tokens,
            truncated_chunk_ids=tuple(
                chunk.chunk_id
                for chunk, text in zip(chunks, texts, strict=True)
                if embedder.count_tokens(text) > embedder.max_tokens
            ),
        )
    manifest = Manifest(
        schema_version=BUNDLE_SCHEMA_VERSION,
        index_version=index_version,
        corpus_hash=corpus_hash,
        chunker_version=CHUNKER_VERSION,
        chunker_config=config,
        tokenizer_version=TOKENIZER_VERSION,
        embedding=embedding,
        source_count=len(records),
        chunk_count=len(chunks),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_version=__version__,
    )

    if not final.exists():
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=index_root))
        try:
            files = {
                "manifest.json": _dump(manifest.model_dump(mode="json")),
                "chunks.jsonl": "".join(c.model_dump_json() + "\n" for c in chunks).encode(),
                "chunk_ids.json": _dump(chunk_ids),
                "source_manifest.json": _dump([r.model_dump(mode="json") for r in records]),
            }
            if dense is not None:
                files[_DENSE_FILE] = dense
            for name, data in files.items():
                (staging / name).write_bytes(data)
            checksums = "".join(f"{_sha256(data)}  {name}\n" for name, data in files.items())
            (staging / "checksums.sha256").write_text(checksums, "utf-8")
            _read_bundle(staging, index_version)
            # mkdtemp creates the directory private to its owner; a bundle is built by one
            # user and served by another.
            staging.chmod(0o755)
            os.replace(staging, final)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    loaded = _read_bundle(final, index_version)
    pointer = index_root / "current.json.tmp"
    pointer.write_bytes(_dump({"index_version": index_version}))
    os.replace(pointer, index_root / "current.json")
    return loaded.manifest


def load_current_bundle(index_root: Path) -> Bundle:
    """Load and verify the bundle that `current.json` points to."""
    try:
        pointer = json.loads((index_root / "current.json").read_text("utf-8"))
        index_version = pointer["index_version"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BundleError(f"no current index bundle in {index_root}: {exc}") from exc
    if not isinstance(index_version, str) or not _VERSION.fullmatch(index_version):
        raise BundleError("current.json names an invalid index version")
    return _read_bundle(index_root / index_version, index_version)


def _read_bundle(directory: Path, index_version: str) -> Bundle:
    try:
        expected = {}
        for line in (directory / "checksums.sha256").read_text("utf-8").splitlines():
            digest, name = line.split("  ", 1)
            expected[name] = digest
        if not set(_FILES) <= set(expected) <= {*_FILES, _DENSE_FILE}:
            raise BundleError("checksums.sha256 does not list exactly the bundle files")
        data = {name: (directory / name).read_bytes() for name in expected}
        for name, content in data.items():
            if _sha256(content) != expected[name]:
                raise BundleError(f"checksum mismatch for {name}")
        manifest = Manifest.model_validate_json(data["manifest.json"])
        sources = tuple(
            SourceRecord.model_validate(item) for item in json.loads(data["source_manifest.json"])
        )
        chunks = tuple(
            Chunk.model_validate_json(line) for line in data["chunks.jsonl"].splitlines() if line
        )
        chunk_ids = json.loads(data["chunk_ids.json"])
    except (OSError, ValueError, ValidationError) as exc:
        raise BundleError(f"bundle {directory.name} cannot be read: {exc}") from exc
    if manifest.schema_version != BUNDLE_SCHEMA_VERSION:
        raise BundleError(f"unsupported bundle schema {manifest.schema_version}")
    if manifest.index_version != index_version:
        raise BundleError("manifest index version does not match the bundle directory")
    if [chunk.chunk_id for chunk in chunks] != chunk_ids or len(chunks) != manifest.chunk_count:
        raise BundleError("chunks do not match the manifest")
    if len(sources) != manifest.source_count:
        raise BundleError("sources do not match the manifest")
    if (manifest.embedding is not None) != (_DENSE_FILE in expected):
        raise BundleError("dense vectors and the manifest disagree")
    return Bundle(manifest=manifest, sources=sources, chunks=chunks, directory=directory)


def load_dense_matrix(bundle: Bundle) -> Vector:
    """Load the dense vectors of a verified bundle. Never unpickles anything."""
    info = bundle.manifest.embedding
    if info is None:
        raise BundleError("this bundle has no dense vectors")
    try:
        matrix = np.load(bundle.directory / _DENSE_FILE, allow_pickle=False)
    except (OSError, ValueError) as exc:
        raise BundleError(f"dense vectors cannot be read: {exc}") from exc
    if matrix.dtype != np.float32 or matrix.shape != (len(bundle.chunks), info.dimension):
        raise BundleError("dense vectors do not match the manifest")
    return np.asarray(matrix, dtype=np.float32)
