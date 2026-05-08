"""JobConsumerLoop — BLMOVE consumer loop for extraction and embedding_refresh queues."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from uuid import UUID

import asyncpg
import structlog

from extraction_worker.consumer.inflight_lease import InFlightLeaseManager
from extraction_worker.consumer.retry_coordinator import (
    JobAttemptState,
    RetryCoordinator,
    RetryExhaustedError,
)
from extraction_worker.pipeline.calibrator import calibrate
from extraction_worker.pipeline.classifier_service import ClassifierService
from extraction_worker.pipeline.embedding_client import EmbeddingClient, EmbeddingFailure
from extraction_worker.pipeline.extraction_client import ExtractionLLMClient, LlmExtractionFailure
from extraction_worker.pipeline.ocr_processor import OcrFailure, OcrProcessor
from extraction_worker.settings import Settings
from extraction_worker.u1_client import U1CallbackClient, U1CallbackError
from shared_contracts.callbacks.embedding_result import EmbeddingResult
from shared_contracts.callbacks.extraction_result import ExtractionResult, PartialExtractedRecipe
from shared_contracts.jobs.embedding_refresh_job import EmbeddingRefreshJob
from shared_contracts.jobs.extraction_job import ExtractionJob
from shared_contracts.value_objects.label_entry import LabelEntry

log = structlog.get_logger(__name__)

_CALIBRATOR_VERSION = "1.0"


def _build_label_entries(dim: dict[str, float]) -> list[LabelEntry]:
    return [LabelEntry(label=k, score=v) for k, v in dim.items()]


def _format_embedding_text(title: str, ingredients: list, instructions: list) -> str:
    """BR-U2-EMBED-02: format recipe text for embedding."""
    parts = [title]
    for ing in ingredients:
        if isinstance(ing, dict):
            q = ing.get("quantity") or ""
            u = ing.get("unit") or ""
            n = ing.get("name", "")
            parts.append(f"{q} {u} {n}".strip() if (q or u) else n)
        else:
            parts.append(str(ing))
    parts.extend(instructions)
    return "\n".join(parts)


class ExtractionConsumer:
    """Handles jobs from the `extraction` queue."""

    def __init__(
        self,
        settings: Settings,
        lease: InFlightLeaseManager,
        retry: RetryCoordinator,
        u1: U1CallbackClient,
        ocr: OcrProcessor,
        llm: ExtractionLLMClient,
        classifier: ClassifierService,
        db_pool: asyncpg.Pool,
        shutdown_event: asyncio.Event,
    ) -> None:
        self._s = settings
        self._lease = lease
        self._retry = retry
        self._u1 = u1
        self._ocr = ocr
        self._llm = llm
        self._classifier = classifier
        self._db = db_pool
        self._shutdown = shutdown_event

    async def run(self) -> None:
        log.info("extraction_consumer_started")
        while not self._shutdown.is_set():
            job_json = await self._lease.dequeue(timeout=2.0)
            if job_json is None:
                continue
            if self._shutdown.is_set():
                await self._lease.requeue(job_json)
                return
            try:
                await self._handle(job_json)
            finally:
                pass  # lease acknowledgement happens inside _handle

    async def _handle(self, job_json: str) -> None:
        state = JobAttemptState()
        started_at = time.monotonic()
        job: ExtractionJob | None = None
        stage_durations: dict[str, float] = {}

        try:
            job = ExtractionJob.model_validate_json(job_json)
        except Exception as exc:
            # BR-U2-JOB-05: malformed payload → immediate DLQ, no retry
            await self._lease.acknowledge(job_json)
            await self._retry._redis.lpush(
                self._retry._dlq_key,
                __import__("json").dumps({
                    "error_type": "MALFORMED_PAYLOAD",
                    "error_message": str(exc),
                    "raw": job_json[:500],
                }),
            )
            log.error("malformed_job_payload", exc=str(exc))
            return

        structlog.contextvars.bind_contextvars(
            recipe_id=str(job.recipe_id), job_id=str(job.job_id)
        )

        while True:
            try:
                result = await self._run_pipeline(job, stage_durations)
                await self._lease.acknowledge(job_json)
                elapsed = time.monotonic() - started_at
                if elapsed > 60:
                    log.warning(
                        "job_latency_exceeded",
                        elapsed_seconds=elapsed,
                        recipe_id=str(job.recipe_id),
                    )
                log.info(
                    "job_complete",
                    pipeline_stage_durations=stage_durations,
                    total_elapsed_seconds=elapsed,
                    outcome="success",
                )
                return
            except RetryExhaustedError:
                await self._lease.acknowledge(job_json)
                return
            except (OcrFailure, LlmExtractionFailure, Exception) as exc:
                error_type = _error_type(exc)
                try:
                    await self._retry.handle_failure(
                        state, job_json, error_type, exc,
                        recipe_id=job.recipe_id, job_id=job.job_id,
                    )
                except RetryExhaustedError:
                    # DLQ already pushed; now notify U1
                    try:
                        await self._u1.post_failure(
                            job.recipe_id, job.job_id, error_type, str(exc)
                        )
                    except Exception:
                        log.critical("failure_callback_also_failed")
                    await self._lease.acknowledge(job_json)
                    return
                # else: slept, loop again

    async def _run_pipeline(
        self, job: ExtractionJob, stage_durations: dict
    ) -> ExtractionResult:
        # BR-U2-JOB-03: notify U1 that job is starting
        t0 = time.monotonic()
        await self._u1.post_start(job.recipe_id, job.job_id)
        stage_durations["start_callback"] = time.monotonic() - t0

        # BR-U2-JOB-04: validate recipe status
        t0 = time.monotonic()
        status = await self._db.fetchval(
            "SELECT processing_status FROM recipes WHERE recipe_id = $1", job.recipe_id
        )
        stage_durations["db_status_check"] = time.monotonic() - t0
        if status != "IN_PROGRESS":
            log.warning("job_status_mismatch_dropped", status=status)
            raise _StatusMismatch()

        # Load scan metadata
        scan_rows = await self._db.fetch(
            "SELECT scan_id, storage_path, mime_type FROM recipe_scans WHERE scan_id = ANY($1::uuid[])",
            [str(p) for p in job.scan_paths],
        )
        if not scan_rows:
            raise OcrFailure("No scan rows found for job")
        scan = scan_rows[0]
        scan_path = Path(self._s.storage_root) / scan["storage_path"]
        mime_type = scan["mime_type"]

        # OCR
        t0 = time.monotonic()
        ocr_result = await self._ocr.process(scan_path, mime_type)
        stage_durations["ocr"] = time.monotonic() - t0

        # LLM extraction
        t0 = time.monotonic()
        extracted = await self._llm.extract(ocr_result.text)
        stage_durations["llm_extraction"] = time.monotonic() - t0

        # Classification
        recipe_text = f"{extracted.title}\n" + "\n".join(
            i.get("name", "") if isinstance(i, dict) else str(i)
            for i in extracted.ingredients
        ) + "\n" + "\n".join(extracted.instructions)
        t0 = time.monotonic()
        categories = await self._classifier.classify(recipe_text)
        stage_durations["classification"] = time.monotonic() - t0

        # Calibration
        _, sc_confidence = calibrate(
            ocr_overall_confidence=ocr_result.overall_confidence,
            field_confidences=extracted.field_confidences,
            category_overall_confidence=categories.overall_confidence,
            auto_accept_threshold=self._s.auto_accept_threshold,
            calibrator_version=_CALIBRATOR_VERSION,
        )

        # Build shared_contracts payload
        sc_extracted = PartialExtractedRecipe(
            title=extracted.title,
            ingredients=None,  # TODO: map to Ingredient VOs in full impl
            instructions=extracted.instructions[:100] if extracted.instructions else None,
            cuisine=_build_label_entries(categories.cuisines),
            course=_build_label_entries(categories.meal_types),
            dietary=_build_label_entries(categories.dietary_labels),
            servings=extracted.servings,
            cook_time_minutes=extracted.cook_time_minutes,
            prep_time_minutes=extracted.prep_time_minutes,
        )

        from datetime import datetime, timezone
        import uuid

        result = ExtractionResult(
            schema_version="1.0",
            job_id=job.job_id,
            idempotency_key=uuid.uuid4(),
            recipe_id=job.recipe_id,
            extracted=sc_extracted,
            confidence=sc_confidence,
            classifier_version=self._s.classifier_version,
            extraction_llm_version="ollama",
            completed_at=datetime.now(timezone.utc),
            duration_ms=int((time.monotonic() - stage_durations.get("start_callback", 0)) * 1000),
            correlation_id=job.correlation_id,
        )

        # Deliver result to U1
        t0 = time.monotonic()
        await self._u1.post_extraction_result(job.recipe_id, result)
        stage_durations["result_callback"] = time.monotonic() - t0

        return result


class EmbeddingConsumer:
    """Handles jobs from the `embedding_refresh` queue (post-approval, BR-U2-EMBED-01)."""

    def __init__(
        self,
        settings: Settings,
        lease: InFlightLeaseManager,
        retry: RetryCoordinator,
        u1: U1CallbackClient,
        embed_client: EmbeddingClient,
        db_pool: asyncpg.Pool,
        shutdown_event: asyncio.Event,
    ) -> None:
        self._s = settings
        self._lease = lease
        self._retry = retry
        self._u1 = u1
        self._embed = embed_client
        self._db = db_pool
        self._shutdown = shutdown_event

    async def run(self) -> None:
        log.info("embedding_consumer_started")
        while not self._shutdown.is_set():
            job_json = await self._lease.dequeue(timeout=2.0)
            if job_json is None:
                continue
            if self._shutdown.is_set():
                await self._lease.requeue(job_json)
                return
            await self._handle(job_json)

    async def _handle(self, job_json: str) -> None:
        state = JobAttemptState()
        job: EmbeddingRefreshJob | None = None

        try:
            job = EmbeddingRefreshJob.model_validate_json(job_json)
        except Exception as exc:
            await self._lease.acknowledge(job_json)
            log.error("malformed_embedding_job", exc=str(exc))
            return

        structlog.contextvars.bind_contextvars(
            recipe_id=str(job.recipe_id), job_id=str(job.job_id)
        )

        while True:
            try:
                await self._run_embedding(job)
                await self._lease.acknowledge(job_json)
                return
            except RetryExhaustedError:
                await self._lease.acknowledge(job_json)
                return
            except EmbeddingFailure as exc:
                try:
                    await self._retry.handle_failure(
                        state, job_json, "EMBEDDING_FAILURE", exc,
                        recipe_id=job.recipe_id, job_id=job.job_id,
                    )
                except RetryExhaustedError:
                    try:
                        await self._u1.post_failure(
                            job.recipe_id, job.job_id, "EMBEDDING_FAILURE", str(exc)
                        )
                    except Exception:
                        log.critical("embedding_failure_callback_also_failed")
                    await self._lease.acknowledge(job_json)
                    return

    async def _run_embedding(self, job: EmbeddingRefreshJob) -> None:
        # BR-U2-EMBED-01a: read approved recipe text from Postgres
        row = await self._db.fetchrow(
            "SELECT title, ingredients, instructions FROM recipes WHERE recipe_id = $1",
            job.recipe_id,
        )
        if not row:
            raise EmbeddingFailure(f"Recipe {job.recipe_id} not found")

        import json as _json
        ingredients = _json.loads(row["ingredients"]) if isinstance(row["ingredients"], str) else (row["ingredients"] or [])
        instructions = _json.loads(row["instructions"]) if isinstance(row["instructions"], str) else (row["instructions"] or [])
        text = _format_embedding_text(row["title"] or "", ingredients, instructions)

        vector = await self._embed.embed(text)

        import uuid
        result = EmbeddingResult(
            schema_version="1.0",
            job_id=job.job_id,
            recipe_id=job.recipe_id,
            embedding=vector,
            model_version=self._s.embedding_model,
            correlation_id=job.correlation_id,
        )
        await self._u1.post_embedding(job.recipe_id, result)


class _StatusMismatch(Exception):
    """Internal: recipe status was not IN_PROGRESS after /start — drop job silently."""


def _error_type(exc: Exception) -> str:
    from extraction_worker.pipeline.ocr_processor import OcrFailure, OcrTimeoutError
    from extraction_worker.pipeline.extraction_client import LlmExtractionFailure
    from extraction_worker.pipeline.embedding_client import EmbeddingFailure, EmbeddingDimensionError
    from extraction_worker.u1_client import U1CallbackError

    if isinstance(exc, (OcrFailure, OcrTimeoutError)):
        return "OCR_FAILURE"
    if isinstance(exc, LlmExtractionFailure):
        return "LLM_FAILURE"
    if isinstance(exc, (EmbeddingFailure, EmbeddingDimensionError)):
        return "EMBEDDING_FAILURE"
    if isinstance(exc, U1CallbackError):
        return "CALLBACK_FAILURE"
    return "UNKNOWN"
