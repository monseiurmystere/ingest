"""Native Google Gemini HTTP adapters (LLM + Embeddings, zero vendor SDK lock-in)."""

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
    TokenUsage,
    execute_with_retry,
    raise_for_provider_status,
)

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


def _gemini_headers(config: ProviderEndpointConfig, provider_name: str) -> dict[str, str]:
    """Build Gemini API headers using `x-goog-api-key` rather than query-string credentials."""
    api_key = config.api_key.get_secret_value() if config.api_key else ""
    if not api_key:
        raise ProviderError(
            "Gemini provider requires an API key via environment configuration",
            provider=provider_name,
        )
    return {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }


class GeminiLLMProvider:
    """Adapter for Gemini `models/{model}:generateContent` HTTP endpoint."""

    def __init__(
        self,
        config: ProviderEndpointConfig,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        """Initialize the Gemini LLM adapter with endpoint config and optional HTTP client."""
        self.config = config
        self.provider_name = config.provider or "gemini"
        self.model_name = config.model
        self._base_url = (config.base_url or DEFAULT_GEMINI_BASE_URL).rstrip("/")
        self._client = client

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Translate `LLMRequest` into Gemini `generateContent` format and normalize the reply."""
        system_parts = [m.content for m in request.messages if m.role == "system"]
        # Gemini uses the `model` role name in place of `assistant`.
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in request.messages
            if m.role != "system"
        ]

        generation_config: dict[str, Any] = {"temperature": request.temperature}
        if request.max_tokens is not None:
            generation_config["maxOutputTokens"] = request.max_tokens
        if request.response_schema is not None:
            generation_config["responseMimeType"] = "application/json"
            generation_config["responseSchema"] = request.response_schema
        elif request.response_format_json:
            generation_config["responseMimeType"] = "application/json"

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if request.extra:
            payload.update(request.extra)

        def _call() -> dict[str, Any]:
            """Execute one HTTP POST attempt to Gemini's `generateContent` endpoint."""
            url = f"{self._base_url}/models/{self.model_name}:generateContent"
            headers = _gemini_headers(self.config, self.provider_name)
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
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError(
                f"{self.provider_name} returned no candidates",
                provider=self.provider_name,
            )
        parts = candidates[0].get("content", {}).get("parts") or []
        content = "".join(p.get("text", "") for p in parts)
        usage_raw = data.get("usageMetadata") or {}
        in_tok = int(usage_raw.get("promptTokenCount", 0))
        out_tok = int(usage_raw.get("candidatesTokenCount", 0))
        total_tok = int(usage_raw.get("totalTokenCount", in_tok + out_tok))
        return LLMResponse(
            content=content,
            model=self.model_name,
            provider=self.provider_name,
            usage=TokenUsage(input_tokens=in_tok, output_tokens=out_tok, total_tokens=total_tok),
            raw=data,
        )


class GeminiEmbeddingProvider:
    """Adapter for Gemini `models/{model}:batchEmbedContents` HTTP endpoint."""

    def __init__(
        self,
        config: ProviderEndpointConfig,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        """Initialize the Gemini embedding adapter with endpoint config and optional client."""
        self.config = config
        self.provider_name = config.provider or "gemini"
        self.model_name = config.model
        self.embedding_dim = config.embedding_dim
        self._base_url = (config.base_url or DEFAULT_GEMINI_BASE_URL).rstrip("/")
        self._client = client

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        """Batch-embed `texts` via Gemini's `batchEmbedContents` endpoint."""
        if not texts:
            return EmbeddingResponse(
                vectors=[],
                model=self.model_name,
                provider=self.provider_name,
                dimensions=self.embedding_dim or 0,
            )

        # Gemini batch requests expect each item's `model` field prefixed with `models/`.
        model_ref = (
            self.model_name
            if self.model_name.startswith("models/")
            else f"models/{self.model_name}"
        )
        requests_payload: list[dict[str, Any]] = []
        for text in texts:
            req: dict[str, Any] = {
                "model": model_ref,
                "content": {"parts": [{"text": text}]},
            }
            if self.embedding_dim is not None:
                req["outputDimensionality"] = self.embedding_dim
            requests_payload.append(req)

        payload = {"requests": requests_payload}

        def _call() -> dict[str, Any]:
            """Execute one HTTP POST attempt to Gemini's `batchEmbedContents` endpoint."""
            url = f"{self._base_url}/{model_ref}:batchEmbedContents"
            headers = _gemini_headers(self.config, self.provider_name)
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
        embeddings = data.get("embeddings") or []
        vectors = [[float(v) for v in item.get("values", [])] for item in embeddings]
        dims = len(vectors[0]) if vectors else (self.embedding_dim or 0)
        return EmbeddingResponse(
            vectors=vectors,
            model=self.model_name,
            provider=self.provider_name,
            dimensions=dims,
        )
