# U1 Backend API — NFR Design Patterns

This document records the design patterns U1 uses to satisfy its NFR commitments. Each pattern is named, its driving NFR(s) and BR(s) are listed, the implementation skeleton is sketched, and the failure mode it prevents is called out. Companion document: `logical-components.md`.

Pattern IDs use `DP-U1-<area>-<n>`.

---

## 1. Middleware Stack — LIFO-Ordered Layers (DP-U1-MID-01)

**Drives**: NFR-U1-SEC-02 (CORS), NFR-U1-SEC-03 (headers), NFR-U1-SEC-01 (body size), NFR-U1-OBS-01 (request ID).

**Failure prevented**: Security headers missing on error responses; request ID unavailable during exception handling; CORS preflight reaching body-size check.

### Pattern

FastAPI middleware applies in LIFO order (last `add_middleware` call becomes the outermost wrapper). The exact call order in `backend_api/main.py`:

```python
# Last added = innermost (runs last on request, first on response)
app.add_middleware(BodySizeMiddleware, max_bytes=MAX_PAYLOAD_BYTES)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,   # from CORS_ORIGINS env var
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
app.add_middleware(RequestIdMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
# First added = outermost (runs first on request, last on response)
```

**Effective request flow**: SecurityHeaders → RequestId → CORS → BodySize → routing.

**`RequestIdMiddleware` skeleton**:
```python
class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response
```

**`SecurityHeadersMiddleware` skeleton**:
```python
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        return response
```

**`BodySizeMiddleware` skeleton**:
```python
class BodySizeMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_bytes: int):
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        if request.headers.get("content-type", "").startswith("multipart/"):
            return await call_next(request)  # upload limit enforced in handler
        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > self.max_bytes:
            # Must return an ErrorResponse-compatible body (PBT-04 requires every non-2xx
            # response to validate as ErrorResponse — exception handlers don't run in middleware)
            return JSONResponse(
                status_code=413,
                content=ErrorResponse(
                    code=ErrorCode.VALIDATION_ERROR,
                    message="Request body too large",
                    details={"max_bytes": self.max_bytes, "content_length": int(content_length)},
                    request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
                ).model_dump(mode="json"),
            )
        return await call_next(request)
```

Note: multipart uploads bypass this middleware; the 50 MB / 10-file cap is enforced inside the upload handler (C-05).

---

## 2. Tiered Exception Handlers — Always-`ErrorResponse` (DP-U1-ERR-01)

**Drives**: BR-MIRROR-01 (every non-2xx is `ErrorResponse`), NFR-U1-SEC-06 (no stack traces in HTTP body), PBT-04.

**Failure prevented**: Raw Pydantic or Python exceptions leaking implementation details to clients.

### Pattern

Three handlers registered on the FastAPI app, in this order (FastAPI applies the most-specific match first):

```python
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content=ErrorResponse(
            code=ErrorCode.VALIDATION_ERROR,
            message="Request validation failed",
            details={"errors": exc.errors()},
            request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
        ).model_dump(mode="json"),
    )

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    code = HTTP_STATUS_TO_ERROR_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            code=code,
            message=exc.detail,
            details=None,
            request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
        ).model_dump(mode="json"),
    )

@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    log.exception("unhandled_exception", exc_info=exc)  # full traceback to log only
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(
            code=ErrorCode.INTERNAL_ERROR,
            message="An internal error occurred",
            details=None,
            request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
        ).model_dump(mode="json"),
    )
```

`HTTP_STATUS_TO_ERROR_CODE` is a dict mapping HTTP status codes to the `ErrorCode` values from `shared_contracts.ERROR_CODE_STATUS_MAP` (inverted). Traceback goes to `structlog` at `ERROR` level; the HTTP body never contains `Traceback` or file paths (PBT verifies this — NFR-U1-SEC-06).

---

## 3. Request-Scoped DB Session (DP-U1-DB-01)

**Drives**: NFR-U1-REL-01 (pool settings), BR-ARCH-01 (U1 is sole DB writer).

**Failure prevented**: Leaked sessions causing pool exhaustion; session outliving the request.

### Pattern

