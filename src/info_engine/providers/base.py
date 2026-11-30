"""AI-provider agnostic interfaces, DTOs, and retry primitives."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Literal, Protocol, TypeVar, runtime_checkable

import httpx
from pydantic import BaseModel, Field
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

T = TypeVar("T")


class ProviderError(RuntimeError):
    """Base error raised by AI provider adapters."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        status_code: int | None = None,
    ) -> None:
        """Store error details alongside provider name and optional HTTP status code."""
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class ProviderRateLimitError(ProviderError):
    """Raised on HTTP 429 or upstream throttling."""


class ProviderUnavailableError(ProviderError):
    """Raised on transient HTTP 5xx, timeout, or transport errors."""


class TokenUsage(BaseModel):
    """Normalized token accounting across all providers."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class LLMMessage(BaseModel):
    """Normalized chat message."""

    role: Literal["system", "user", "assistant"]
    content: str


class LLMRequest(BaseModel):
    """Provider-agnostic completion request."""

    messages: list[LLMMessage]
    temperature: float = 0.0
    max_tokens: int | None = None
    response_schema: dict[str, Any] | None = None
    response_format_json: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    """Provider-agnostic completion response."""

    content: str
    model: str
    provider: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    raw: dict[str, Any] = Field(default_factory=dict)


class EmbeddingResponse(BaseModel):
    """Provider-agnostic batch embedding response."""

    vectors: list[list[float]]
    model: str
    provider: str
    dimensions: int
    usage: TokenUsage = Field(default_factory=TokenUsage)


class RerankDocument(BaseModel):
    """Candidate document passed to a reranker."""

    doc_id: str
    text: str
    prior_score: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class RerankResult(BaseModel):
    """Scored candidate returned by a reranker."""

    doc_id: str
    index: int
    relevance_score: float


class RerankResponse(BaseModel):
    """Provider-agnostic reranking response."""

    results: list[RerankResult]
    model: str
    provider: str


@runtime_checkable
class LLMProvider(Protocol):
    """Abstract contract for any cloud or local LLM backend."""

    provider_name: str
    model_name: str

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a chat/structured completion request and return a normalized response."""
        ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Abstract contract for any cloud or local embedding backend."""

    provider_name: str
    model_name: str
    embedding_dim: int | None

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        """Compute dense vector embeddings for a batch of input texts."""
        ...


@runtime_checkable
class RerankProvider(Protocol):
    """Abstract contract for any cloud or local reranking backend."""

    provider_name: str
    model_name: str

    def rerank(
        self,
        query: str,
        documents: Sequence[RerankDocument],
        *,
        top_n: int | None = None,
    ) -> RerankResponse:
        """Score and sort candidate documents by relevance to `query`."""
        ...


def execute_with_retry(fn: Callable[[], T], *, max_retries: int = 3) -> T:
    """Retry transient provider failures (429/5xx/transport) with bounded exponential backoff."""
    attempts = max(1, max_retries)
    retrying = Retrying(
        stop=stop_after_attempt(attempts),
        wait=wait_exponential(multiplier=0.25, min=0.25, max=8.0),
        retry=retry_if_exception_type(
            (ProviderRateLimitError, ProviderUnavailableError, httpx.TransportError)
        ),
        reraise=True,
    )
    for attempt in retrying:
        with attempt:
            return fn()
    raise AssertionError("Unreachable retry loop termination")


def raise_for_provider_status(response: httpx.Response, *, provider: str) -> None:
    """Translate non-2xx HTTP responses into typed `ProviderError` subclasses."""
    if response.is_success:
        return
    status = response.status_code
    # Truncate response body to prevent huge HTML error pages from flooding logs.
    snippet = response.text[:300]
    if status == 429:
        raise ProviderRateLimitError(
            f"{provider} rate limited (HTTP 429): {snippet}",
            provider=provider,
            status_code=status,
        )
    if status >= 500:
        raise ProviderUnavailableError(
            f"{provider} server error (HTTP {status}): {snippet}",
            provider=provider,
            status_code=status,
        )
    raise ProviderError(
        f"{provider} request failed (HTTP {status}): {snippet}",
        provider=provider,
        status_code=status,
    )
