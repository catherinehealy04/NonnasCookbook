"""ExtractionLLMClient — Ollama JSON-mode extraction + Pydantic validation (BR-U2-EXTRACT-01..05)."""
from __future__ import annotations

from pathlib import Path

import httpx
import structlog
from pydantic import ValidationError

from extraction_worker.circuit_breaker import CircuitOpenError, OllamaCircuitBreaker
from shared_contracts.value_objects.ingredient import Ingredient

log = structlog.get_logger(__name__)

_MAX_LLM_RETRIES = 3

_STUB_EXTRACTED = {
    "title": "Nonna's Tomato Sauce",
    "ingredients": [
        {"name": "San Marzano tomatoes", "quantity": "2", "unit": "cans"},
        {"name": "onion", "quantity": "1", "unit": None},
        {"name": "butter", "quantity": "4", "unit": "tbsp"},
    ],
    "instructions": [
        "Combine tomatoes, halved onion, and butter in a pot.",
        "Simmer for 45 minutes. Remove onion before serving.",
    ],
    "servings": 4,
    "prep_time_minutes": 5,
    "cook_time_minutes": 45,
    "notes": None,
    "source_attribution": None,
    "tags": ["italian", "sauce"],
    "field_confidences": {"title": 0.97, "ingredients": 0.91, "instructions": 0.88},
}


class LlmExtractionFailure(Exception):
    pass


class ExtractedRecipeResult:
    """Worker-internal extraction result (mirrors U0 shape for clarity)."""

    def __init__(self, raw: dict) -> None:
        self.title: str = raw.get("title", "")
        self.ingredients: list[dict] = raw.get("ingredients", [])
        self.instructions: list[str] = raw.get("instructions", [])
        self.servings: int | None = raw.get("servings")
        self.prep_time_minutes: int | None = raw.get("prep_time_minutes")
        self.cook_time_minutes: int | None = raw.get("cook_time_minutes")
        self.notes: str | None = raw.get("notes")
        self.source_attribution: str | None = raw.get("source_attribution")
        self.tags: list[str] = raw.get("tags", [])
        self.field_confidences: dict[str, float] = raw.get("field_confidences", {})

    def validate(self) -> None:
        """BR-U2-EXTRACT-03: title, ingredients (min 1), instructions (min 1) required."""
        if not self.title:
            raise ValueError("title is required")
        if not self.ingredients:
            raise ValueError("ingredients must have at least 1 item")
        if not self.instructions:
            raise ValueError("instructions must have at least 1 item")

    def fill_default_confidences(self) -> None:
        """BR-U2-EXTRACT-04: default absent field confidences to 0.5/0.0."""
        required = ("title", "ingredients", "instructions")
        for f in required:
            if f not in self.field_confidences:
                self.field_confidences[f] = 0.5


class ExtractionLLMClient:
    def __init__(
        self,
        ollama_base_url: str,
        llm_timeout_seconds: float,
        circuit_breaker: OllamaCircuitBreaker,
        model_mode: str,
        prompt_path: Path,
    ) -> None:
        self._base_url = ollama_base_url
        self._timeout = llm_timeout_seconds
        self._cb = circuit_breaker
        self._model_mode = model_mode
        self._prompt_template = prompt_path.read_text(encoding="utf-8")
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(llm_timeout_seconds))

    async def aclose(self) -> None:
        await self._client.aclose()

    async def extract(self, ocr_text: str) -> ExtractedRecipeResult:
        if self._model_mode == "stub":
            result = ExtractedRecipeResult(_STUB_EXTRACTED)
            result.fill_default_confidences()
            return result

        prompt = self._prompt_template.replace("{{OCR_TEXT}}", ocr_text)

        for attempt in range(_MAX_LLM_RETRIES):
            if not await self._cb.allow_request():
                raise CircuitOpenError("Ollama extraction circuit is OPEN")
            try:
                resp = await self._client.post(
                    f"{self._base_url}/api/generate",
                    json={"model": "llama3", "prompt": prompt, "format": "json", "stream": False},
                )
                resp.raise_for_status()
                raw = resp.json().get("response", "{}")
                import json as _json
                data = _json.loads(raw) if isinstance(raw, str) else raw
                result = ExtractedRecipeResult(data)
                result.validate()
                result.fill_default_confidences()
                await self._cb.record_success()
                return result
            except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
                await self._cb.record_failure()
                log.warning("llm_extraction_attempt_failed", attempt=attempt + 1, exc=str(exc))
                if attempt == _MAX_LLM_RETRIES - 1:
                    raise LlmExtractionFailure("LLM failed after retries") from exc
            except (ValueError, KeyError, Exception) as exc:
                log.warning("llm_response_validation_failed", attempt=attempt + 1, exc=str(exc))
                if attempt == _MAX_LLM_RETRIES - 1:
                    raise LlmExtractionFailure("LLM response invalid after retries") from exc

        raise LlmExtractionFailure("Unreachable")
