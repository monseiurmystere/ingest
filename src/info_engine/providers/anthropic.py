"""Native Anthropic Messages API adapter (pure HTTP, zero vendor SDK lock-in)."""

from __future__ import annotations

import json
from typing import Any

import httpx

from info_engine.config import ProviderEndpointConfig
from info_engine.providers.base import (
    LLMRequest,
    LLMResponse,
    ProviderError,
    ProviderUnavailableError,
    TokenUsage,
    execute_with_retry,
    raise_for_provider_status,
)

DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com"
ANTHROPIC_API_VERSION = "2023-06-01"


class AnthropicLLMProvider:
    """Adapter for Anthropic's `/v1/messages` HTTP endpoint."""

    def __init__(
        self,
        config: ProviderEndpointConfig,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        """Initialize the Anthropic adapter with endpoint config and optional HTTP client."""
        self.config = config
        self.provider_name = config.provider or "anthropic"
        self.model_name = config.model
        self._base_url = (config.base_url or DEFAULT_ANTHROPIC_BASE_URL).rstrip("/")
        self._client = client

    def _headers(self) -> dict[str, str]:
        """Build Anthropic authentication and API-version headers, failing fast if key is absent."""
        api_key = self.config.api_key.get_secret_value() if self.config.api_key else ""
        if not api_key:
            raise ProviderError(
                "Anthropic provider requires an API key via environment configuration",
                provider=self.provider_name,
            )
        return {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
        }

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Send a normalized chat completion request to Anthropic's `/v1/messages` endpoint."""
        # Anthropic accepts system prompts in a dedicated top-level `system` field.
        system_parts = [m.content for m in request.messages if m.role == "system"]
        chat_messages = [
            {"role": m.role, "content": m.content} for m in request.messages if m.role != "system"
        ]
        if request.response_schema is not None:
            system_parts.append(
                "Respond ONLY with valid JSON conforming to this JSON Schema:\n"
                + json.dumps(request.response_schema)
            )
        elif request.response_format_json:
            system_parts.append("Respond ONLY with valid JSON.")

        payload: dict[str, Any] = {
            "model": self.model_name,
            "max_tokens": request.max_tokens or 4096,
            "temperature": request.temperature,
            "messages": chat_messages,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if request.extra:
            payload.update(request.extra)

        def _call() -> dict[str, Any]:
            """Execute one HTTP POST attempt against Anthropic's Messages API."""
            url = f"{self._base_url}/v1/messages"
            headers = self._headers()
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
        blocks = data.get("content") or []
        text_parts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
        usage_raw = data.get("usage") or {}
        in_tok = int(usage_raw.get("input_tokens", 0))
        out_tok = int(usage_raw.get("output_tokens", 0))
        return LLMResponse(
            content="".join(text_parts),
            model=str(data.get("model") or self.model_name),
            provider=self.provider_name,
            usage=TokenUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=in_tok + out_tok,
            ),
            raw=data,
        )
