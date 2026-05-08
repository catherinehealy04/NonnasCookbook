# U2 Extraction Worker — NFR Design Plan

**Unit**: U2 Extraction Worker (`extraction-worker/`)
**Design sources**:
- `aidlc-docs/construction/U2-extraction-worker/functional-design/`
- `aidlc-docs/construction/U2-extraction-worker/nfr-requirements/`

---

## Plan Steps

- [x] **Step 1** — Answer clarifying questions (see below)
- [x] **Step 2** — Generate `nfr-design-patterns.md`
- [x] **Step 3** — Generate `logical-components.md`

---

## Clarifying Questions

Please fill in each `[Answer]:` tag and reply.

---

### Q1 — Sync-in-async: running Tesseract and the classifier in the asyncio event loop

The worker's main loop is asyncio-based (BLMOVE, httpx calls). But Tesseract OCR (`pytesseract`) and in-process classifier inference (PyTorch/sklearn) are synchronous blocking calls. If called directly on the event loop they will block all other coroutines (including the health server).

A) Run all blocking calls in the default thread pool executor: `await loop.run_in_executor(None, blocking_fn)` — simple, uses Python's default `ThreadPoolExecutor`; no extra config needed
B) Run blocking calls in a dedicated `ThreadPoolExecutor` with a fixed max-worker count (e.g. `WORKER_CONCURRENCY`): more control over resource usage, prevents unbounded thread growth
C) Run OCR and classifier in a `ProcessPoolExecutor` to bypass the GIL: better CPU isolation but higher overhead (pickling, IPC); only worth it if profiling shows GIL contention

[Answer Q1]: B because a dedicated ThreadPoolExecutor gives you control over blocking OCR and classifier work. The worker already has explicit concurrency settings, so tying executor capacity to WORKER_CONCURRENCY keeps resource usage predictable and prevents blocking calls from starving the health server or other async tasks.

---

### Q2 — Enforcing OCR_TIMEOUT_SECONDS on a sync blocking call

`asyncio.wait_for` only cancels coroutines, not threads. If Tesseract is running in an executor, `asyncio.wait_for` will cancel the *waiting coroutine* but the thread will keep running in the background.

A) Accept the limitation: use `asyncio.wait_for(run_in_executor(...))` — the coroutine side times out and the job enters retry, but the underlying Tesseract thread may linger until it finishes naturally; document this as a known constraint
B) Use `concurrent.futures.Future.cancel()` after the asyncio timeout — note that `ThreadPoolExecutor` futures are not truly cancellable once started; same outcome as A but explicit
C) Wrap the OCR call in a subprocess (e.g. `asyncio.create_subprocess_exec`) with a `timeout` argument — true process-level kill on timeout, but adds complexity and serialisation overhead

[Answer Q2]: C because this is the only option that gives a real OCR timeout. Since Tesseract is synchronous, timing out the coroutine would not stop the underlying thread. A subprocess wrapper is more complex, but OCR is exactly the place where a hard timeout matters because bad images or PDFs can hang or run much longer than expected.

---

### Q3 — Circuit breaker for Ollama HTTP calls

The LLM extraction and embedding calls go to Ollama over HTTP. If Ollama is down or overloaded, the worker will retry jobs repeatedly until they hit `MAX_JOB_RETRIES` and land in the DLQ.

A) No circuit breaker — rely on `LLM_TIMEOUT_SECONDS` / `EMBED_TIMEOUT_SECONDS` and the existing retry/DLQ path; simpler and sufficient for a single-instance local deployment
B) Simple in-process circuit breaker (open after N consecutive Ollama failures, half-open after a cooldown period) — prevents the DLQ from filling up during an Ollama outage; implemented as a small state machine, no library needed
C) Use the `circuitbreaker` library — minimal dependency, same semantics as B but off-the-shelf

[Answer Q3]: B because a small in-process circuit breaker is a good middle ground. It avoids repeatedly hammering Ollama during an outage and prevents avoidable DLQ buildup, without adding a new dependency. It also fits this project’s “local but robust” design style.

---

### Q4 — In-flight list key: global or per-replica

The in-flight lease uses `extraction_inflight` as the Redis list key. With multiple worker replicas:

A) One shared global key (`extraction_inflight`) — any replica can recover any other replica's abandoned job on startup; simple but means all replicas scan the same list on startup
B) Per-replica key (`extraction_inflight:{hostname}`) — each replica only recovers its own abandoned jobs; cleaner isolation but abandoned jobs from a crashed replica are only recovered when a new replica with the same hostname starts (unlikely in practice)
C) Global key with a startup lock (one replica recovers at a time using a Redis SET NX lock) — safest for concurrent startup but adds complexity

[Answer Q4]: C because the global in-flight list plus a startup recovery lock is the safest multi-replica design. A shared extraction_inflight list allows any worker to recover abandoned jobs, while the Redis SET NX lock prevents multiple replicas from recovering the same jobs at startup.

---

### Q5 — SIGTERM handler registration

In an asyncio application, `signal.signal()` (the stdlib function) runs the handler in the main thread's signal context and can interfere with the running event loop. The safer asyncio-native approach is `loop.add_signal_handler()`.

A) Use `loop.add_signal_handler(signal.SIGTERM, callback)` — asyncio-native; handler is called as a callback on the event loop; safe and recommended
B) Use `signal.signal(signal.SIGTERM, handler)` — simpler but the handler runs synchronously and must be careful not to call async functions directly; acceptable for a simple flag-set pattern (e.g. `shutdown_event.set()`)
C) Use both: `signal.signal` as a fallback for environments where `loop.add_signal_handler` is not available (Windows compatibility), with `loop.add_signal_handler` preferred

[Answer Q5]: C because loop.add_signal_handler() should be the preferred implementation, but having a signal.signal() fallback keeps the worker portable in environments where asyncio signal handlers are unavailable. On Linux/Docker, the asyncio-native path should be used.

---
