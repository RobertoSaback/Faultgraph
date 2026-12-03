# The MVP is English-only

Corpus, runbooks, queries and interface are in English, and the embedding model is `BAAI/bge-small-en-v1.5`. Questions in other languages are out of scope.

Changing this later is expensive: a multilingual model means rebuilding every index, remapping the Relevance Judgments and rerunning every benchmark.