```python
# backend_api/db/session.py
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

engine = create_async_engine(
    settings.database_url,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    pool_pre_ping=True,
    pool_recycle=3600,
    echo=settings.sqlalchemy_echo,  # True when LOG_LEVEL=DEBUG
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

# FastAPI dependency
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
        # session.close() called automatically by context manager
```

Every route handler that touches the DB declares `session: AsyncSession = Depends(get_session)`. The session is committed or rolled back by the handler; the context manager closes it regardless.

**Read-only sessions for U3** (not U1 code, but documented here as the constraint): U5 provides U3 with a `DATABASE_READONLY_URL` DSN connected to a read-only Postgres user. U3 uses a separate engine with this DSN; it cannot write even if code attempted it.

---

## 4. Upload-Enqueue Atomicity — Commit-then-Enqueue (DP-U1-UPLOAD-01)

**Drives**: Q3:X (custom answer), NFR-U1-REL-01 (reliability), BR-STATUS-01 (state machine — amended below).

**Failure prevented**: Orphaned files with no recipe row; stuck PENDING rows with no queued job.

### Pattern

**State machine amendment (BR-STATUS-01 addition)**:
```
PENDING → FAILED  (system-initiated; upload handler only; on Redis enqueue failure)
```

This is the only path where `FAILED` is set without a worker callback. It is distinguished in the audit log by `action = 'enqueue_failed'`.

**Upload handler flow**:
```python
async def upload_recipe(files: list[UploadFile], metadata: RecipeUploadMetadata, ...):
    # Step 1 — validate (outside any transaction)
    validate_files(files)  # MIME types, count, total size

    # Step 2 — write files to storage (outside transaction; may leave orphaned files
    #           if DB insert fails, but these are cleaned up by a storage audit tool)
    scan_paths = await storage.write_scans(files)
    mime_types  = [f.content_type for f in files]

    # Step 3 — DB transaction: create recipe + scan rows
    async with get_session() as session:
        recipe = RecipeOrm(processing_status="PENDING", ...)
        scans  = [RecipeScanOrm(storage_path=p, mime_type=m, ...) for p, m in zip(scan_paths, mime_types)]
        session.add_all([recipe, *scans])
        await session.commit()
        recipe_id = recipe.recipe_id

    # Step 4 — enqueue (after commit, outside transaction)
    try:
        await redis_client.lpush("extraction", ExtractionJob(...).model_dump_json())
    except Exception as enqueue_exc:
        # Step 4a — mark recipe FAILED (system-initiated transition)
        async with get_session() as session:
            await session.execute(
                update(RecipeOrm)
                .where(RecipeOrm.recipe_id == recipe_id,
                       RecipeOrm.processing_status == "PENDING")
                .values(processing_status="FAILED", updated_at=func.now())
            )
            session.add(AuditLogOrm(
                entity_type="recipe", entity_id=recipe_id,
                action="enqueue_failed",
                changes={"error": str(enqueue_exc)},
            ))
            await session.commit()
        log.critical("extraction_enqueue_failed", recipe_id=str(recipe_id), error=str(enqueue_exc))
        raise HTTPException(status_code=503, detail="Extraction queue unavailable; recipe marked FAILED. Use /reprocess to retry once Redis recovers.")

    return JSONResponse(status_code=202, content={"recipe_id": str(recipe_id), "status": "PENDING"})
```

**Admin recovery path**: The recipe is now `FAILED`. Admin sees it in the UI and calls `POST /api/recipes/{id}/reprocess` (existing endpoint, FAILED → PENDING + new ExtractionJob). No new endpoints needed.

**Orphaned file consideration**: Files written in Step 2 are never orphaned by Step 4 failure (the recipe row references them). Files may be orphaned only if the DB transaction in Step 3 rolls back after files are written (e.g., DB connection lost mid-transaction). A periodic storage audit (`scan storage_paths from recipe_scans; delete files not referenced`) handles this edge case. This is a code-generation concern, not a blocker.

---

## 5. Idempotency Guard — SELECT FOR UPDATE (DP-U1-IDEM-01)

**Drives**: BR-IDEM-01, U0 BR-ERR-04, NFR-U1-REL-01.

