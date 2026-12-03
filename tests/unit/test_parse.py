import pytest

from faultgraph.domain.errors import SourceError
from faultgraph.ingestion.parse import parse_markdown


def test_sections_carry_their_heading_path() -> None:
    doc = parse_markdown("# T\n\nintro\n\n## A\n\na\n\n### B\n\nb\n\n## C\n\nc\n")
    assert doc.title == "T"
    assert [section.path for section in doc.sections] == [(), ("A",), ("A", "B"), ("C",)]
    assert [section.blocks for section in doc.sections] == [("intro",), ("a",), ("b",), ("c",)]


def test_a_fenced_block_stays_whole_and_hides_its_headings() -> None:
    doc = parse_markdown("# T\n\n## A\n\n```text\n# not a heading\n\nstill code\n```\n\nafter\n")
    assert doc.sections[0].blocks == ("```text\n# not a heading\n\nstill code\n```", "after")


def test_a_table_is_one_block() -> None:
    doc = parse_markdown("# T\n\n## A\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    assert len(doc.sections[0].blocks) == 1


def test_sections_without_content_are_dropped() -> None:
    doc = parse_markdown("# T\n\n## Empty\n\n## Full\n\ntext\n")
    assert [section.path for section in doc.sections] == [("Full",)]


@pytest.mark.parametrize(
    "text",
    ["no heading\n", "# A\n\ntext\n\n# B\n\ntext\n", "# T\n\n```\nunclosed\n", "# Only a title\n"],
)
def test_malformed_documents_are_rejected(text: str) -> None:
    with pytest.raises(SourceError):
        parse_markdown(text)
