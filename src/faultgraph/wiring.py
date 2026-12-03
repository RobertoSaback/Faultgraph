"""Composition root: turns settings and a bundle into ready-to-use components."""

from faultgraph.domain.errors import ConfigurationError
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import Bundle, load_dense_matrix
from faultgraph.retrieval.bm25 import Bm25Index
from faultgraph.retrieval.contracts import EmbeddingProvider, Reranker, index_text
from faultgraph.retrieval.dense import DenseIndex
from faultgraph.retrieval.hybrid import HybridSearcher


def load_embedder(settings: Settings) -> EmbeddingProvider:
    from faultgraph.providers.local_models import BGE_QUERY_PREFIX, SentenceTransformerEmbedder

    prefix = BGE_QUERY_PREFIX if "bge-" in settings.embedding_model else ""
    return SentenceTransformerEmbedder(
        settings.embedding_model, settings.embedding_revision, query_prefix=prefix
    )


def load_reranker(settings: Settings) -> Reranker:
    from faultgraph.providers.local_models import CrossEncoderReranker

    return CrossEncoderReranker(settings.rerank_model, settings.rerank_revision)


def build_searcher(
    bundle: Bundle,
    embedder: EmbeddingProvider | None = None,
    reranker: Reranker | None = None,
) -> HybridSearcher:
    """Build a searcher over a bundle. Without models it is lexical-only."""
    chunk_ids = [chunk.chunk_id for chunk in bundle.chunks]
    bm25 = Bm25Index(chunk_ids, [index_text(chunk) for chunk in bundle.chunks])
    dense: DenseIndex | None = None
    info = bundle.manifest.embedding
    if embedder is not None and info is not None:
        if (embedder.model_id, embedder.revision) != (info.model_id, info.revision):
            raise ConfigurationError(
                f"the bundle was embedded with {info.model_id}@{info.revision}, "
                f"not {embedder.model_id}@{embedder.revision}"
            )
        dense = DenseIndex(chunk_ids, load_dense_matrix(bundle), embedder)
    return HybridSearcher(bundle.manifest.index_version, bundle.chunks, bm25, dense, reranker)
