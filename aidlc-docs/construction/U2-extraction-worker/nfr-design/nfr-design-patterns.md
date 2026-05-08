# U2 Extraction Worker — NFR Design Patterns

---

## DP-U2-EXEC-01: Dedicated ThreadPoolExecutor for Blocking Calls

**Requirement**: NFR-U2-SCALE-02, Q1:B

Blocking CPU-bound calls (image preprocessing, PDF rasterisation, classifier inference) are offloaded to a dedicated `ThreadPoolExecutor` so the asyncio event loop — and the health server coroutine — remains responsive.

```python
# Created once at worker startup
_executor = ThreadPoolExecutor(max_workers=int(os.environ.get("WORKER_CONCURRENCY", 1)))

async def run_in_worker(fn, *args):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor, fn, *args)
```

**Used for**: OpenCV preprocessing, `pdf2image` rasterisation, classifier inference (`classifier.predict()`).

**NOT used for OCR**: Tesseract runs in a subprocess (DP-U2-OCR-01) to enable true process-level timeout.

**NOT used for**: `asyncio`-native calls (httpx, Redis BLMOVE, asyncio.start_server). These are already non-blocking.

---

## DP-U2-OCR-01: OCR via Subprocess for Hard Timeout

**Requirement**: NFR-U2-PERF-02, Q2:C

`pytesseract` (and Tesseract generally) is a synchronous blocking call. A thread-executor timeout via `asyncio.wait_for` cancels the coroutine but leaves the Tesseract thread running, making the timeout ineffective for hung or pathological PDFs. The only reliable solution is a subprocess with process-level kill on timeout.

**Implementation**:

1. Preprocessing (greyscale, binarise, deskew, despeckle, CLAHE) runs via DP-U2-EXEC-01 in the thread executor and writes a preprocessed image to a `tempfile.NamedTemporaryFile`.
2. Tesseract is invoked as a subprocess:

```python
async def ocr_scan(preprocessed_image_path: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "tesseract", preprocessed_image_path, "stdout",
        "--oem", "1",          # LSTM engine
        "--psm", "6",          # Assume a uniform block of text
        "-l", "eng+ita",       # English + Italian
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(),
            timeout=float(os.environ.get("OCR_TIMEOUT_SECONDS", 60)),
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()      # reap the zombie
        raise OcrTimeoutError(f"OCR exceeded OCR_TIMEOUT_SECONDS")
    if proc.returncode != 0:
        raise OcrFailure(stderr.decode())
    return stdout.decode()
```

3. The overall `OcrResult` (with confidence extracted via a separate `tesseract --psm 6 tsv` call) is assembled in the async layer after all pages are processed.

**Known constraint**: The `--psm 6 tsv` confidence pass is also a subprocess call; both count against `OCR_TIMEOUT_SECONDS` (the timeout covers the full scan, not per-call).

---

## DP-U2-CB-01: In-Process Circuit Breaker for Ollama

**Requirement**: NFR-U2-REL-01, Q3:B

A lightweight state machine prevents the worker from repeatedly hammering Ollama during an outage, which would fill the DLQ with avoidable failures. Two separate circuit breaker instances are maintained — one for the extraction LLM, one for the embedding model — because they are independent Ollama endpoints that can fail independently.

**States**: `CLOSED` → `OPEN` → `HALF_OPEN` → `CLOSED`

```python
class CircuitBreaker:
    def __init__(self, name: str, failure_threshold: int, cooldown_seconds: float):
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures = 0
        self._state = "CLOSED"          # CLOSED | OPEN | HALF_OPEN
        self._opened_at: float | None = None
        self._lock = asyncio.Lock()     # explicit lock; do not rely on GIL for shared async state

    async def record_success(self) -> None:
        async with self._lock:
            self._failures = 0
            self._state = "CLOSED"

    async def record_failure(self) -> None:
        async with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._state = "OPEN"
                self._opened_at = time.monotonic()
                logger.warning("circuit_breaker_opened", name=self.name)

    async def allow_request(self) -> bool:
        async with self._lock:
            if self._state == "CLOSED":
                return True
            if self._state == "OPEN":
                if time.monotonic() - self._opened_at >= self.cooldown_seconds:
                    self._state = "HALF_OPEN"
                    return True   # allow one probe
                return False
            return True           # HALF_OPEN: allow probe
```

