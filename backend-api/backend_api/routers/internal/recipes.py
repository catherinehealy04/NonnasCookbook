from datetime import datetime, timezone
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import AuditLogOrm, JobResultOrm, RecipeOrm
from backend_api.db.session import get_session
from backend_api.domain.idempotency import IdempotencyGuard
from backend_api.domain.status_machine import transition_recipe
from backend_api.exceptions import IdempotencyConflictError
from backend_api.services.auth_service import require_internal_token
from backend_api.services.embedding_service import store_embedding_result

router = APIRouter()
log = structlog.get_logger()


@router.post("/recipes/{recipe_id}/start", status_code=200)
async def recipe_start(
    recipe_id: UUID,
    request: Request,
    _=Depends(require_internal_token),
    session: AsyncSession = Depends(get_session),
):
    """PENDING → IN_PROGRESS (BR-STATUS-07: state table)."""
    result = await session.execute(select(RecipeOrm.processing_status).where(RecipeOrm.recipe_id == recipe_id))
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    current = row.processing_status
    if current == "PENDING":
        transition_recipe("PENDING", "IN_PROGRESS")
        now = datetime.now(tz=timezone.utc)
        await session.execute(
            update(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id).values(processing_status="IN_PROGRESS", updated_at=now)
        )
        await session.commit()
        return {}
    if current == "IN_PROGRESS":
        return {}  # idempotent no-op
    raise HTTPException(
        status_code=422,
        detail={"code": "VALIDATION_ERROR", "current_status": current, "reason": "resource is not in a startable state"},
    )


@router.post("/recipes/{recipe_id}/extraction-result", status_code=201)
async def extraction_result(
    recipe_id: UUID,
    request: Request,
    _=Depends(require_internal_token),
    session: AsyncSession = Depends(get_session),
):
    raw = await request.body()
    from shared_contracts.callbacks.extraction import ExtractionResult
    result_obj = ExtractionResult.model_validate_json(raw)
    structlog.contextvars.bind_contextvars(correlation_id=str(result_obj.correlation_id), recipe_id=str(recipe_id))

    guard = IdempotencyGuard(session)
    now = datetime.now(tz=timezone.utc)
    try:
        async with session.begin():
            await guard.check_and_reserve(
                idempotency_key=result_obj.idempotency_key,
                target_id=recipe_id,
                callback_type="extraction_result",
                payload_bytes=raw,
            )
            transition_recipe("IN_PROGRESS", "AWAITING_REVIEW")
            ext = result_obj.extracted
            await session.execute(
                update(RecipeOrm)
                .where(RecipeOrm.recipe_id == recipe_id)
                .values(
                    processing_status="AWAITING_REVIEW",
                    review_status="UNREVIEWED",
                    title=ext.title,
                    description=ext.description,
                    ingredients=[i.model_dump() for i in (ext.ingredients or [])],
                    instructions=ext.instructions or [],
                    cuisine=[l.model_dump() for l in (ext.cuisine or [])],
                    course=[l.model_dump() for l in (ext.course or [])],
                    dietary=[l.model_dump() for l in (ext.dietary or [])],
                    season=[l.model_dump() for l in (ext.season or [])],
                    servings=ext.servings,
                    cook_time_minutes=ext.cook_time_minutes,
                    prep_time_minutes=ext.prep_time_minutes,
                    overall_confidence=result_obj.confidence.overall_confidence,
                    confidence_report=result_obj.confidence.model_dump(),
                    classifier_version=result_obj.classifier_version,
                    extraction_llm_version=result_obj.extraction_llm_version,
                    updated_at=now,
                )
            )
            session.add(AuditLogOrm(
                entity_type="recipe", entity_id=recipe_id,
                action="extraction_complete", created_at=now,
            ))
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "IDEMPOTENCY_CONFLICT", "created_at": exc.original_created_at.isoformat()})
    log.info("extraction_complete", recipe_id=str(recipe_id))
    return {}


@router.post("/recipes/{recipe_id}/embedding", status_code=201)
async def embedding_result(
    recipe_id: UUID,
    request: Request,
    _=Depends(require_internal_token),
    session: AsyncSession = Depends(get_session),
):
    raw = await request.body()
    from shared_contracts.callbacks.embedding import EmbeddingResult
    result_obj = EmbeddingResult.model_validate_json(raw)
    await store_embedding_result(
        recipe_id=recipe_id,
        idempotency_key=result_obj.idempotency_key,
        embedding=result_obj.embedding,
        model_version=result_obj.model_version,
        raw_payload=raw,
        session=session,
    )
    return {}


@router.post("/recipes/{recipe_id}/failure", status_code=201)
async def recipe_failure(
    recipe_id: UUID,
    request: Request,
    _=Depends(require_internal_token),
    session: AsyncSession = Depends(get_session),
):
    raw = await request.body()
    from shared_contracts.callbacks.job_failure import JobFailure
    failure = JobFailure.model_validate_json(raw)
    guard = IdempotencyGuard(session)
    now = datetime.now(tz=timezone.utc)
    try:
        async with session.begin():
            await guard.check_and_reserve(
                idempotency_key=failure.idempotency_key,
                target_id=recipe_id,
                callback_type="extraction_failure",
                payload_bytes=raw,
            )
            transition_recipe("IN_PROGRESS", "FAILED")
            await session.execute(
                update(RecipeOrm)
                .where(RecipeOrm.recipe_id == recipe_id)
                .values(processing_status="FAILED", updated_at=now)
            )
            session.add(AuditLogOrm(
                entity_type="recipe", entity_id=recipe_id,
                action="extraction_failed",
                changes={"error_code": failure.error_code, "attempts": failure.attempts},
                created_at=now,
            ))
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "IDEMPOTENCY_CONFLICT", "created_at": exc.original_created_at.isoformat()})
    log.info("recipe_extraction_failed", recipe_id=str(recipe_id), error_code=failure.error_code)
    return {}
