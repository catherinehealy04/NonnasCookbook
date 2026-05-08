"""U1CallbackClient — authenticated httpx wrapper for /internal/* callbacks."""
from __future__ import annotations

from uuid import UUID

import httpx
import structlog

from shared_contracts.callbacks.embedding_result import EmbeddingResult
from shared_contracts.callbacks.extraction_result import ExtractionResult

log = structlog.get_logger(__name__)

_CALLBACK_TIMEOUT = httpx.Timeout(10.0)


class U1CallbackError(Exception):
    def __init__(self, status_code: int, body: str) -> None:
        super().__init__(f"U1 callback failed: HTTP {status_code} — {body}")
        self.status_code = status_code


class U1CallbackClient:
    def __init__(self, base_url: str, internal_token: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-Internal-Token": internal_token},
            timeout=_CALLBACK_TIMEOUT,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def post_start(self, recipe_id: UUID, job_id: UUID) -> None:
        payload = {"job_id": str(job_id), "schema_version": "1.0"}
        await self._post(f"/internal/recipes/{recipe_id}/start", payload)
        log.info("u1_callback_start_sent", recipe_id=str(recipe_id))

    async def post_extraction_result(
        self, recipe_id: UUID, result: ExtractionResult
    ) -> None:
        await self._post(
            f"/internal/recipes/{recipe_id}/extraction-result",
            result.model_dump(mode="json"),
        )
        log.info("u1_callback_extraction_result_sent", recipe_id=str(recipe_id))

    async def post_embedding(self, recipe_id: UUID, result: EmbeddingResult) -> None:
        await self._post(
            f"/internal/recipes/{recipe_id}/embedding",
            result.model_dump(mode="json"),
        )
        log.info("u1_callback_embedding_sent", recipe_id=str(recipe_id))

    async def post_failure(
        self, recipe_id: UUID, job_id: UUID, error_type: str, error_message: str
    ) -> None:
        payload = {
            "job_id": str(job_id),
            "error_type": error_type,
            "error_message": error_message,
            "schema_version": "1.0",
        }
        await self._post(f"/internal/recipes/{recipe_id}/failure", payload)
        log.info(
            "u1_callback_failure_sent",
            recipe_id=str(recipe_id),
            error_type=error_type,
        )

    async def _post(self, path: str, payload: dict) -> None:
        try:
            resp = await self._client.post(path, json=payload)
        except httpx.RequestError as exc:
            raise U1CallbackError(0, str(exc)) from exc
        if not resp.is_success:
            raise U1CallbackError(resp.status_code, resp.text)
