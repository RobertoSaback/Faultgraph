# BM25s and NumPy with app-side fusion instead of a search service

The corpus is a few thousand chunks, small enough for exact search in memory. Lexical search uses BM25s, dense search is a normalised float32 matrix in NumPy, fusion is Reciprocal Rank Fusion implemented in the application, and a cross-encoder reranks the fused list. Every stage is therefore inspectable and testable in isolation.

OpenSearch stays behind an optional adapter. Revisit when the corpus outgrows exact search, or when metadata filtering needs exceed what the in-memory index can do.

## Considered options

- **OpenSearch from the start**: rejected, because it needs a JVM locally and a paid service in the cloud, and hides the ranking stages the project exists to show.
