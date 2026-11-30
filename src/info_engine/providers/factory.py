"""Extensible AI-provider registry, env-driven factory, and automatic failover wrappers."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from info_engine.config import ProviderEndpointConfig, Settings
from info_engine.logging import get_logger
from info_engine.providers.anthropic import AnthropicLLMProvider
from info_engine.providers.base import (
    EmbeddingProvider,
    EmbeddingResponse,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderError,
    RerankDocument,
    RerankProvider,
    RerankResponse,
)
from info_engine.providers.gemini import GeminiEmbeddingProvider, GeminiLLMProvider
from info_engine.providers.local_fallback import (
    LocalFallbackEmbeddingProvider,
    LocalFallbackLLMProvider,
    LocalFallbackRerankProvider,
)
from info_engine.providers.openai_compat import (
    OpenAICompatibleEmbeddingProvider,
    OpenAICompatibleLLMProvider,
    OpenAICompatibleRerankProvider,
)

logger = get_logger(__name__)

LLMFactory = Callable[[ProviderEndpointConfig], LLMProvider]
EmbeddingFactory = Callable[[ProviderEndpointConfig], EmbeddingProvider]
RerankFactory = Callable[[ProviderEndpointConfig], RerankProvider]


class FallbackLLMProvider:
    """Wraps a primary `LLMProvider` with automatic failover to a secondary provider."""

    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        """Bind primary and secondary LLM providers into a failover pair."""
        self.primary = primary
        self.fallback = fallback
        self.provider_name = f"{primary.provider_name}->{fallback.provider_name}"
        self.model_name = primary.model_name

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Invoke the primary LLM and transparently route to the fallback on `ProviderError`."""
        try:
            return self.primary.generate(request)
        except ProviderError as exc:
            logger.warning(
                "llm_primary_failed_using_fallback",
                primary_provider=self.primary.provider_name,
                fallback_provider=self.fallback.provider_name,
                error=str(exc),
            )
            return self.fallback.generate(request)


class FallbackEmbeddingProvider:
    """Wraps a primary `EmbeddingProvider` with automatic failover to a secondary provider."""

    def __init__(self, primary: EmbeddingProvider, fallback: EmbeddingProvider) -> None:
        """Bind primary and secondary embedding providers into a failover pair."""
        self.primary = primary
        self.fallback = fallback
        self.provider_name = f"{primary.provider_name}->{fallback.provider_name}"
        self.model_name = primary.model_name
        self.embedding_dim = primary.embedding_dim

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        """Invoke the primary embedder and fall back to the secondary provider on failure."""
        try:
            return self.primary.embed(texts)
        except ProviderError as exc:
            logger.warning(
                "embedding_primary_failed_using_fallback",
                primary_provider=self.primary.provider_name,
                fallback_provider=self.fallback.provider_name,
                error=str(exc),
            )
            return self.fallback.embed(texts)


class FallbackRerankProvider:
    """Wraps a cloud `RerankProvider` with automatic failover to a local deterministic reranker."""

    def __init__(self, primary: RerankProvider, fallback: RerankProvider) -> None:
        """Bind a primary reranker with a resilient fallback reranker."""
        self.primary = primary
        self.fallback = fallback
        self.provider_name = f"{primary.provider_name}->{fallback.provider_name}"
        self.model_name = primary.model_name

    def rerank(
        self,
        query: str,
        documents: Sequence[RerankDocument],
        *,
        top_n: int | None = None,
    ) -> RerankResponse:
        """Invoke the primary reranker and degrade gracefully to the fallback on `ProviderError`."""
        try:
            return self.primary.rerank(query, documents, top_n=top_n)
        except ProviderError as exc:
            logger.warning(
                "rerank_primary_failed_using_fallback",
                primary_provider=self.primary.provider_name,
                fallback_provider=self.fallback.provider_name,
                error=str(exc),
            )
            return self.fallback.rerank(query, documents, top_n=top_n)


