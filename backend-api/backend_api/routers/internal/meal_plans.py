from datetime import datetime, timezone
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import AuditLogOrm, MealPlanOrm
from backend_api.db.session import get_session
from backend_api.domain.idempotency import IdempotencyGuard
from backend_api.domain.status_machine import transition_meal_plan
from backend_api.exceptions import IdempotencyConflictError
from backend_api.services.auth_service import require_internal_token
from backend_api.services.meal_plan_service import store_meal_plan_result

router = APIRouter()
log = structlog.get_logger()


@router.post("/meal-plans/{plan_id}/start", status_code=200)
async def meal_plan_start(
    plan_id: UUID,
    request: Request,
    _=Depends(require_internal_token),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(select(MealPlanOrm.processing_status).where(MealPlanOrm.plan_id == plan_id))
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Meal plan not found")
    current = row.processing_status
    if current == "PENDING":
        transition_meal_plan("PENDING", "IN_PROGRESS")
        now = datetime.now(tz=timezone.utc)
        await session.execute(
            update(MealPlanOrm).where(MealPlanOrm.plan_id == plan_id).values(processing_status="IN_PROGRESS", updated_at=now)
        )
        await session.commit()
        return {}
    if current == "IN_PROGRESS":
        return {}
    raise HTTPException(
        status_code=422,
        detail={"code": "VALIDATION_ERROR", "current_status": current, "reason": "resource is not in a startable state"},
    )


@router.post("/meal-plans/{plan_id}/result", status_code=201)
async def meal_plan_result(
    plan_id: UUID,
    request: Request,
    _=Depends(require_internal_token),
    session: AsyncSession = Depends(get_session),
):
    raw = await request.body()
    from shared_contracts.callbacks.meal_plan import MealPlanResult
    result_obj = MealPlanResult.model_validate_json(raw)
    await store_meal_plan_result(
        plan_id=plan_id,
        idempotency_key=result_obj.idempotency_key,
        plan_payload=result_obj.plan.model_dump(),
        plan_llm_version=result_obj.plan_llm_version,
        rag_retriever_version=result_obj.rag_retriever_version,
        candidate_recipe_ids=result_obj.candidate_recipe_ids,
        raw_payload=raw,
        session=session,
    )
    return {}


@router.post("/meal-plans/{plan_id}/failure", status_code=201)
async def meal_plan_failure(
    plan_id: UUID,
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
                target_id=plan_id,
                callback_type="meal_plan_failure",
                payload_bytes=raw,
            )
            transition_meal_plan("IN_PROGRESS", "FAILED")
            await session.execute(
                update(MealPlanOrm)
                .where(MealPlanOrm.plan_id == plan_id)
                .values(processing_status="FAILED", updated_at=now)
            )
            session.add(AuditLogOrm(
                entity_type="meal_plan", entity_id=plan_id,
                action="meal_plan_failed",
                changes={"error_code": failure.error_code, "attempts": failure.attempts},
                created_at=now,
            ))
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "IDEMPOTENCY_CONFLICT", "created_at": exc.original_created_at.isoformat()})
    log.info("meal_plan_failed", plan_id=str(plan_id), error_code=failure.error_code)
    return {}