**Failure prevented**: Duplicate callback delivery processing the same result twice; race conditions between concurrent duplicate deliveries.

### Pattern

```python
class IdempotencyGuard:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def check_and_reserve(
        self,
        idempotency_key: UUID,
        target_id: UUID,
        callback_type: str,
        response_hash: str,
    ) -> None:
        """
        Raises IdempotencyConflictError if key already processed.
        Must be called within an open transaction (session.begin()).
        """
        existing = await self.session.execute(
            select(JobResultOrm)
            .where(JobResultOrm.idempotency_key == idempotency_key)
            .with_for_update()
        )
        row = existing.scalar_one_or_none()
        if row is not None:
            raise IdempotencyConflictError(original_created_at=row.created_at)

        self.session.add(JobResultOrm(
            idempotency_key=idempotency_key,
            target_id=target_id,
            callback_type=callback_type,
            response_hash=response_hash,
        ))
        # Caller commits the transaction after processing the callback
```

**Usage in callback handlers**:
```python
async with session.begin():
    await guard.check_and_reserve(
        idempotency_key=result.idempotency_key,
        target_id=result.recipe_id,
        callback_type="extraction_result",
        response_hash=sha256(raw_body).hexdigest(),
    )
    # ... update recipe row, write partial extract, etc.
    # session.commit() called automatically at end of begin() context
```

**`IdempotencyConflictError`** is caught by the callback handler and converted to `ErrorResponse(code=IDEMPOTENCY_CONFLICT, details={"created_at": ...})`.

---

## 6. Status Machine — Immutable Transition Table (DP-U1-STATUS-01)

**Drives**: BR-STATUS-01..07, BR-STATUS-08 (new — system-initiated PENDING → FAILED).

**Failure prevented**: Invalid state transitions corrupting the recipe lifecycle; concurrent re-process calls double-incrementing `reprocessing_count`.

### Pattern

```python
# backend_api/domain/status_machine.py

RECIPE_ALLOWED_TRANSITIONS: frozenset[tuple[str, str]] = frozenset({
    ("PENDING",         "IN_PROGRESS"),      # /internal/{id}/start
    ("IN_PROGRESS",     "AWAITING_REVIEW"),  # extraction-result callback
    ("IN_PROGRESS",     "FAILED"),           # worker failure callback (JobFailure)
    ("AWAITING_REVIEW", "APPROVED"),         # admin approve
    ("AWAITING_REVIEW", "REJECTED"),         # admin reject
    ("REJECTED",        "PENDING"),          # admin reprocess
    ("FAILED",          "PENDING"),          # admin reprocess
    ("PENDING",         "FAILED"),           # system — upload enqueue failure only (BR-STATUS-08, DP-U1-UPLOAD-01)
})

MEAL_PLAN_ALLOWED_TRANSITIONS: frozenset[tuple[str, str]] = frozenset({
    ("PENDING",     "IN_PROGRESS"),  # /internal/{id}/start
    ("IN_PROGRESS", "APPROVED"),     # result callback
    ("IN_PROGRESS", "FAILED"),       # failure callback
})

def transition_recipe(from_status: str, to_status: str) -> None:
    if (from_status, to_status) not in RECIPE_ALLOWED_TRANSITIONS:
        raise InvalidTransitionError(
            f"Invalid recipe transition: {from_status} → {to_status}"
        )

def transition_meal_plan(from_status: str, to_status: str) -> None:
    if (from_status, to_status) not in MEAL_PLAN_ALLOWED_TRANSITIONS:
        raise InvalidTransitionError(
            f"Invalid meal plan transition: {from_status} → {to_status}"
        )
```

Transitions are enforced by calling `transition_recipe()` before every `UPDATE recipes SET processing_status = ...`. The `UPDATE` itself uses an atomic `WHERE processing_status = :expected` clause to detect concurrent modifications:

```python
result = await session.execute(
    update(RecipeOrm)
    .where(RecipeOrm.recipe_id == recipe_id,
           RecipeOrm.processing_status == expected_current_status)
    .values(processing_status=new_status, updated_at=func.now())
    .returning(RecipeOrm.recipe_id)
)
if result.rowcount == 0:
    raise ConcurrentModificationError(recipe_id)
```