class ProviderRegistry:
    """Registry allowing custom AI adapters to be plugged in without touching core code."""

    def __init__(self) -> None:
        """Initialize empty capability-scoped adapter maps."""
        self._llm: dict[str, LLMFactory] = {}
        self._embedding: dict[str, EmbeddingFactory] = {}
        self._rerank: dict[str, RerankFactory] = {}

    def register_llm(self, name: str, factory: LLMFactory) -> None:
        """Register an LLM adapter factory under a case-insensitive provider key."""
        self._llm[name.lower()] = factory

    def register_embedding(self, name: str, factory: EmbeddingFactory) -> None:
        """Register an embedding adapter factory under a case-insensitive provider key."""
        self._embedding[name.lower()] = factory

    def register_rerank(self, name: str, factory: RerankFactory) -> None:
        """Register a rerank adapter factory under a case-insensitive provider key."""
        self._rerank[name.lower()] = factory

    def create_llm(self, config: ProviderEndpointConfig) -> LLMProvider:
        """Instantiate the LLM adapter matching `config.provider`."""
        key = config.provider.lower()
        if key not in self._llm:
            supported = ", ".join(sorted(self._llm))
            raise ValueError(f"Unknown LLM provider '{config.provider}'. Registered: {supported}")
        return self._llm[key](config)

    def create_embedding(self, config: ProviderEndpointConfig) -> EmbeddingProvider:
        """Instantiate the embedding adapter matching `config.provider`."""
        key = config.provider.lower()
        if key not in self._embedding:
            supported = ", ".join(sorted(self._embedding))
            raise ValueError(
                f"Unknown Embedding provider '{config.provider}'. Registered: {supported}"
            )
        return self._embedding[key](config)

    def create_rerank(self, config: ProviderEndpointConfig) -> RerankProvider:
        """Instantiate the rerank adapter matching `config.provider`."""
        key = config.provider.lower()
        if key not in self._rerank:
            supported = ", ".join(sorted(self._rerank))
            raise ValueError(
                f"Unknown Rerank provider '{config.provider}'. Registered: {supported}"
            )
        return self._rerank[key](config)

    def registered_providers(self) -> dict[str, list[str]]:
        """Return sorted registered provider names grouped by capability."""
        return {
            "llm": sorted(self._llm),
            "embedding": sorted(self._embedding),
            "rerank": sorted(self._rerank),
        }


def build_default_registry() -> ProviderRegistry:
    """Build a registry pre-populated with all built-in provider adapters."""
    registry = ProviderRegistry()

    # LLM adapters
    registry.register_llm("openai_compat", OpenAICompatibleLLMProvider)
    registry.register_llm("openai", OpenAICompatibleLLMProvider)
    registry.register_llm("anthropic", AnthropicLLMProvider)
    registry.register_llm("gemini", GeminiLLMProvider)
    registry.register_llm("local_fallback", LocalFallbackLLMProvider)

    # Embedding adapters
    registry.register_embedding("openai_compat", OpenAICompatibleEmbeddingProvider)
    registry.register_embedding("openai", OpenAICompatibleEmbeddingProvider)
    registry.register_embedding("gemini", GeminiEmbeddingProvider)
    registry.register_embedding("local_fallback", LocalFallbackEmbeddingProvider)

    # Rerank adapters
    registry.register_rerank("openai_compat", OpenAICompatibleRerankProvider)
    registry.register_rerank("local_fallback", LocalFallbackRerankProvider)

    return registry


default_registry = build_default_registry()


def build_llm_provider(
    settings: Settings,
    *,
    registry: ProviderRegistry = default_registry,
) -> LLMProvider:
    """Instantiate the configured LLM provider (wrapping with fallback if configured)."""
    primary = registry.create_llm(settings.primary_llm_config)
    if settings.fallback_llm_config is not None:
        fallback = registry.create_llm(settings.fallback_llm_config)
        return FallbackLLMProvider(primary=primary, fallback=fallback)
    return primary


def build_embedding_provider(
    settings: Settings,
    *,
    registry: ProviderRegistry = default_registry,
) -> EmbeddingProvider:
    """Instantiate the configured Embedding provider (wrapping with fallback if configured)."""
    primary = registry.create_embedding(settings.primary_embedding_config)
    if settings.fallback_embedding_config is not None:
        fallback = registry.create_embedding(settings.fallback_embedding_config)
        return FallbackEmbeddingProvider(primary=primary, fallback=fallback)
    return primary


def build_rerank_provider(
    settings: Settings,
    *,
    registry: ProviderRegistry = default_registry,
    enable_local_fallback: bool = True,
) -> RerankProvider:
    """Instantiate the configured Rerank provider (wrapping cloud rerankers with local failover)."""
    primary = registry.create_rerank(settings.rerank_config)
    if enable_local_fallback and settings.rerank_config.provider.lower() != "local_fallback":
        fallback = LocalFallbackRerankProvider(
            ProviderEndpointConfig(provider="local_fallback", model="deterministic-lexical-prior")
        )
        return FallbackRerankProvider(primary=primary, fallback=fallback)
    return primary
