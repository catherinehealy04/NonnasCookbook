from datetime import datetime, timezone
from math import ceil
from uuid import UUID, uuid4

import structlog
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.clients.redis_client import enqueue_job
from backend_api.db.models import AuditLogOrm, MealPlanOrm
from backend_api.domain.idempotency import IdempotencyGuard
from backend_api.domain.status_machine import transition_meal_plan
from backend_api.exceptions import IdempotencyConflictError

log = structlog.get_logger()


async def create_meal_plan(
    user_id: UUID,
    plan_request: dict,
    session: AsyncSession,
) -> dict:
    now = datetime.now(tz=timezone.utc)
    plan = MealPlanOrm(
        user_id=user_id,
        processing_status="PENDING",
        plan_type=plan_request["plan_type"],
        target_days=plan_request["target_days"],
        servings_per_meal=plan_request["servings_per_meal"],
        dietary_filters=plan_request.get("dietary_filters", []),
        cuisine_preferences=plan_request.get("cuisine_preferences", []),
        exclude_recipe_ids=plan_request.get("exclude_recipe_ids", []),
        notes=plan_request.get("notes"),
        created_at=now,
        updated_at=now,
    )
    session.add(plan)
    session.add(AuditLogOrm(
        entity_type="meal_plan", entity_id=plan.plan_id,
        user_id=user_id, action="meal_plan_created", created_at=now,
    ))
    await session.commit()

    from shared_contracts.jobs.meal_plan import MealPlanJob
    from shared_contracts.public.meal_plan import PlanRequest
    job = MealPlanJob(
        job_id=uuid4(),
        idempotency_key=uuid4(),
        plan_id=plan.plan_id,
        request=PlanRequest(**plan_request),
        requested_by_user_id=user_id,
        requested_at=now,
        attempt=1,
        correlation_id=uuid4(),
    )
    await enqueue_job("meal_plan", job.model_dump_json())
    return {"plan_id": str(plan.plan_id), "status": "PENDING", "created_at": now.isoformat()}


async def get_meal_plan(plan_id: UUID, user_id: UUID, session: AsyncSession) -> dict:
    result = await session.execute(
        select(MealPlanOrm).where(MealPlanOrm.plan_id == plan_id, MealPlanOrm.user_id == user_id)
    )
    plan = result.scalar_one_or_none()
    if plan is None:
        raise HTTPException(status_code=404, detail="Meal plan not found")

    if plan.processing_status in ("PENDING", "IN_PROGRESS"):
        return {"plan_id": str(plan.plan_id), "status": plan.processing_status, "created_at": plan.created_at.isoformat()}
    if plan.processing_status == "FAILED":
        return {"plan_id": str(plan.plan_id), "status": "FAILED", "created_at": plan.created_at.isoformat()}

    # APPROVED: construct MealPlan CP-Public from stored payload (BR-MEAL-03)
    from shared_contracts.public.meal_plan import MealPlan
    meal_plan = MealPlan(
        plan_id=plan.plan_id,
        request=plan.plan_data.get("request", {}),  # type: ignore[arg-type]
        days=plan.plan_data.get("days", []),         # type: ignore[arg-type]
        shopping_list=plan.plan_data.get("shopping_list", {}),  # type: ignore[arg-type]
        generated_at=plan.plan_data.get("generated_at", plan.updated_at.isoformat()),
        plan_llm_version=plan.plan_llm_version or "",
    )
    return meal_plan.model_dump(mode="json", by_alias=True)


async def list_meal_plans(user_id: UUID, session: AsyncSession, page: int = 1, page_size: int = 20) -> dict:
    from sqlalchemy import func
    total_result = await session.execute(
        select(func.count()).select_from(MealPlanOrm).where(MealPlanOrm.user_id == user_id)
    )
    total = total_result.scalar_one()
    result = await session.execute(
        select(MealPlanOrm)
        .where(MealPlanOrm.user_id == user_id)
        .order_by(MealPlanOrm.created_at.desc())
        .limit(page_size).offset((page - 1) * page_size)
    )
    plans = result.scalars().all()
    return {
        "items": [{"plan_id": str(p.plan_id), "status": p.processing_status, "plan_type": p.plan_type, "created_at": p.created_at.isoformat()} for p in plans],
        "total_count": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if page_size else 0,
    }


async def store_meal_plan_result(
    plan_id: UUID,
    idempotency_key: UUID,
    plan_payload: dict,
    plan_llm_version: str,
    rag_retriever_version: str,
    candidate_recipe_ids: list[UUID],
    raw_payload: bytes,
    session: AsyncSession,
) -> None:
    now = datetime.now(tz=timezone.utc)
    guard = IdempotencyGuard(session)
    try:
        async with session.begin():
            await guard.check_and_reserve(
                idempotency_key=idempotency_key,
                target_id=plan_id,
                callback_type="meal_plan_result",
                payload_bytes=raw_payload,
            )
            transition_meal_plan("IN_PROGRESS", "APPROVED")
            await session.execute(
                update(MealPlanOrm)
                .where(MealPlanOrm.plan_id == plan_id)
                .values(
                    processing_status="APPROVED",
                    plan_data=plan_payload,
                    plan_llm_version=plan_llm_version,
                    rag_retriever_version=rag_retriever_version,
                    candidate_recipe_ids=[str(r) for r in candidate_recipe_ids],
                    updated_at=now,
                )
            )
            session.add(AuditLogOrm(
                entity_type="meal_plan", entity_id=plan_id,
                action="meal_plan_complete", created_at=now,
            ))
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "IDEMPOTENCY_CONFLICT", "created_at": exc.original_created_at.isoformat()},
        )
    log.info("meal_plan_result_stored", plan_id=str(plan_id))
