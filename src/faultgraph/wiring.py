"""Composition root: turns settings and a bundle into ready-to-use components."""

from faultgraph.agent.investigator import AgentDeps, AgentLimits, Investigator
from faultgraph.agent.knowledge import Searcher
from faultgraph.agent.schemas import ResourceInfo
from faultgraph.domain.errors import BundleError, ConfigurationError
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import Bundle, load_current_bundle, load_dense_matrix
from faultgraph.providers.llm import LLMProvider, NoLLMProvider
from faultgraph.providers.stored_telemetry import StoredTelemetryProvider
from faultgraph.retrieval.bm25 import Bm25Index
from faultgraph.retrieval.contracts import EmbeddingProvider, Reranker, index_text
from faultgraph.retrieval.dense import DenseIndex
from faultgraph.retrieval.hybrid import HybridSearcher
from faultgraph.scenarios.topology import RESOURCES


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


def build_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "ollama":
        from faultgraph.providers.ollama import OllamaProvider

        return OllamaProvider(
            settings.ollama_base_url, settings.llm_model, settings.llm_context_tokens
        )
    if settings.llm_provider == "anthropic":
        from faultgraph.providers.anthropic import AnthropicProvider

        assert settings.anthropic_api_key is not None  # checked by Settings
        return AnthropicProvider(settings.anthropic_api_key.get_secret_value(), settings.llm_model)
    return NoLLMProvider()


def build_investigator(
    settings: Settings,
    bundle: Bundle | None,
    searcher: Searcher | None,
    llm: LLMProvider | None = None,
) -> Investigator:
    """The investigator sees the Cloud Sandbox only as a catalogue and a telemetry provider."""
    catalog = {
        resource.resource_id: ResourceInfo(
            resource_id=resource.resource_id, service=resource.service, metrics=resource.metrics
        )
        for resource in RESOURCES
    }
    return Investigator(
        AgentDeps(
            llm=llm or build_llm(settings),
            catalog=catalog,
            searcher=searcher,
            chunks={chunk.chunk_id: chunk for chunk in bundle.chunks} if bundle else {},
            telemetry=StoredTelemetryProvider(settings.db_path),
            limits=AgentLimits(
                max_llm_calls=settings.max_llm_calls,
                max_tool_calls=settings.max_tool_calls,
                max_corrective_retries=settings.max_corrective_retries,
                deadline_seconds=settings.max_investigation_seconds,
                llm_timeout_seconds=settings.llm_timeout_seconds,
                llm_context_tokens=settings.llm_context_tokens,
                llm_max_output_tokens=settings.llm_max_output_tokens,
                min_rerank_score=settings.min_rerank_score,
            ),
        )
    )


def load_knowledge(settings: Settings) -> tuple[Bundle | None, HybridSearcher | None]:
    """Load the current bundle and a searcher over it, with local models if enabled."""
    try:
        bundle = load_current_bundle(settings.index_root)
    except BundleError:
        return None, None
    embedder = load_embedder(settings) if settings.local_models else None
    reranker = load_reranker(settings) if settings.local_models else None
    return bundle, build_searcher(bundle, embedder, reranker)
