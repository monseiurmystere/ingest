"""Tests for AI-provider agnostic interfaces, HTTP adapters, retries, failover, and registry."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from info_engine.config import ProviderEndpointConfig, Settings
from info_engine.providers import (
    AnthropicLLMProvider,
    EmbeddingProvider,
    FallbackEmbeddingProvider,
    FallbackLLMProvider,
    FallbackRerankProvider,
    GeminiEmbeddingProvider,
    GeminiLLMProvider,
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LocalFallbackEmbeddingProvider,
    LocalFallbackLLMProvider,
    LocalFallbackRerankProvider,
    OpenAICompatibleEmbeddingProvider,
    OpenAICompatibleLLMProvider,
    OpenAICompatibleRerankProvider,
    ProviderError,
    ProviderRegistry,
    RerankDocument,
    RerankProvider,
    build_embedding_provider,
    build_llm_provider,
    build_rerank_provider,
)


def test_openai_compat_llm_with_retry_on_429() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["response_format"]["type"] == "json_object"
        if calls == 1:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(
            200,
            json={
                "model": "gpt-test",
                "choices": [{"message": {"content": '{"status": "ok"}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    cfg = ProviderEndpointConfig(
        provider="openai_compat",
        model="gpt-test",
        base_url="https://api.example.test/v1",
        api_key=SecretStr("test-key"),
        max_retries=3,
    )
    provider = OpenAICompatibleLLMProvider(cfg, client=client)
    assert isinstance(provider, LLMProvider)

    resp = provider.generate(
        LLMRequest(
            messages=[LLMMessage(role="user", content="Return JSON")],
            response_format_json=True,
        )
    )
    assert calls == 2
    assert resp.content == '{"status": "ok"}'
    assert resp.usage.total_tokens == 15


def test_openai_compat_embeddings_and_rerank() -> None:
    def emb_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/embeddings"
        return httpx.Response(
            200,
            json={
                "model": "embed-test",
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ],
                "usage": {"prompt_tokens": 8, "total_tokens": 8},
            },
        )

    emb_provider = OpenAICompatibleEmbeddingProvider(
        ProviderEndpointConfig(
            provider="openai_compat",
            model="embed-test",
            base_url="https://api.example.test/v1",
            embedding_dim=2,
        ),
        client=httpx.Client(transport=httpx.MockTransport(emb_handler)),
    )
    assert isinstance(emb_provider, EmbeddingProvider)
    emb_resp = emb_provider.embed(["first", "second"])
    assert emb_resp.vectors == [[1.0, 0.0], [0.0, 1.0]]
    assert emb_resp.dimensions == 2

    def rerank_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/rerank"
        return httpx.Response(
            200,
            json={
                "model": "rerank-test",
                "results": [
                    {"index": 1, "relevance_score": 0.95},
                    {"index": 0, "relevance_score": 0.2},
                ],
            },
        )

    rerank_provider = OpenAICompatibleRerankProvider(
        ProviderEndpointConfig(
            provider="openai_compat",
            model="rerank-test",
            base_url="https://api.example.test/v1",
        ),
        client=httpx.Client(transport=httpx.MockTransport(rerank_handler)),
    )
    assert isinstance(rerank_provider, RerankProvider)
    rr_resp = rerank_provider.rerank(
        "refund policy",
        [
            RerankDocument(doc_id="d0", text="unrelated text"),
            RerankDocument(doc_id="d1", text="30-day refund policy"),
        ],
        top_n=1,
    )
    assert len(rr_resp.results) == 1
    assert rr_resp.results[0].doc_id == "d1"


def test_anthropic_llm_adapter() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "ant-key"
        body = json.loads(request.content)
        assert "Be concise." in body["system"]
        assert body["messages"] == [{"role": "user", "content": "Hello"}]
        return httpx.Response(
            200,
            json={
                "model": "claude-test",
                "content": [{"type": "text", "text": "Hi there!"}],
                "usage": {"input_tokens": 12, "output_tokens": 4},
            },
        )

    provider = AnthropicLLMProvider(
        ProviderEndpointConfig(
            provider="anthropic",
            model="claude-test",
            base_url="https://anthropic.example.test",
            api_key=SecretStr("ant-key"),
        ),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    resp = provider.generate(
        LLMRequest(
            messages=[
                LLMMessage(role="system", content="Be concise."),
                LLMMessage(role="user", content="Hello"),
            ]
        )
    )
    assert resp.content == "Hi there!"
    assert resp.usage.total_tokens == 16


def test_gemini_llm_and_embedding_adapters() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "gem-key"
        if request.url.path.endswith(":generateContent"):
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Gemini output"}]}}],
                    "usageMetadata": {
                        "promptTokenCount": 7,
                        "candidatesTokenCount": 3,
                        "totalTokenCount": 10,
                    },
                },
            )
        if request.url.path.endswith(":batchEmbedContents"):
            return httpx.Response(
                200,
                json={"embeddings": [{"values": [0.2, 0.8]}, {"values": [0.9, 0.1]}]},
            )
        raise AssertionError(f"Unexpected path: {request.url.path}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    llm = GeminiLLMProvider(
        ProviderEndpointConfig(
            provider="gemini",
            model="gemini-2.5-flash",
            base_url="https://gemini.example.test/v1beta",
            api_key=SecretStr("gem-key"),
        ),
        client=client,
    )
    llm_resp = llm.generate(LLMRequest(messages=[LLMMessage(role="user", content="Ping")]))
    assert llm_resp.content == "Gemini output"
    assert llm_resp.usage.total_tokens == 10

    emb = GeminiEmbeddingProvider(
        ProviderEndpointConfig(
            provider="gemini",
            model="text-embedding-004",
            base_url="https://gemini.example.test/v1beta",
            api_key=SecretStr("gem-key"),
            embedding_dim=2,
        ),
        client=client,
    )
    emb_resp = emb.embed(["a", "b"])
    assert emb_resp.vectors == [[0.2, 0.8], [0.9, 0.1]]


def test_local_fallback_providers_and_failover_wrappers() -> None:
    class FailingLLM:
        provider_name = "broken_primary"
        model_name = "broken"

        def generate(self, request: LLMRequest) -> LLMResponse:
            raise ProviderError("upstream outage", provider=self.provider_name, status_code=503)

    class FailingEmb:
        provider_name = "broken_emb"
        model_name = "broken"
        embedding_dim = 32

        def embed(self, texts: list[str]) -> object:
            raise ProviderError("upstream outage", provider=self.provider_name, status_code=503)

    class FailingRerank:
        provider_name = "broken_rerank"
        model_name = "broken"

        def rerank(self, query: str, documents: list[RerankDocument], *, top_n: int | None = None):
            raise ProviderError("timeout", provider=self.provider_name)

    llm_fb = FallbackLLMProvider(
        primary=FailingLLM(),
        fallback=LocalFallbackLLMProvider(ProviderEndpointConfig(provider="local_fallback")),
    )
    resp = llm_fb.generate(LLMRequest(messages=[LLMMessage(role="user", content="hello")]))
    assert resp.provider == "local_fallback"
    assert "[dry-run]" in resp.content

    emb_fb = FallbackEmbeddingProvider(
        primary=FailingEmb(),  # type: ignore[arg-type]
        fallback=LocalFallbackEmbeddingProvider(
            ProviderEndpointConfig(provider="local_fallback", embedding_dim=32)
        ),
    )
    emb_resp = emb_fb.embed(["alpha beta", "gamma"])
    assert emb_resp.dimensions == 32
    assert len(emb_resp.vectors) == 2

    rr_fb = FallbackRerankProvider(
        primary=FailingRerank(),  # type: ignore[arg-type]
        fallback=LocalFallbackRerankProvider(ProviderEndpointConfig(provider="local_fallback")),
    )
    rr_resp = rr_fb.rerank(
        "refund policy",
        [
            RerankDocument(doc_id="low", text="database backup schedule", prior_score=0.2),
            RerankDocument(doc_id="high", text="refund policy updated to 30 days", prior_score=0.8),
        ],
    )
    assert rr_resp.results[0].doc_id == "high"


def test_custom_provider_registration_and_env_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = ProviderRegistry()

    class CustomVendorLLM:
        def __init__(self, cfg: ProviderEndpointConfig) -> None:
            self.provider_name = cfg.provider
            self.model_name = cfg.model

        def generate(self, request: LLMRequest) -> LLMResponse:
            return LLMResponse(
                content="custom-ok", model=self.model_name, provider=self.provider_name
            )

    registry.register_llm("my_custom_vendor", CustomVendorLLM)
    registry.register_embedding("local_fallback", LocalFallbackEmbeddingProvider)
    registry.register_rerank("local_fallback", LocalFallbackRerankProvider)

    monkeypatch.setenv("LLM_PROVIDER", "my_custom_vendor")
    monkeypatch.setenv("LLM_MODEL", "custom-v1")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local_fallback")
    monkeypatch.setenv("EMBEDDING_DIM", "16")
    monkeypatch.setenv("RERANK_PROVIDER", "local_fallback")

    settings = Settings(_env_file=None)
    llm = build_llm_provider(settings, registry=registry)
    emb = build_embedding_provider(settings, registry=registry)
    rerank = build_rerank_provider(settings, registry=registry)

    assert (
        llm.generate(LLMRequest(messages=[LLMMessage(role="user", content="x")])).content
        == "custom-ok"
    )
    assert emb.embed(["hello"]).dimensions == 16
    assert rerank.provider_name == "local_fallback"
