"""Deterministic local fallback providers for offline dry-runs, tests, and rerank failover."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Sequence

from info_engine.config import ProviderEndpointConfig
from info_engine.providers.base import (
    EmbeddingResponse,
    LLMRequest,
    LLMResponse,
    RerankDocument,
    RerankResponse,
    RerankResult,
    TokenUsage,
)

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


class LocalFallbackLLMProvider:
    """Deterministic offline LLM stub for dry-run pipeline execution and tests."""

    def __init__(self, config: ProviderEndpointConfig) -> None:
        """Initialize the offline LLM stub with optional custom provider/model labels."""
        self.provider_name = config.provider or "local_fallback"
        self.model_name = config.model or "local-dry-run"

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Return a deterministic text or JSON echo of the latest user message without API calls."""
        last_user = next(
            (m.content for m in reversed(request.messages) if m.role == "user"),
            "",
        )
        if request.response_format_json or request.response_schema is not None:
            content = json.dumps({"dry_run": True, "echo": last_user[:200]})
        else:
            content = f"[dry-run] {last_user[:200]}"
        in_tokens = sum(len(m.content.split()) for m in request.messages)
        out_tokens = len(content.split())
        return LLMResponse(
            content=content,
            model=self.model_name,
            provider=self.provider_name,
            usage=TokenUsage(
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                total_tokens=in_tokens + out_tokens,
            ),
        )


class LocalFallbackEmbeddingProvider:
    """Deterministic hash-based unit-vector embeddings for offline dry-runs and tests."""

    def __init__(self, config: ProviderEndpointConfig) -> None:
        """Initialize the hash embedder with the configured (or default 64) dimensionality."""
        self.provider_name = config.provider or "local_fallback"
        self.model_name = config.model or "local-hash-embed"
        self.embedding_dim = config.embedding_dim or 64

    def _embed_one(self, text: str) -> list[float]:
        """Project tokenized text into an L2-normalized signed-hash feature vector."""
        dim = self.embedding_dim or 64
        vec = [0.0] * dim
        tokens = _TOKEN_RE.findall(text.lower()) or [text.lower()]
        for tok in tokens:
            # Feature hashing trick: map each token deterministically to a bucket and sign.
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        """Compute deterministic hash vectors for a sequence of texts locally."""
        vectors = [self._embed_one(t) for t in texts]
        tokens = sum(len(t.split()) for t in texts)
        return EmbeddingResponse(
            vectors=vectors,
            model=self.model_name,
            provider=self.provider_name,
            dimensions=self.embedding_dim or 64,
            usage=TokenUsage(input_tokens=tokens, total_tokens=tokens),
        )


class LocalFallbackRerankProvider:
    """Deterministic lexical-overlap + prior-score reranker (zero external dependency)."""

    def __init__(self, config: ProviderEndpointConfig) -> None:
        """Initialize the deterministic local reranker."""
        self.provider_name = config.provider or "local_fallback"
        self.model_name = config.model or "deterministic-lexical-prior"

    def rerank(
        self,
        query: str,
        documents: Sequence[RerankDocument],
        *,
        top_n: int | None = None,
    ) -> RerankResponse:
        """Score candidates by blending query-term overlap (60%) with `prior_score` (40%)."""
        query_terms = set(_TOKEN_RE.findall(query.lower()))
        results: list[RerankResult] = []
        for idx, doc in enumerate(documents):
            doc_terms = set(_TOKEN_RE.findall(doc.text.lower()))
            overlap = len(query_terms & doc_terms) / len(query_terms) if query_terms else 0.0
            score = round(0.6 * overlap + 0.4 * float(doc.prior_score), 6)
            results.append(RerankResult(doc_id=doc.doc_id, index=idx, relevance_score=score))
        results.sort(key=lambda r: r.relevance_score, reverse=True)
        return RerankResponse(
            results=results[:top_n] if top_n is not None else results,
            model=self.model_name,
            provider=self.provider_name,
        )
