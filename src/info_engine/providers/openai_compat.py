"""Universal OpenAI-compatible HTTP adapters (LLM, Embeddings, Rerank).

Works out of the box with any provider exposing OpenAI-compatible HTTP endpoints:
OpenAI, Google Gemini's OpenAI-compat endpoint, Azure OpenAI, OpenRouter, LiteLLM
Proxy, Together, Groq, Ollama, vLLM, Jina/Cohere-compatible rerankers, etc.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx

from info_engine.config import ProviderEndpointConfig
from info_engine.providers.base import (
    EmbeddingResponse,
    LLMRequest,
    LLMResponse,
    ProviderError,
    ProviderUnavailableError,
    RerankDocument,
    RerankResponse,
    RerankResult,
    TokenUsage,
    execute_with_retry,
    raise_for_provider_status,
)

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


def _auth_headers(config: ProviderEndpointConfig) -> dict[str, str]:
    """Build JSON request headers, attaching a Bearer token only when an API key is set."""
    headers = {"Content-Type": "application/json"}
    if config.api_key and config.api_key.get_secret_value():
        headers["Authorization"] = f"Bearer {config.api_key.get_secret_value()}"
    return headers


class OpenAICompatibleLLMProvider:
    """Chat-completions adapter compatible with the `/chat/completions` contract."""

    def __init__(
        self,
        config: ProviderEndpointConfig,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        """Initialize the LLM adapter with endpoint config and an optional injected HTTP client."""
        self.config = config
        self.provider_name = config.provider
        self.model_name = config.model
        self._base_url = (config.base_url or DEFAULT_OPENAI_BASE_URL).rstrip("/")
        self._client = client

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Send a normalized chat completion request to `{base_url}/chat/completions`."""
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [msg.model_dump() for msg in request.messages],
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        # Prefer strict JSON Schema structured outputs when a schema is provided.
        if request.response_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "structured_output",
                    "strict": True,
                    "schema": request.response_schema,
                },
            }
        elif request.response_format_json:
            payload["response_format"] = {"type": "json_object"}
        if request.extra:
            payload.update(request.extra)

        def _call() -> dict[str, Any]:
            """Execute one HTTP POST attempt and convert timeouts/errors to `ProviderError`."""
            url = f"{self._base_url}/chat/completions"
            headers = _auth_headers(self.config)
            try:
                if self._client is not None:
                    response = self._client.post(url, json=payload, headers=headers)
                else:
                    with httpx.Client(timeout=self.config.timeout_seconds) as client:
                        response = client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                raise ProviderUnavailableError(
                    f"{self.provider_name} timed out: {exc}", provider=self.provider_name
                ) from exc
            raise_for_provider_status(response, provider=self.provider_name)
            return response.json()

        data = execute_with_retry(_call, max_retries=self.config.max_retries)
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(
                f"{self.provider_name} returned no completion choices",
                provider=self.provider_name,
            )
        content = choices[0].get("message", {}).get("content", "")
        usage_raw = data.get("usage") or {}
        usage = TokenUsage(
            input_tokens=int(usage_raw.get("prompt_tokens", 0)),
            output_tokens=int(usage_raw.get("completion_tokens", 0)),
            total_tokens=int(usage_raw.get("total_tokens", 0)),
        )
        return LLMResponse(
            content=content,
            model=str(data.get("model") or self.model_name),
            provider=self.provider_name,
            usage=usage,
            raw=data,
        )


