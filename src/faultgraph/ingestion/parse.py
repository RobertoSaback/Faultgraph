import re

from faultgraph.domain.errors import SourceError
from faultgraph.domain.models import StrictModel

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^(```|~~~)")


class Section(StrictModel):
    """Content under one heading. `path` lists the headings below the title."""

    path: tuple[str, ...]
    blocks: tuple[str, ...]


class ParsedDocument(StrictModel):
    title: str
    sections: tuple[Section, ...]


def parse_markdown(text: str) -> ParsedDocument:
    """Split Markdown into sections of blocks, keeping fenced code blocks whole."""
    title: str | None = None
    path: list[tuple[int, str]] = []
    sections: list[Section] = []
    blocks: list[str] = []
    current: list[str] = []
    fence: str | None = None

    def close_block() -> None:
        if current:
            blocks.append("\n".join(current).strip("\n"))
            current.clear()

    def close_section() -> None:
        close_block()
        if blocks:
            sections.append(Section(path=tuple(name for _, name in path), blocks=tuple(blocks)))
            blocks.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        fence_match = _FENCE.match(line)
        if fence is not None:
            current.append(line)
            if fence_match and fence_match.group(1) == fence:
                fence = None
                close_block()
            continue
        if fence_match:
            close_block()
            fence = fence_match.group(1)
            current.append(line)
            continue
        heading = _HEADING.match(line)
        if heading:
            level, name = len(heading.group(1)), heading.group(2)
            close_section()
            if level == 1:
                if title is not None:
                    raise SourceError("a document must have exactly one level-1 heading")
                title = name
                continue
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, name))
            continue
        if line.strip():
            current.append(line)
        else:
            close_block()

    if fence is not None:
        raise SourceError("a fenced code block is never closed")
    close_section()
    if title is None:
        raise SourceError("a document must start with a level-1 heading")
    if not sections:
        raise SourceError("a document has no content")
    return ParsedDocument(title=title, sections=tuple(sections))
