import hashlib
import re

from pydantic import Field

from faultgraph.domain.models import Chunk, StrictModel
from faultgraph.ingestion.parse import ParsedDocument
from faultgraph.ingestion.sources import Source

CHUNKER_VERSION = "section-v1"

_TOKEN = re.compile(r"\w+|[^\w\s]")
_SLUG = re.compile(r"[^a-z0-9]+")


class ChunkerConfig(StrictModel):
    """Sizes are token estimates, not the tokenizer counts of any model."""

    max_tokens: int = Field(default=400, ge=20)
    overlap_tokens: int = Field(default=60, ge=0)


def estimate_tokens(text: str) -> int:
    """Count words and punctuation marks. An approximation used only to size chunks."""
    return len(_TOKEN.findall(text))


def slugify(text: str) -> str:
    return _SLUG.sub("-", text.lower()).strip("-")


def section_id(doc_id: str, path: tuple[str, ...]) -> str:
    """Identifier of a section that survives re-chunking."""
    return f"{doc_id}#{'/'.join(slugify(part) for part in path) or 'intro'}"


def _split_oversized(block: str, max_tokens: int) -> list[str]:
    if estimate_tokens(block) <= max_tokens:
        return [block]
    pieces: list[str] = []
    current: list[str] = []
    for line in block.split("\n"):
        candidate = [*current, line]
        if current and estimate_tokens("\n".join(candidate)) > max_tokens:
            pieces.append("\n".join(current))
            current = [line]
        else:
            current = candidate
    if current:
        pieces.append("\n".join(current))
    return [piece for piece in pieces if piece.strip()]


def _group(blocks: list[str], config: ChunkerConfig) -> list[list[str]]:
    groups: list[list[str]] = []
    current: list[str] = []
    fresh = 0  # blocks in `current` that are not overlap carried from the previous group

    def size(items: list[str]) -> int:
        return sum(estimate_tokens(item) for item in items)

    for block in blocks:
        if fresh and size(current) + estimate_tokens(block) > config.max_tokens:
            groups.append(current)
            tail: list[str] = []
            for previous in reversed(current):
                if size([previous, *tail]) > config.overlap_tokens:
                    break
                tail.insert(0, previous)
            current, fresh = tail, 0
        if not fresh and current and size(current) + estimate_tokens(block) > config.max_tokens:
            current = []
        current.append(block)
        fresh += 1
    if fresh:
        groups.append(current)
    return groups


def chunk_document(
    source: Source,
    document: ParsedDocument,
    content_hash: str,
    config: ChunkerConfig | None = None,
) -> list[Chunk]:
    """Chunk section by section. Equal inputs always give equal chunks and ids."""
    config = config or ChunkerConfig()
    chunks: list[Chunk] = []
    for section in document.sections:
        blocks = [
            piece
            for block in section.blocks
            for piece in _split_oversized(block, config.max_tokens)
        ]
        sec_id = section_id(source.source_id, section.path)
        for ordinal, group in enumerate(_group(blocks, config)):
            text = "\n\n".join(group)
            identity = "\x1f".join([content_hash, sec_id, str(ordinal), CHUNKER_VERSION])
            chunks.append(
                Chunk(
                    chunk_id="chk_" + hashlib.sha256(identity.encode()).hexdigest()[:16],
                    doc_id=source.source_id,
                    section_id=sec_id,
                    section_path=section.path,
                    ordinal=ordinal,
                    title=document.title,
                    text=text,
                    source_type=source.type,
                    services=source.services,
                    language=source.language,
                    source_ref=source.path or source.url or "",
                    content_hash=content_hash,
                    chunker_version=CHUNKER_VERSION,
                    token_estimate=estimate_tokens(text),
                )
            )
    return chunks