---

## 7. Rate Limiter — IP-Keyed Login Protection (DP-U1-RL-01)

**Drives**: NFR-U1-SEC-04, Q1:A.

**Failure prevented**: Brute-force password attacks against the login endpoint.

### Pattern

```python
# backend_api/main.py
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

limiter = Limiter(key_func=get_remote_address)  # Q1:A — IP-based key
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# backend_api/routers/auth.py
@router.post("/api/auth/login")
@limiter.limit("5/15minutes")
async def login(request: Request, body: LoginRequest, session: AsyncSession = Depends(get_session)):
    ...
```

**Failure window semantics**: The `5/15minutes` limit is on ALL requests to this endpoint from the IP — not just failures. Simplification from the NFR spec ("5 failed attempts") because slowapi does not distinguish failed vs. successful attempts without custom middleware. For MVP (single-digit users, private app), IP-based all-request limiting provides adequate protection. The nuance can be revisited post-MVP.

**Retry-After header**: `slowapi` sets `Retry-After: 900` (15 minutes) on 429 responses automatically.

---

## 8. Health Check — Live/Ready Split (DP-U1-HEALTH-01)

**Drives**: NFR-U1-REL-02, Q2:A, X-U1-01 (U5 update).

**Failure prevented**: Compose marking U1 healthy when the DB is unreachable; masking pool exhaustion in readiness signals.

### Pattern

```python
# backend_api/routers/health.py  — no auth required

@router.get("/health/live")
async def liveness():
    return {"status": "alive"}

@router.get("/health/ready")
async def readiness(settings: Settings = Depends(get_settings)):
    db_status = "ok"
    redis_status = "ok"

    # Q2:A — fresh asyncpg connection, outside the SQLAlchemy pool
    try:
        conn = await asyncpg.connect(settings.database_url_raw, timeout=2)
        await conn.fetchval("SELECT 1")
        await conn.close()
    except Exception:
        db_status = "error"

    # Redis PING
    try:
        redis = aioredis.from_url(settings.redis_url, socket_connect_timeout=2)
        await redis.ping()
        await redis.aclose()
    except Exception:
        redis_status = "error"

    overall = "ready" if db_status == "ok" and redis_status == "ok" else "not_ready"
    status_code = 200 if overall == "ready" else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": overall, "db": db_status, "redis": redis_status},
    )
```

`settings.database_url_raw` is the raw `postgresql://` DSN (not the `postgresql+asyncpg://` SQLAlchemy DSN) needed by `asyncpg.connect` directly.

**Cross-unit obligation X-U1-01 — U5 docker-compose.yml amendment** (applied in this stage):

The backend-api service healthcheck must be updated from:
```yaml
test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
```
to:
```yaml
test: ["CMD", "curl", "-f", "http://localhost:8000/health/ready"]
```

---

## 9. structlog Context Propagation (DP-U1-LOG-01)

**Drives**: NFR-U1-OBS-01, BR-MIRROR-06, Q4:C.

**Failure prevented**: Log lines during request processing missing `request_id`; job callback logs missing `correlation_id`.

### Pattern

**Processor chain** (in `backend_api/logging_config.py`):
```python
import structlog

def configure_logging(log_format: str, log_level: str) -> None:
    processors = [
        structlog.contextvars.merge_contextvars,       # inject request_id, correlation_id
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        SensitiveFieldFilter(                          # strip secrets
            fields={"password","password_hash","token","access_token",
                    "authorization","x-internal-token","jwt"}
        ),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.JSONRenderer() if log_format == "json"
        else structlog.dev.ConsoleRenderer(colors=True),
    ]
    structlog.configure(processors=processors, ...)
```

**`RequestIdMiddleware`** binds `request_id` at request start (see DP-U1-MID-01).

**Internal callback handlers** bind `correlation_id` from the job payload:
```python
async def handle_extraction_result(result: ExtractionResult, ...):
    structlog.contextvars.bind_contextvars(
        correlation_id=str(result.correlation_id),
        recipe_id=str(result.recipe_id),
    )
    ...
```

