import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from faultgraph import __version__
from faultgraph.domain.errors import BundleError, SourceError
from faultgraph.domain.models import Chunk, StrictModel
from faultgraph.ingestion.chunk import CHUNKER_VERSION, ChunkerConfig, chunk_document
from faultgraph.ingestion.parse import parse_markdown
from faultgraph.ingestion.sources import load_sources, read_source

BUNDLE_SCHEMA_VERSION = 1
_VERSION = re.compile(r"^idx_[0-9a-f]{12}$")
_FILES = ("manifest.json", "chunks.jsonl", "chunk_ids.json", "source_manifest.json")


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


class Manifest(StrictModel):
    schema_version: int
    index_version: str
    corpus_hash: str
    chunker_version: str
    chunker_config: ChunkerConfig
    source_count: int
    chunk_count: int
    created_at: str
    code_version: str


class Bundle(StrictModel):
    """An immutable, verified index bundle loaded in memory."""

    manifest: Manifest
    sources: tuple[SourceRecord, ...]
    chunks: tuple[Chunk, ...]

    def chunk(self, chunk_id: str) -> Chunk | None:
        return next((chunk for chunk in self.chunks if chunk.chunk_id == chunk_id), None)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def build_bundle(
    sources_file: Path, index_root: Path, config: ChunkerConfig | None = None
) -> Manifest:
    """Build a bundle from the enabled sources, verify it and make it current."""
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
    identity = [BUNDLE_SCHEMA_VERSION, corpus_hash, CHUNKER_VERSION, config.model_dump()]
    index_version = "idx_" + _sha256(_dump(identity))[:12]
    manifest = Manifest(
        schema_version=BUNDLE_SCHEMA_VERSION,
        index_version=index_version,
        corpus_hash=corpus_hash,
        chunker_version=CHUNKER_VERSION,
        chunker_config=config,
        source_count=len(records),
        chunk_count=len(chunks),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_version=__version__,
    )

    index_root.mkdir(parents=True, exist_ok=True)
    final = index_root / index_version
    if not final.exists():
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=index_root))
        try:
            files = {
                "manifest.json": _dump(manifest.model_dump(mode="json")),
                "chunks.jsonl": "".join(c.model_dump_json() + "\n" for c in chunks).encode(),
                "chunk_ids.json": _dump(chunk_ids),
                "source_manifest.json": _dump([r.model_dump(mode="json") for r in records]),
            }
            for name, data in files.items():
                (staging / name).write_bytes(data)
            checksums = "".join(f"{_sha256(files[name])}  {name}\n" for name in _FILES)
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
        if set(expected) != set(_FILES):
            raise BundleError("checksums.sha256 does not list exactly the bundle files")
        data = {name: (directory / name).read_bytes() for name in _FILES}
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
    return Bundle(manifest=manifest, sources=sources, chunks=chunks)
