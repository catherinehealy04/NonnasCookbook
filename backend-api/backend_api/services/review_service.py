from datetime import datetime, timezone
from uuid import UUID, uuid4

import structlog
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.clients.redis_client import enqueue_job
from backend_api.db.models import AuditLogOrm, RecipeOrm
from backend_api.domain.status_machine import transition_recipe

log = structlog.get_logger()

_REQUIRED_FOR_APPROVAL = ["title", "ingredients", "instructions"]


async def approve_recipe(
    recipe_id: UUID,
    admin_user_id: UUID,
    session: AsyncSession,
) -> dict:
    """
    Approve a recipe (BR-APPROVE-01..03).
    Returns {recipe_id, processing_status, reprocessing_count, warnings}.
    """
    now = datetime.now(tz=timezone.utc)
    async with session.begin():
        result = await session.execute(
            select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id).with_for_update()
        )
        recipe = result.scalar_one_or_none()
        if recipe is None:
            raise HTTPException(status_code=404, detail="Recipe not found")
        if recipe.processing_status != "AWAITING_REVIEW":
            raise HTTPException(status_code=422, detail=f"Cannot approve recipe in status {recipe.processing_status!r}")

        # BR-APPROVE-01: pre-approval validation
        failures = []
        if not recipe.title or not recipe.title.strip():
            failures.append("title")
        if not recipe.ingredients:
            failures.append("ingredients")
        if not recipe.instructions:
            failures.append("instructions")
        if failures:
            raise HTTPException(
                status_code=409,
                detail={"code": "VALIDATION_ERROR", "fields": failures},
            )

        transition_recipe("AWAITING_REVIEW", "APPROVED")
        await session.execute(
            update(RecipeOrm)
            .where(RecipeOrm.recipe_id == recipe_id)
            .values(
                processing_status="APPROVED",
                review_status="APPROVED",
                approved_by_user_id=admin_user_id,
                approved_at=now,
                updated_at=now,
            )
        )
        session.add(AuditLogOrm(
            entity_type="recipe", entity_id=recipe_id,
            user_id=admin_user_id, action="approved", created_at=now,
        ))

    log.info("recipe_approved", recipe_id=str(recipe_id))

    # BR-APPROVE-03: enqueue embedding refresh (non-blocking)
    warnings: list[str] = []
    from shared_contracts.jobs.embedding import EmbeddingRefreshJob
    embed_job = EmbeddingRefreshJob(
        job_id=uuid4(),
        idempotency_key=uuid4(),
        recipe_id=recipe_id,
        approved_content=_build_content(recipe),
        requested_by_user_id=admin_user_id,
        requested_at=now,
        attempt=1,
        correlation_id=uuid4(),
    )
    try:
        await enqueue_job("embedding", embed_job.model_dump_json())
    except Exception as exc:
        log.warning("embedding_enqueue_failed", recipe_id=str(recipe_id), error=str(exc))
        async with session.begin():
            session.add(AuditLogOrm(
                entity_type="recipe", entity_id=recipe_id,
                user_id=admin_user_id, action="embedding_enqueue_failed",
                changes={"error": str(exc)}, created_at=datetime.now(tz=timezone.utc),
            ))
        warnings.append(f"Embedding refresh could not be queued: {exc}. Recipe is still approved.")

    result = await session.execute(select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id))
    recipe = result.scalar_one()
    return {
        "recipe_id": str(recipe.recipe_id),
        "processing_status": recipe.processing_status,
        "reprocessing_count": recipe.reprocessing_count,
        "warnings": warnings,
    }


async def reject_recipe(
    recipe_id: UUID,
    admin_user_id: UUID,
    session: AsyncSession,
) -> dict:
    now = datetime.now(tz=timezone.utc)
    async with session.begin():
        result = await session.execute(
            select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id).with_for_update()
        )
        recipe = result.scalar_one_or_none()
        if recipe is None:
            raise HTTPException(status_code=404, detail="Recipe not found")
        if recipe.processing_status != "AWAITING_REVIEW":
            raise HTTPException(status_code=422, detail=f"Cannot reject recipe in status {recipe.processing_status!r}")
        transition_recipe("AWAITING_REVIEW", "REJECTED")
        await session.execute(
            update(RecipeOrm)
            .where(RecipeOrm.recipe_id == recipe_id)
            .values(processing_status="REJECTED", review_status="REJECTED", updated_at=now)
        )
        session.add(AuditLogOrm(
            entity_type="recipe", entity_id=recipe_id,
            user_id=admin_user_id, action="rejected", created_at=now,
        ))
    log.info("recipe_rejected", recipe_id=str(recipe_id))
    result = await session.execute(select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id))
    recipe = result.scalar_one()
    return {"recipe_id": str(recipe_id), "processing_status": recipe.processing_status, "reprocessing_count": recipe.reprocessing_count}