**No `asyncio.create_task()` rule (Q4:C)**: All Redis enqueues in U1 use `await`. No fire-and-forget tasks are created. If a future code change introduces `create_task()`, the rule is: always wrap with `contextvars.copy_context().run(coro)`. This is documented as a code review gate item in the stage-gate checklist.

---

## 10. RecipeQueryBuilder (DP-U1-QUERY-01)

**Drives**: BR-BROWSE-01..06, BR-DEL-02, NFR-U1-PERF-01.

**Failure prevented**: Browse and search returning deleted or non-approved recipes; N+1 queries for `is_favourited`; FTS queries ignoring the GIN index.

### Pattern

```python
# backend_api/db/query_builder.py
class RecipeQueryBuilder:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._stmt = None

    def base(self, current_user_id: UUID) -> "RecipeQueryBuilder":
        fav = aliased(FavouriteOrm)
        self._stmt = (
            select(
                RecipeOrm,
                case((fav.favourite_id.isnot(None), True), else_=False).label("is_favourited"),
            )
            .outerjoin(fav, and_(
                fav.recipe_id == RecipeOrm.recipe_id,
                fav.user_id == current_user_id,
            ))
            .where(
                RecipeOrm.processing_status == "APPROVED",
                RecipeOrm.deleted_at.is_(None),
            )
        )
        return self

    def apply_filters(self, params: RecipeBrowseParams) -> "RecipeQueryBuilder":
        for dim, values in [("cuisine", params.cuisine), ("dietary", params.dietary),
                            ("course", params.course), ("season", params.season)]:
            if values:
                # Labels are stored as JSONB arrays of objects:
                # [{"dimension": "cuisine", "value": "italian", "registry_version": "1.0"}, ...]
                # @> with [{"value": v}] checks if the array contains any element whose
                # "value" key matches — correct JSONB array containment in PostgreSQL.
                # contains({"value": v}) would compare an array against a plain object (wrong type).
                self._stmt = self._stmt.where(
                    or_(*[RecipeOrm.__table__.c[dim].contains([{"value": v}]) for v in values])
                )
        if params.nonna_only:
            self._stmt = self._stmt.where(RecipeOrm.is_nonna_recipe == True)
        return self

    def apply_fts(self, q: str) -> "RecipeQueryBuilder":
        tsq = func.plainto_tsquery("english", q)
        self._stmt = (
            self._stmt
            .where(RecipeOrm.search_vector.op("@@")(tsq))
            .order_by(func.ts_rank_cd(RecipeOrm.search_vector, tsq).desc())
        )
        return self

    def apply_pagination(self, page: int, page_size: int) -> "RecipeQueryBuilder":
        offset = (page - 1) * page_size
        self._stmt = self._stmt.limit(page_size).offset(offset)
        return self

    def build(self) -> Select:
        return self._stmt
```

Non-FTS browse adds a default `ORDER BY recipes.created_at DESC` before `apply_pagination`. FTS overrides ordering with `ts_rank_cd` (the `apply_fts` method always sets its own `order_by`, which replaces the default).

---

## 11. FTS Trigger Maintenance (DP-U1-FTS-01)

**Drives**: NFR-U1-PERF-01 (search ≤500ms), NFR-U1-PERF-02 (GIN index used), BR-BROWSE-05, PBT-U1-09.

**Failure prevented**: Sequential table scans on FTS queries; stale `search_vector` after recipe edits.

### Pattern

The trigger `trig_recipe_search_vector` is defined in the Alembic initial migration (not in application code). It fires `BEFORE INSERT OR UPDATE` and maintains the weighted `search_vector` column from title (A), description (B), ingredients (C), instructions (D).

The trigger function is idempotent — running it multiple times for the same row (e.g., Alembic re-applying the migration) is safe because `CREATE OR REPLACE FUNCTION` is used.

