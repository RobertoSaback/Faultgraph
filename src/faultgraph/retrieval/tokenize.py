import re

TOKENIZER_VERSION = "compound-v1"

_WORD = re.compile(r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*")
_PIECE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "then",
        "there",
        "these",
        "this",
        "to",
        "was",
        "what",
        "when",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
    ]
)


def tokenize(text: str) -> list[str]:
    """Lowercase lexical tokens that keep identifiers searchable.

    A compound such as `order-worker`, `error_code` or `ReportBatchItemFailures` yields the
    whole identifier and each of its parts, so both the exact name and its words match.
    """
    tokens: list[str] = []
    for match in _WORD.finditer(text):
        raw = match.group(0)
        whole = raw.lower()
        parts = [
            part.lower() for piece in re.split(r"[-_.]", raw) for part in _PIECE.findall(piece)
        ]
        if len(parts) > 1:
            tokens.append(whole)
            tokens.extend(part for part in parts if part not in _STOPWORDS)
        elif whole not in _STOPWORDS:
            tokens.append(whole)
    return tokens