**Integration**: Each Ollama HTTP call is wrapped:

```python
if not await ollama_circuit_breaker.allow_request():
    raise CircuitOpenError("Ollama circuit open — skipping LLM call")
try:
    result = await httpx_client.post(...)
    await ollama_circuit_breaker.record_success()
except (httpx.TimeoutException, httpx.HTTPStatusError):
    await ollama_circuit_breaker.record_failure()
    raise
```

**`CircuitOpenError`** is treated as a pipeline failure and enters the retry path (BR-U2-RETRY-01). After `CIRCUIT_BREAKER_COOLDOWN_SECONDS` the breaker moves to `HALF_OPEN` and allows one probe request through.

**Why `asyncio.Lock` rather than relying on GIL**: State transitions involve a read-check-write sequence across two attributes (`_state` + `_opened_at`). Although the GIL prevents true simultaneous execution, executor-adjacent code paths and future changes could break atomicity assumptions. An explicit lock makes the invariant clear and keeps the circuit breaker testable in isolation with controlled concurrency.

---

## DP-U2-LEASE-01: BLMOVE In-Flight Lease with Startup Recovery Lock

**Requirement**: NFR-U2-REL-02, Q4:C

Plain `BRPOP` permanently removes a job from the queue on pop. The in-flight lease pattern preserves the job in a secondary list until the worker explicitly acknowledges completion, enabling safe recovery from crashes and graceful-shutdown drain timeouts.

**Dequeue**:
```python
job_json = await redis.blmove("extraction", "extraction_inflight", "LEFT", "RIGHT", timeout=5)
```

**Acknowledge (success or DLQ)**:
```python
await redis.lrem("extraction_inflight", 1, job_json)
```

**Requeue on drain timeout** (SIGTERM path):
```python
await redis.lmove("extraction_inflight", "extraction", "RIGHT", "LEFT")
```

**Startup recovery** (runs once before the main consumer loop):

```python
RECOVERY_LOCK_KEY = "extraction_recovery_lock"
RECOVERY_LOCK_TTL = 30  # seconds

async def recover_inflight_jobs(redis):
    instance_id = f"{socket.gethostname()}:{os.getpid()}"
    acquired = await redis.set(RECOVERY_LOCK_KEY, instance_id, nx=True, ex=RECOVERY_LOCK_TTL)
    if not acquired:
        # Another replica is recovering; wait for it to finish
        await asyncio.sleep(2)
        return
    try:
        while True:
            job = await redis.rpoplpush("extraction_inflight", "extraction")
            if job is None:
                break
        logger.warning("startup_recovery_complete")
    finally:
        await redis.delete(RECOVERY_LOCK_KEY)
```

The same pattern applies to `embedding_refresh` / `embedding_refresh_inflight` with its own lock key (`embedding_recovery_lock`).

---

## DP-U2-SHUTDOWN-01: SIGTERM Graceful Shutdown

**Requirement**: NFR-U2-REL-02, Q5:C

```python
shutdown_event = asyncio.Event()

def _register_signal_handlers(loop):
    try:
        # Preferred: asyncio-native (Linux/macOS/Docker)
        loop.add_signal_handler(signal.SIGTERM, shutdown_event.set)
        loop.add_signal_handler(signal.SIGINT, shutdown_event.set)
    except NotImplementedError:
        # Fallback: Windows / environments without loop signal support
        signal.signal(signal.SIGTERM, lambda *_: loop.call_soon_threadsafe(shutdown_event.set))
        signal.signal(signal.SIGINT, lambda *_: loop.call_soon_threadsafe(shutdown_event.set))
```

**Consumer loop integration**:

The drain timeout must only apply after shutdown is requested — not during normal processing. The loop runs jobs without a timeout; shutdown handling is a post-loop step.