**Alembic migration skeleton** (`alembic/versions/0001_initial.py`):
```python
def upgrade():
    # ... CREATE TABLE recipes ...
    op.execute("""
        CREATE OR REPLACE FUNCTION update_recipe_search_vector() RETURNS TRIGGER AS $$
        BEGIN
          NEW.search_vector :=
            setweight(to_tsvector('english', coalesce(NEW.title, '')),       'A') ||
            setweight(to_tsvector('english', coalesce(NEW.description, '')), 'B') ||
            setweight(to_tsvector('english', coalesce((
              SELECT string_agg(coalesce(elem->>'name','') || ' ' || coalesce(elem->>'raw',''), ' ')
              FROM jsonb_array_elements(NEW.ingredients) AS elem), '')),     'C') ||
            setweight(to_tsvector('english', coalesce((
              SELECT string_agg(elem::text, ' ')
              FROM jsonb_array_elements_text(NEW.instructions) AS elem), '')), 'D');
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trig_recipe_search_vector
        BEFORE INSERT OR UPDATE ON recipes
        FOR EACH ROW EXECUTE FUNCTION update_recipe_search_vector();
    """)
    op.create_index("idx_recipes_search_vector", "recipes",
                    ["search_vector"], postgresql_using="gin")
```

**PBT-U1-09** verifies that after inserting a `RecipeOrm` with realistic JSONB ingredients, `search_vector @@ plainto_tsquery('english', ingredient_name)` is true for every ingredient name in the fixture.

---

## 12. Scan Streaming — Authenticated FileResponse (DP-U1-SCAN-01)

**Drives**: NFR-U1-ARC-01, SECURITY-08 (IDOR protection), TS-U1-09.

**Failure prevented**: Unauthorised access to scan images; IDOR (accessing a scan from a different recipe).

### Pattern

```python
@router.get("/api/recipes/{recipe_id}/scans/{scan_id}")
async def get_scan(
    recipe_id: UUID,
    scan_id: UUID,
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    scan = await session.get(RecipeScanOrm, scan_id)
    if scan is None or scan.recipe_id != recipe_id:
        raise HTTPException(status_code=404, detail="Scan not found")

    # Verify the parent recipe is accessible to this user
    recipe = await session.get(RecipeOrm, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404)
    if current_user.role != "ADMIN":
        # Viewers may only access scans for APPROVED, non-deleted recipes
        if recipe.processing_status != "APPROVED" or recipe.deleted_at is not None:
            raise HTTPException(status_code=404)
    else:
        # Admins can access scans regardless of processing_status,
        # but still get 404 on soft-deleted recipes unless they explicitly restore first
        if recipe.deleted_at is not None:
            raise HTTPException(status_code=404)

    return FileResponse(
        path=settings.storage_root / scan.storage_path,
        media_type=scan.mime_type,
    )
```

`settings.storage_root` is a `pathlib.Path` configured via `STORAGE_ROOT` env var (defaults to `/data/scans` inside the container, matching the U5 volume mount).

---

## Cross-Unit Obligations from this stage

| ID | Description | Status |
|---|---|---|
| X-U1-01 | Update U5 `infra/docker-compose.yml` backend-api healthcheck from `/health` → `/health/ready` | Applied below |
| BR-STATUS-08 | New state machine transition `PENDING → FAILED` (system-initiated, upload enqueue failure only) — add to `business-rules.md` BR-STATUS-01 | Noted; apply at code generation |

---

## Stage-Gate Checklist

Before U1 Code Generation proceeds:

- [ ] All 12 patterns have corresponding implementation tasks in the code generation plan.
- [ ] `RECIPE_ALLOWED_TRANSITIONS` frozenset includes `("PENDING", "FAILED")`.
- [ ] Upload handler (C-05) follows the commit-then-enqueue flow (DP-U1-UPLOAD-01).
- [ ] `IdempotencyGuard.check_and_reserve()` runs inside `session.begin()`.
- [ ] No `asyncio.create_task()` call in U1 source; code review gate item.
- [ ] `/health/ready` uses a direct `asyncpg.connect()` call, not the SQLAlchemy pool.
- [ ] `BodySizeMiddleware` passes multipart requests through; per-field size check is in the upload handler.
- [ ] `slowapi` limiter keys on `get_remote_address` (IP), not email.
- [ ] Alembic migration includes `update_recipe_search_vector` trigger function and GIN index.
- [ ] `RecipeScanOrm` includes `mime_type` column (applied in Functional Design domain-entities.md).
- [ ] U5 `infra/docker-compose.yml` healthcheck updated to `/health/ready` (X-U1-01).
