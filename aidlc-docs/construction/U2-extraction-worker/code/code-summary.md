# U2 Extraction Worker — Code Summary

**Stories**: US-01 (AI extraction pipeline), US-03 (retry / re-process)

---

## Files Created

### U0 Shared-Contracts Amendments
| File | Purpose |
|---|---|
| `shared-contracts/shared_contracts/jobs/embedding_refresh_job.py` | `EmbeddingRefreshJob` — post-approval embedding trigger (NEW) |
| `shared-contracts/shared_contracts/callbacks/embedding_result.py` | `EmbeddingResult` — embedding delivery payload with 768-dim validator (NEW) |
| `shared-contracts/shared_contracts/jobs/__init__.py` | Updated — exports `EmbeddingRefreshJob` |
| `shared-contracts/shared_contracts/callbacks/__init__.py` | Updated — exports `EmbeddingResult` |

### Extraction Worker Application (`extraction-worker/`)
| File | Component | Role |
|---|---|---|
| `pyproject.toml` | — | Package config, deps, uv.sources for shared-contracts |
| `extraction_worker/settings.py` | Settings | Pydantic BaseSettings, all env vars, `@lru_cache` singleton |
| `extraction_worker/logging_config.py` | — | structlog setup + sensitive field filter (ocr_text, recipe_text, embedding) |
| `extraction_worker/metrics.py` | MetricsRegistry | `extraction_dlq_total` Prometheus counter + `generate_metrics()` |
| `extraction_worker/circuit_breaker.py` | OllamaCircuitBreaker | CLOSED/OPEN/HALF_OPEN state machine; two instances (llm, embed) |
| `extraction_worker/u1_client.py` | U1CallbackClient | Authenticated httpx: post_start, post_extraction_result, post_embedding, post_failure |
| `extraction_worker/health_server.py` | HealthServer | asyncio.start_server; /health/live, /health/ready, /metrics on port 8092 |
| `extraction_worker/consumer/inflight_lease.py` | InFlightLeaseManager | BLMOVE dequeue, LREM acknowledge, requeue, startup recovery with NX lock |
| `extraction_worker/consumer/retry_coordinator.py` | RetryCoordinator | Back-off 5/30/120s, DLQ push, VALID_ERROR_TYPES enforcement |
| `extraction_worker/pipeline/calibrator.py` | ConfidenceCalibrator | Pure function; formula ocr×0.3 + llm×0.5 + class×0.2; maps to shared_contracts.ConfidenceReport |
| `extraction_worker/pipeline/ocr_processor.py` | OcrProcessor | OpenCV preprocessing + subprocess Tesseract; PDF via pdf2image; OCR_TIMEOUT_SECONDS budget |
| `extraction_worker/pipeline/extraction_client.py` | ExtractionLLMClient | Ollama JSON mode, Pydantic validate, up to 3 LLM retries, circuit breaker |
| `extraction_worker/pipeline/classifier_service.py` | ClassifierService | U6 loader API in ThreadPoolExecutor; label filtering by CLASSIFIER_THRESHOLD |
| `extraction_worker/pipeline/embedding_client.py` | EmbeddingClient | Ollama embeddings; 768-dim validator; **embedding_refresh pipeline only** |
| `extraction_worker/consumer/job_consumer.py` | ExtractionConsumer + EmbeddingConsumer | BLMOVE loop; SIGTERM drain; two queue pairs |
| `extraction_worker/main.py` | Entry point | Startup, signal handlers, recovery, health + consumer tasks |
| `extraction_worker/prompts/extraction.txt` | — | LLM prompt template (loaded at runtime, tunable without code changes) |

### Tests
| File | Type | PBT coverage |
|---|---|---|
| `tests/unit/test_calibrator.py` | Unit | PBT-U2-02 (overall_score ∈ [0,1]) |
| `tests/unit/test_circuit_breaker.py` | Unit | State machine transitions |
| `tests/unit/test_retry_coordinator.py` | Unit | Back-off delays, DLQ push, error_type normalisation |
| `tests/unit/test_classifier_pbt.py` | Unit | PBT-U2-03 (no label below threshold) |
| `tests/unit/test_embedding_dim.py` | Unit | PBT-U2-04 (embedding always 768 dims) |
| `tests/unit/test_settings.py` | Unit | Settings validation |
| `tests/integration/conftest.py` | Integration | testcontainers Postgres 17 + Redis 7 fixtures |
| `tests/integration/test_extraction_pipeline.py` | Integration | PBT-U2-05 (one result callback), PBT-U2-01 (inflight cleared) |
| `tests/integration/test_embedding_pipeline.py` | Integration | PBT-U2-05b (one embedding callback), inflight cleared |

### CI
| File | Change |
|---|---|
| `ci/fast.yml` | Renamed `fast` job to `fast-backend-api`; added parallel `fast-extraction-worker` job |
| `ci/integration.yml` | Renamed `integration` job to `integration-backend-api`; added parallel `integration-extraction-worker` job with apt system deps |

---

## Key Design Decisions Preserved

- **EmbeddingClient not called during extraction** (BR-U2-EMBED-01): embedding is deferred to post-approval `embedding_refresh` queue
- **Postgres read-only** (BR-U2-ARCH-01): all state changes go through U1 callbacks; U2 only reads `recipe_scans` and `recipes`
- **Stub mode** (BR-U2-STUB-01..03): real Redis/Postgres/filesystem exercised; only AI inference bypassed — OCR stub still validates scan file exists
- **In-flight lease** (DP-U2-LEASE-01): BLMOVE to `extraction_inflight` + NX recovery lock prevents job loss on crash
- **auto_accept computed, not acted on** (BR-U2-CALIB-03): v1 always delivers to AWAITING_REVIEW