async def reprocess_recipe(
    recipe_id: UUID,
    admin_user_id: UUID,
    session: AsyncSession,
) -> dict:
    """Transition REJECTED/FAILED → PENDING, increment reprocessing_count, enqueue new ExtractionJob."""
    now = datetime.now(tz=timezone.utc)
    async with session.begin():
        result = await session.execute(
            select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id).with_for_update()
        )
        recipe = result.scalar_one_or_none()
        if recipe is None:
            raise HTTPException(status_code=404, detail="Recipe not found")
        if recipe.processing_status not in ("REJECTED", "FAILED"):
            raise HTTPException(status_code=422, detail=f"Cannot reprocess recipe in status {recipe.processing_status!r}")
        transition_recipe(recipe.processing_status, "PENDING")
        await session.execute(
            update(RecipeOrm)
            .where(RecipeOrm.recipe_id == recipe_id)
            .values(
                processing_status="PENDING",
                reprocessing_count=RecipeOrm.reprocessing_count + 1,
                review_status=None,
                updated_at=now,
            )
        )
        session.add(AuditLogOrm(
            entity_type="recipe", entity_id=recipe_id,
            user_id=admin_user_id, action="reprocessed", created_at=now,
        ))

    # Enqueue new ExtractionJob
    from sqlalchemy import select as _select
    from backend_api.db.models import RecipeScanOrm
    scans_result = await session.execute(
        _select(RecipeScanOrm).where(RecipeScanOrm.recipe_id == recipe_id).order_by(RecipeScanOrm.sort_order)
    )
    scan_paths = [s.storage_path for s in scans_result.scalars().all()]

    from shared_contracts.jobs.extraction import ExtractionJob
    job = ExtractionJob(
        job_id=uuid4(),
        idempotency_key=uuid4(),
        recipe_id=recipe_id,
        scan_paths=scan_paths,
        requested_by_user_id=admin_user_id,
        requested_at=now,
        attempt=1,
        correlation_id=uuid4(),
    )
    await enqueue_job("extraction", job.model_dump_json())
    log.info("recipe_reprocessed", recipe_id=str(recipe_id))

    result = await session.execute(select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id))
    recipe = result.scalar_one()
    return {"recipe_id": str(recipe_id), "processing_status": recipe.processing_status, "reprocessing_count": recipe.reprocessing_count}


async def patch_recipe(
    recipe_id: UUID,
    admin_user_id: UUID,
    patch_data: dict,
    session: AsyncSession,
) -> RecipeOrm:
    """Partial update — only non-None fields in patch_data are applied."""
    now = datetime.now(tz=timezone.utc)
    updates = {k: v for k, v in patch_data.items() if v is not None}
    if not updates:
        result = await session.execute(select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id))
        return result.scalar_one_or_none()
    updates["updated_at"] = now
    changes = {k: v for k, v in updates.items() if k != "updated_at"}
    async with session.begin():
        result = await session.execute(
            update(RecipeOrm)
            .where(RecipeOrm.recipe_id == recipe_id)
            .values(**updates)
            .returning(RecipeOrm)
        )
        recipe = result.scalar_one_or_none()
        if recipe is None:
            raise HTTPException(status_code=404, detail="Recipe not found")
        if recipe.processing_status == "AWAITING_REVIEW":
            await session.execute(
                update(RecipeOrm)
                .where(RecipeOrm.recipe_id == recipe_id)
                .values(review_status="EDITED")
            )
        session.add(AuditLogOrm(
            entity_type="recipe", entity_id=recipe_id,
            user_id=admin_user_id, action="field_edited",
            changes=changes, created_at=now,
        ))
    return recipe


def _build_content(recipe: RecipeOrm) -> str:
    parts = [recipe.title or ""]
    if recipe.description:
        parts.append(recipe.description)
    for ing in (recipe.ingredients or []):
        if isinstance(ing, dict):
            parts.append(ing.get("name", ""))
    for step in (recipe.instructions or []):
        if isinstance(step, str):
            parts.append(step)
    return " ".join(p for p in parts if p)
