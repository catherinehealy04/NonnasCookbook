"""Integration tests — embedding_refresh pipeline (PBT-U2-05b behaviour, PBT-U2-06)."""
from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import pytest_asyncio

from extraction_worker.consumer.inflight_lease import InFlightLeaseManager
from extraction_worker.consumer.job_consumer import EmbeddingConsumer
from extraction_worker.consumer.retry_coordinator import RetryCoordinator
from extraction_worker.pipeline.embedding_client import EmbeddingClient
from extraction_worker.settings import Settings
from extraction_worker.u1_client import U1CallbackClient
from shared_contracts.jobs.embedding_refresh_job import EmbeddingRefreshJob


def _make_job(recipe_id: uuid.UUID) -> str:
    return json.dumps({
        "schema_version": "1.0",
        "job_id": str(uuid.uuid4()),
        "recipe_id": str(recipe_id),
        "correlation_id": str(uuid.uuid4()),
    })


@pytest_asyncio.fixture
async def embedding_db(db_pool):
    recipe_id = uuid.uuid4()
    await db_pool.execute(
        "INSERT INTO recipes (recipe_id, processing_status) VALUES ($1, 'APPROVED')",
        recipe_id,
    )
    # Add title/ingredients/instructions columns if not present
    try:
        await db_pool.execute("ALTER TABLE recipes ADD COLUMN title TEXT")
        await db_pool.execute("ALTER TABLE recipes ADD COLUMN ingredients JSONB")
        await db_pool.execute("ALTER TABLE recipes ADD COLUMN instructions JSONB")
    except Exception:
        pass  # columns may already exist
    await db_pool.execute(
        "UPDATE recipes SET title='Test Recipe', ingredients='[]'::jsonb, instructions='[\"Step 1\"]'::jsonb WHERE recipe_id=$1",
        recipe_id,
    )
    return recipe_id


@pytest.mark.asyncio
async def test_pbt_u2_05b_embedding_refresh_delivers_one_callback(
    embedding_db, redis_client, db_pool
):
    """PBT-U2-05b: every embedding-refresh job produces exactly one /embedding callback."""
    recipe_id = embedding_db
    callbacks: list[dict] = []

    def mock_transport(request):
        callbacks.append({"url": str(request.url)})
        return httpx.Response(200, json={"ok": True})

    from concurrent.futures import ThreadPoolExecutor
    settings = Settings(
        model_mode="stub",
        redis_url="redis://localhost",
        database_url_readonly="x",
        ollama_base_url="http://x",
        u1_internal_base_url="http://u1",
        internal_token="tok",
        embedding_model="nomic-embed-text",
        classifier_version="test",
    )

    u1 = U1CallbackClient.__new__(U1CallbackClient)
    u1._client = httpx.AsyncClient(transport=httpx.MockTransport(mock_transport))

    embed_client = EmbeddingClient.__new__(EmbeddingClient)
    embed_client._model_mode = "stub"

    lease = InFlightLeaseManager(
        redis_client, "embedding_refresh", "embedding_refresh_inflight", "emb_test_lock"
    )
    retry = RetryCoordinator(redis_client, "embedding_refresh_dlq", max_retries=3)
    shutdown = asyncio.Event()

    consumer = EmbeddingConsumer(settings, lease, retry, u1, embed_client, db_pool, shutdown)

    await redis_client.lpush("embedding_refresh", _make_job(recipe_id))
    shutdown.set()
    await consumer.run()

    embedding_callbacks = [c for c in callbacks if "/embedding" in c["url"]]
    assert len(embedding_callbacks) == 1

    inflight_len = await redis_client.llen("embedding_refresh_inflight")
    assert inflight_len == 0