```python
current_task: asyncio.Task | None = None
current_job_json: str | None = None

async def job_loop():
    global current_task, current_job_json
    while not shutdown_event.is_set():
        job_json = await redis.blmove(
            "extraction", "extraction_inflight", "LEFT", "RIGHT", timeout=2
        )
        if job_json is None:
            continue  # BLMOVE timeout — recheck shutdown_event
        if shutdown_event.is_set():
            # Shutdown fired between BLMOVE and job start — requeue and stop
            await redis.lrem("extraction_inflight", 1, job_json)
            await redis.lpush("extraction", job_json)
            return
        current_job_json = job_json
        current_task = asyncio.create_task(handle_job(job_json))
        await current_task   # no timeout here — drain timeout is only on shutdown
        current_task = None
        current_job_json = None

loop_task = asyncio.create_task(job_loop())
await shutdown_event.wait()   # blocks until SIGTERM fires

# Drain: give the in-flight job time to finish
if current_task is not None and not current_task.done():
    try:
        await asyncio.wait_for(asyncio.shield(current_task), timeout=SHUTDOWN_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        logger.warning("shutdown_drain_timeout")
        # Requeue the exact current job by identity, not by list position
        if current_job_json:
            await redis.lrem("extraction_inflight", 1, current_job_json)
            await redis.lpush("extraction", current_job_json)
        sys.exit(1)
```

**Why `LREM` + `LPUSH` instead of `LMOVE`**: `LMOVE extraction_inflight extraction` moves whichever item is at the list boundary — in a shared global inflight list this could be a different replica's job. `LREM extraction_inflight 1 current_job_json` targets the exact serialised job payload, then `LPUSH extraction` puts it at the front of the work queue for priority re-processing.

---

## DP-U2-HEALTH-01: Async Health Server

**Requirement**: NFR-U2-AVAIL-01, NFR-U2-OBS-02

Runs as a background `asyncio.Task` on the same event loop as the job consumer. No additional framework.

```python
async def handle_health_request(reader, writer):
    request_line = (await reader.readline()).decode()
    path = request_line.split(" ")[1] if " " in request_line else "/"
    # consume remaining headers
    while line := await reader.readline():
        if line in (b"\r\n", b"\n", b""):
            break
    if path == "/health/live":
        body = b'{"status":"ok"}'
        status = "200 OK"
    elif path == "/health/ready":
        body, status = await _ready_check()
    elif path == "/metrics":
        body = generate_latest()      # prometheus_client
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\n" + body)
        await writer.drain()
        writer.close()
        return
    else:
        body, status = b'{"error":"not found"}', "404 Not Found"
    writer.write(f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n\r\n".encode() + body)
    await writer.drain()
    writer.close()

server = await asyncio.start_server(handle_health_request, "127.0.0.1", HEALTH_PORT)
asyncio.create_task(server.serve_forever())
```

**Binding note**: The server binds to `127.0.0.1` (loopback only). Docker's `healthcheck` runs inside the container and reaches `localhost:8092` without an external binding. This prevents the health port from being reachable from outside the container even if a Compose `ports:` mapping is accidentally added. Make the host configurable via a `HEALTH_BIND` env var (default `127.0.0.1`) if a future orchestrator requires an external probe address.

**`_ready_check`**: Sends Redis `PING`; in `MODEL_MODE=strict`, also verifies `_classifier` is not `None`. Returns `503` with reason if either check fails.

---

## DP-U2-LOG-01: structlog Job Context Binding

**Requirement**: NFR-U2-OBS-01

```python
async def handle_job(job_json: str) -> None:
    structlog.contextvars.clear_contextvars()
    job = ExtractionJob.model_validate_json(job_json)
    structlog.contextvars.bind_contextvars(recipe_id=str(job.recipe_id), job_id=str(job.job_id))
    log = structlog.get_logger()
    started_at = time.monotonic()
    ...
    log.info("job_complete", total_elapsed=time.monotonic() - started_at, outcome="success")
```

All downstream component calls automatically include `recipe_id` and `job_id` in their log entries without being passed explicitly.

**Sensitive field rule**: The structlog processor chain MUST include a filter that drops any key whose name is `ocr_text`, `extracted_text`, `recipe_text`, or `embedding` (NFR-U2-SEC-05).

---

## DP-U2-METRIC-01: Prometheus DLQ Counter

**Requirement**: NFR-U2-OBS-02

```python
from prometheus_client import Counter

dlq_counter = Counter(
    "extraction_dlq_total",
    "Number of jobs pushed to a dead-letter queue",
    ["error_type", "queue"],
)

# Usage (before every LPUSH to any DLQ):
dlq_counter.labels(error_type=entry.error_type, queue="extraction_dlq").inc()
```

Exposed on `GET /metrics` via `prometheus_client.generate_latest()` in DP-U2-HEALTH-01.
