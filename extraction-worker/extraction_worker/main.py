"""Entry point — startup, signal handlers, health server, consumer loops."""
from __future__ import annotations

import asyncio
import signal
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import asyncpg
import structlog
from redis.asyncio import Redis

from extraction_worker.circuit_breaker import OllamaCircuitBreaker
from extraction_worker.consumer.inflight_lease import InFlightLeaseManager
from extraction_worker.consumer.job_consumer import EmbeddingConsumer, ExtractionConsumer
from extraction_worker.consumer.retry_coordinator import RetryCoordinator
from extraction_worker.health_server import HealthServer
from extraction_worker.logging_config import configure_logging
from extraction_worker.pipeline.classifier_service import ClassifierService
from extraction_worker.pipeline.embedding_client import EmbeddingClient
from extraction_worker.pipeline.extraction_client import ExtractionLLMClient
from extraction_worker.pipeline.ocr_processor import OcrProcessor
from extraction_worker.settings import get_settings
from extraction_worker.u1_client import U1CallbackClient

log = structlog.get_logger(__name__)


def _register_signal_handlers(loop: asyncio.AbstractEventLoop, event: asyncio.Event) -> None:
    try:
        loop.add_signal_handler(signal.SIGTERM, event.set)
        loop.add_signal_handler(signal.SIGINT, event.set)
    except NotImplementedError:
        signal.signal(signal.SIGTERM, lambda *_: loop.call_soon_threadsafe(event.set))
        signal.signal(signal.SIGINT, lambda *_: loop.call_soon_threadsafe(event.set))


async def main() -> None:
    s = get_settings()

    # NFR-U2-SEC-04: reject stub mode in production
    if s.environment == "production" and s.model_mode == "stub":
        print("FATAL: MODEL_MODE=stub is not allowed in production", file=sys.stderr)
        sys.exit(1)

    configure_logging(s.log_level, s.log_format)
    log.info("worker_starting", model_mode=s.model_mode, environment=s.environment)

    shutdown_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    _register_signal_handlers(loop, shutdown_event)

    executor = ThreadPoolExecutor(max_workers=s.worker_concurrency)

    redis = Redis.from_url(s.redis_url, decode_responses=False)
    db_pool = await asyncpg.create_pool(s.database_url_readonly, min_size=1, max_size=3)

    llm_cb = OllamaCircuitBreaker(
        "llm", s.circuit_breaker_failure_threshold, s.circuit_breaker_cooldown_seconds
    )
    embed_cb = OllamaCircuitBreaker(
        "embed", s.circuit_breaker_failure_threshold, s.circuit_breaker_cooldown_seconds
    )

    prompt_path = Path(__file__).parent / "prompts" / "extraction.txt"
    llm_client = ExtractionLLMClient(
        s.ollama_base_url, s.llm_timeout_seconds, llm_cb, s.model_mode, prompt_path
    )
    embed_client = EmbeddingClient(
        s.ollama_base_url, s.embedding_model, s.embed_timeout_seconds, embed_cb, s.model_mode
    )
    ocr = OcrProcessor(executor, s.model_mode, s.max_pdf_pages, s.ocr_timeout_seconds)
    classifier = ClassifierService(
        executor, s.model_mode, s.classifier_version,
        str(s.model_artefacts_path), s.classifier_threshold,
    )
    classifier.load()

    u1 = U1CallbackClient(s.u1_internal_base_url, s.internal_token)

    health = HealthServer(
        s.health_port, s.health_bind, redis, s.model_mode, classifier.is_loaded
    )
    await health.start()

    # Startup recovery — drain any abandoned inflight jobs back to work queues
    ext_lease = InFlightLeaseManager(
        redis, "extraction", "extraction_inflight", "extraction_recovery_lock"
    )
    emb_lease = InFlightLeaseManager(
        redis, "embedding_refresh", "embedding_refresh_inflight", "embedding_recovery_lock"
    )
    await ext_lease.recover()
    await emb_lease.recover()

    ext_retry = RetryCoordinator(redis, "extraction_dlq", s.max_job_retries)
    emb_retry = RetryCoordinator(redis, "embedding_refresh_dlq", s.max_job_retries)

    ext_consumer = ExtractionConsumer(
        s, ext_lease, ext_retry, u1, ocr, llm_client, classifier, db_pool, shutdown_event
    )
    emb_consumer = EmbeddingConsumer(
        s, emb_lease, emb_retry, u1, embed_client, db_pool, shutdown_event
    )

    log.info("worker_ready")

    try:
        await asyncio.gather(ext_consumer.run(), emb_consumer.run())
    finally:
        log.info("worker_shutdown")
        await u1.aclose()
        await llm_client.aclose()
        await embed_client.aclose()
        await redis.aclose()
        await db_pool.close()
        executor.shutdown(wait=False)


if __name__ == "__main__":
    asyncio.run(main())
