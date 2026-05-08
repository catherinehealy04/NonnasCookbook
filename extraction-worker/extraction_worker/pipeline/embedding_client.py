"""EmbeddingClient — Ollama embedding model, 768-dim validation (BR-U2-EMBED-01..04).

Used exclusively by the embedding_refresh pipeline (post-approval).
NOT called during extraction — embedding is deferred until after admin review.
"""
from __future__ import annotations

import math

import httpx
import structlog

from extraction_worker.circuit_breaker import CircuitOpenError, OllamaCircuitBreaker

log = structlog.get_logger(__name__)

EMBEDDING_DIM = 768


class EmbeddingDimensionError(Exception):
    pass


class EmbeddingFailure(Exception):
    pass


def _unit_vector_stub() -> list[float]:
    """BR-U2-STUB-02: unit vector of length 768."""
    val = 1.0 / math.sqrt(EMBEDDING_DIM)
    return [val] * EMBEDDING_DIM


class EmbeddingClient:
    def __init__(
        self,
        ollama_base_url: str,
        embedding_model: str,
        embed_timeout_seconds: float,
        circuit_breaker: OllamaCircuitBreaker,
        model_mode: str,
    ) -> None:
        self._base_url = ollama_base_url
        self._model = embedding_model
        self._cb = circuit_breaker
        self._model_mode = model_mode
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(embed_timeout_seconds))

    async def aclose(self) -> None:
        await self._client.aclose()

    async def embed(self, text: str) -> list[float]:
        """Generate embedding for approved recipe text.

        Returns a list of exactly 768 floats (BR-U2-EMBED-03).
        Raises EmbeddingDimensionError if model returns wrong dimension.
        """
        if self._model_mode == "stub":
            return _unit_vector_stub()

        if not await self._cb.allow_request():
            raise CircuitOpenError("Ollama embedding circuit is OPEN")

        try:
            resp = await self._client.post(
                f"{self._base_url}/api/embeddings",
                json={"model": self._model, "prompt": text},
            )
            resp.raise_for_status()
            vector = resp.json()["embedding"]
        except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            await self._cb.record_failure()
            raise EmbeddingFailure(str(exc)) from exc

        if len(vector) != EMBEDDING_DIM:
            await self._cb.record_failure()
            raise EmbeddingDimensionError(
                f"Expected {EMBEDDING_DIM} dimensions, got {len(vector)}"
            )

        await self._cb.record_success()
        return vector