class OpenAICompatibleEmbeddingProvider:
    """Embeddings adapter compatible with the `/embeddings` HTTP contract."""

    def __init__(
        self,
        config: ProviderEndpointConfig,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        """Initialize the embeddings adapter with endpoint config and optional HTTP client."""
        self.config = config
        self.provider_name = config.provider
        self.model_name = config.model
        self.embedding_dim = config.embedding_dim
        self._base_url = (config.base_url or DEFAULT_OPENAI_BASE_URL).rstrip("/")
        self._client = client

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        """Request dense vector embeddings for `texts` from `{base_url}/embeddings`."""
        if not texts:
            return EmbeddingResponse(
                vectors=[],
                model=self.model_name,
                provider=self.provider_name,
                dimensions=self.embedding_dim or 0,
            )

        payload: dict[str, Any] = {
            "model": self.model_name,
            "input": list(texts),
        }
        if self.embedding_dim is not None:
            payload["dimensions"] = self.embedding_dim

        def _call() -> dict[str, Any]:
            """Execute one HTTP POST attempt to the embeddings endpoint."""
            url = f"{self._base_url}/embeddings"
            headers = _auth_headers(self.config)
            try:
                if self._client is not None:
                    response = self._client.post(url, json=payload, headers=headers)
                else:
                    with httpx.Client(timeout=self.config.timeout_seconds) as client:
                        response = client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                raise ProviderUnavailableError(
                    f"{self.provider_name} timed out: {exc}", provider=self.provider_name
                ) from exc
            raise_for_provider_status(response, provider=self.provider_name)
            return response.json()

        data = execute_with_retry(_call, max_retries=self.config.max_retries)
        # Re-order results by `index` since some providers do not guarantee input order.
        items = sorted(data.get("data") or [], key=lambda item: item.get("index", 0))
        vectors = [[float(v) for v in item["embedding"]] for item in items]
        dims = len(vectors[0]) if vectors else (self.embedding_dim or 0)
        usage_raw = data.get("usage") or {}
        prompt_tokens = int(usage_raw.get("prompt_tokens", 0))
        total_tokens = int(usage_raw.get("total_tokens", prompt_tokens))
        return EmbeddingResponse(
            vectors=vectors,
            model=str(data.get("model") or self.model_name),
            provider=self.provider_name,
            dimensions=dims,
            usage=TokenUsage(input_tokens=prompt_tokens, total_tokens=total_tokens),
        )


class OpenAICompatibleRerankProvider:
    """Rerank adapter compatible with standard `/rerank` HTTP APIs (Cohere/Jina/vLLM/LiteLLM)."""

    def __init__(
        self,
        config: ProviderEndpointConfig,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        """Initialize the reranker adapter, requiring an explicit `base_url`."""
        self.config = config
        self.provider_name = config.provider
        self.model_name = config.model
        if not config.base_url:
            raise ValueError("RERANK_BASE_URL must be configured for openai_compat rerank provider")
        self._base_url = config.base_url.rstrip("/")
        self._client = client

    def rerank(
        self,
        query: str,
        documents: Sequence[RerankDocument],
        *,
        top_n: int | None = None,
    ) -> RerankResponse:
        """Score `documents` against `query` via `{base_url}/rerank` and return sorted results."""
        if not documents:
            return RerankResponse(results=[], model=self.model_name, provider=self.provider_name)

        payload: dict[str, Any] = {
            "model": self.model_name,
            "query": query,
            "documents": [doc.text for doc in documents],
        }
        if top_n is not None:
            payload["top_n"] = top_n

        def _call() -> dict[str, Any]:
            """Execute one HTTP POST attempt to the reranking endpoint."""
            url = f"{self._base_url}/rerank"
            headers = _auth_headers(self.config)
            try:
                if self._client is not None:
                    response = self._client.post(url, json=payload, headers=headers)
                else:
                    with httpx.Client(timeout=self.config.timeout_seconds) as client:
                        response = client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                raise ProviderUnavailableError(
                    f"{self.provider_name} timed out: {exc}", provider=self.provider_name
                ) from exc
            raise_for_provider_status(response, provider=self.provider_name)
            return response.json()

        data = execute_with_retry(_call, max_retries=self.config.max_retries)
        results: list[RerankResult] = []
        for item in data.get("results") or []:
            idx = int(item["index"])
            # Support both `relevance_score` (Cohere/Jina) and `score` (generic) response fields.
            results.append(
                RerankResult(
                    doc_id=documents[idx].doc_id,
                    index=idx,
                    relevance_score=float(item.get("relevance_score", item.get("score", 0.0))),
                )
            )
        results.sort(key=lambda r: r.relevance_score, reverse=True)
        return RerankResponse(
            results=results[:top_n] if top_n is not None else results,
            model=str(data.get("model") or self.model_name),
            provider=self.provider_name,
        )
