from faultgraph.retrieval.tokenize import tokenize


def test_plain_words_are_lowercased_and_stopwords_dropped() -> None:
    assert tokenize("Why is the Queue growing?") == ["queue", "growing"]


def test_compounds_yield_the_identifier_and_its_parts() -> None:
    assert tokenize("order-worker") == ["order-worker", "order", "worker"]
    assert tokenize("error_code") == ["error_code", "error", "code"]
    assert tokenize("ReportBatchItemFailures") == [
        "reportbatchitemfailures",
        "report",
        "batch",
        "item",
        "failures",
    ]


def test_exact_error_names_and_numbers_survive() -> None:
    assert "accessdeniedexception" in tokenize("AccessDeniedException")
    assert tokenize("HTTP 503") == ["http", "503"]
    assert tokenize("after 30.00 seconds.") == ["after", "30.00", "30", "00", "seconds"]


def test_empty_and_punctuation_only_text_gives_nothing() -> None:
    assert tokenize("") == []
    assert tokenize("?! ...") == []
