import itertools

from faultgraph.ingestion.chunk import ChunkerConfig, chunk_document, estimate_tokens, section_id
from faultgraph.ingestion.parse import parse_markdown
from faultgraph.ingestion.sources import Source

SOURCE = Source(
    source_id="doc-one",
    path="one.md",
    type="internal_runbook",
    services=("sqs",),
    language="en",
    parser="markdown",
    enabled=True,
    rights_review="project_owned",
)


def _paragraph(word: str, count: int) -> str:
    return " ".join(f"{word}{i}" for i in range(count))


def test_section_ids_are_slugs_of_the_heading_path() -> None:
    assert section_id("doc", ("Evidence required", "Step 1")) == "doc#evidence-required/step-1"
    assert section_id("doc", ()) == "doc#intro"


def test_each_small_section_becomes_one_chunk() -> None:
    doc = parse_markdown("# T\n\n## A\n\none\n\ntwo\n\n## B\n\nthree\n")
    chunks = chunk_document(SOURCE, doc, "sha256:x")
    assert [(c.section_id, c.text) for c in chunks] == [
        ("doc-one#a", "one\n\ntwo"),
        ("doc-one#b", "three"),
    ]


def test_chunking_is_deterministic_and_ids_are_unique() -> None:
    doc = parse_markdown("# T\n\n## A\n\none\n\n## B\n\none\n")
    first = chunk_document(SOURCE, doc, "sha256:x")
    assert first == chunk_document(SOURCE, doc, "sha256:x")
    assert len({c.chunk_id for c in first}) == len(first)


def test_ids_change_with_the_content_hash() -> None:
    doc = parse_markdown("# T\n\n## A\n\none\n")
    before = chunk_document(SOURCE, doc, "sha256:x")[0].chunk_id
    assert chunk_document(SOURCE, doc, "sha256:y")[0].chunk_id != before


def test_a_long_section_splits_within_the_limit_and_overlaps() -> None:
    paragraphs = [_paragraph(f"p{n}w", 30) for n in range(6)]
    doc = parse_markdown("# T\n\n## A\n\n" + "\n\n".join(paragraphs) + "\n")
    config = ChunkerConfig(max_tokens=70, overlap_tokens=30)
    chunks = chunk_document(SOURCE, doc, "sha256:x", config)
    assert len(chunks) > 1
    assert all(c.token_estimate <= config.max_tokens for c in chunks)
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))
    for previous, following in itertools.pairwise(chunks):
        assert previous.text.split("\n\n")[-1] == following.text.split("\n\n")[0]
    assert all(any(p in c.text for c in chunks) for p in paragraphs)


def test_an_oversized_block_is_split_by_lines_without_losing_text() -> None:
    lines = [_paragraph(f"l{n}w", 10) for n in range(12)]
    doc = parse_markdown("# T\n\n## A\n\n```text\n" + "\n".join(lines) + "\n```\n")
    config = ChunkerConfig(max_tokens=40, overlap_tokens=0)
    chunks = chunk_document(SOURCE, doc, "sha256:x", config)
    assert all(c.token_estimate <= config.max_tokens for c in chunks)
    assert all(any(line in c.text for c in chunks) for line in lines)


def test_token_estimate_counts_words_and_punctuation() -> None:
    assert estimate_tokens("Task timed out, twice.") == 6
