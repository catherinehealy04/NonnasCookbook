"""Integration tests — extraction pipeline stub mode (PBT-U2-01, PBT-U2-05, PBT-U2-06).

Uses real Redis + Postgres via testcontainers; U1 callbacks mocked with httpx.MockTransport.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import pytest_asyncio

from extraction_worker.consumer.inflight_lease import InFlightLeaseManager
from extraction_worker.consumer.job_consumer import ExtractionConsumer
from extraction_worker.consumer.retry_coordinator import RetryCoordinator
from extraction_worker.pipeline.classifier_service import ClassifierService
from extraction_worker.pipeline.extraction_client import ExtractionLLMClient
from extraction_worker.pipeline.ocr_processor import OcrProcessor
from extraction_worker.settings import Settings
from extraction_worker.u1_client import U1CallbackClient
from shared_contracts.jobs.extraction_job import ExtractionJob


def _make_settings(**kwargs) -> Settings:
    defaults = dict(
        model_mode="stub",
        redis_url="redis://localhost",
        database_url_readonly="postgresql://x",
        ollama_base_url="http://ollama:11434",
        u1_internal_base_url="http://u1:8001",
        internal_token="test-token",
        storage_root=Path("/tmp"),
        embedding_model="nomic-embed-text",
        classifier_version="test",
    )
    defaults.update(kwargs)
    return Settings(**defaults)


@pytest.fixture
def scan_file(tmp_path) -> Path:
    p = tmp_path / "test_scan.jpg"
    p.write_bytes(b"fake image bytes")
    return p


@pytest_asyncio.fixture
async def populated_db(db_pool, scan_file):
    recipe_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    await db_pool.execute(
        "INSERT INTO recipes (recipe_id, processing_status) VALUES ($1, $2)",
        recipe_id, "PENDING",
    )
    await db_pool.execute(
        "INSERT INTO recipe_scans (scan_id, recipe_id, storage_path, mime_type) VALUES ($1, $2, $3, $4)",
        scan_id, recipe_id, str(scan_file), "image/jpeg",
    )
    return recipe_id, scan_id


@pytest_asyncio.fixture
async def components(redis_client, db_pool, scan_file):
    from concurrent.futures import ThreadPoolExecutor
    settings = _make_settings(storage_root=scan_file.parent)
    executor = ThreadPoolExecutor(max_workers=1)

    callbacks_received: list[dict] = []

    def _mock_transport(request):
        callbacks_received.append({
            "method": request.method,
            "url": str(request.url),
            "body": request.content.decode(),
        })
        return httpx.Response(200, json={"ok": True})

    u1 = U1CallbackClient.__new__(U1CallbackClient)
    u1._client = httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport))

    ocr = OcrProcessor(executor, "stub", 10, 60.0)
    llm = ExtractionLLMClient.__new__(ExtractionLLMClient)
    llm._model_mode = "stub"
    llm._prompt_template = ""

    classifier = ClassifierService(executor, "stub", "test", "/tmp", 0.5)
    classifier.load()

    lease = InFlightLeaseManager(redis_client, "extraction", "extraction_inflight", "test_recovery_lock")
    retry = RetryCoordinator(redis_client, "extraction_dlq", max_retries=3)
    shutdown = asyncio.Event()

    consumer = ExtractionConsumer(
        settings, lease, retry, u1, ocr, llm, classifier, db_pool, shutdown
    )

    return consumer, redis_client, callbacks_received, shutdown


@pytest.mark.asyncio
async def test_pbt_u2_05_stub_extraction_delivers_exactly_one_result(
    components, populated_db, redis_client
):
    """PBT-U2-05: every extraction job produces exactly one /extraction-result callback."""
    consumer, redis, callbacks, shutdown = components
    recipe_id, scan_id = populated_db

    # Set recipe to PENDING (start callback will need to update status)
    # For the test we pre-set it to IN_PROGRESS so the status check passes
    from tests.integration.conftest import *  # noqa: F401, F403
    import asyncpg  # type: ignore
    # Update status to make BR-U2-JOB-04 pass
    await redis.lpush(
        "extraction",
        json.dumps({
            "schema_version": "1.0",
            "job_id": str(uuid.uuid4()),
            "idempotency_key": str(uuid.uuid4()),
            "recipe_id": str(recipe_id),
            "scan_paths": [str(scan_id)],
            "requested_by_user_id": str(uuid.uuid4()),
            "requested_at": "2026-01-01T00:00:00Z",
            "attempt": 1,
            "correlation_id": str(uuid.uuid4()),
        }),
    )

    # Pre-set status so BR-U2-JOB-04 check passes (normally /start does this)
    # In full integration U1 would update status; here we mock that
    # by patching the post_start callback and pre-setting status
    with patch.object(consumer._u1, "post_start", new_callable=AsyncMock) as mock_start:
        async def set_in_progress(*args, **kwargs):
            await redis.lpush("__noop__", "1")  # no-op side-effect
            # Simulate U1 updating the recipe status
            await consumer._db.execute(
                "UPDATE recipes SET processing_status = 'IN_PROGRESS' WHERE recipe_id = $1",
                recipe_id,
            )

        mock_start.side_effect = set_in_progress
        shutdown.set()  # stop after first job
        await consumer.run()

    extraction_callbacks = [
        c for c in callbacks if "/extraction-result" in c["url"]
    ]
    failure_callbacks = [c for c in callbacks if "/failure" in c["url"]]
    assert len(extraction_callbacks) == 1, "Expected exactly one /extraction-result callback"
    assert len(failure_callbacks) == 0, "Expected no /failure callbacks"


@pytest.mark.asyncio
async def test_inflight_cleared_after_success(components, populated_db, redis_client):
    """After successful processing, extraction_inflight must be empty."""
    consumer, redis, callbacks, shutdown = components
    recipe_id, scan_id = populated_db

    await redis_client.lpush(
        "extraction",
        json.dumps({
            "schema_version": "1.0",
            "job_id": str(uuid.uuid4()),
            "idempotency_key": str(uuid.uuid4()),
            "recipe_id": str(recipe_id),
            "scan_paths": [str(scan_id)],
            "requested_by_user_id": str(uuid.uuid4()),
            "requested_at": "2026-01-01T00:00:00Z",
            "attempt": 1,
            "correlation_id": str(uuid.uuid4()),
        }),
    )

    with patch.object(consumer._u1, "post_start", new_callable=AsyncMock) as mock_start:
        async def set_in_progress(*args, **kwargs):
            await consumer._db.execute(
                "UPDATE recipes SET processing_status = 'IN_PROGRESS' WHERE recipe_id = $1",
                recipe_id,
            )
        mock_start.side_effect = set_in_progress
        shutdown.set()
        await consumer.run()

    inflight_len = await redis_client.llen("extraction_inflight")
    assert inflight_len == 0
