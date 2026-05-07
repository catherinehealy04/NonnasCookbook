from datetime import datetime, timezone
from uuid import UUID, uuid4

import structlog
from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.clients.redis_client import enqueue_job
from backend_api.db.models import AuditLogOrm, RecipeOrm, RecipeScanOrm
from backend_api.domain.status_machine import transition_recipe
from backend_api.exceptions import EnqueueError, StorageError
from backend_api.storage.local_storage import validate_upload_files, write_scans
from backend_api.settings import get_settings

log = structlog.get_logger()


async def upload_recipe(
    files: list[UploadFile],
    is_nonna_recipe: bool,
    uploaded_by_user_id: UUID,
    session: AsyncSession,
) -> dict:
    """
    Upload flow (DP-U1-UPLOAD-01):
    1. Validate files
    2. Write to storage (outside transaction)
    3. INSERT recipe + scan rows (commit)
    4. Enqueue ExtractionJob (after commit)
    5. On enqueue failure: PENDING→FAILED + audit + 503
    """
    settings = get_settings()

    # Step 1 — validate
    try:
        validate_upload_files(files, settings.max_upload_files)
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))

    # Step 2 — write files to storage
    scan_data = await write_scans(files)  # list of (storage_path, mime_type)

    # Step 3 — DB transaction
    now = datetime.now(tz=timezone.utc)
    recipe = RecipeOrm(
        processing_status="PENDING",
        is_nonna_recipe=is_nonna_recipe,
        created_by_user_id=uploaded_by_user_id,
        ingredients=[],
        instructions=[],
        cuisine=[],
        course=[],
        dietary=[],
        season=[],
        created_at=now,
        updated_at=now,
    )
    session.add(recipe)
    await session.flush()

    for idx, (storage_path, mime_type) in enumerate(scan_data):
        session.add(RecipeScanOrm(
            recipe_id=recipe.recipe_id,
            storage_path=storage_path,
            mime_type=mime_type,
            sort_order=idx,
            uploaded_by_user_id=uploaded_by_user_id,
            uploaded_at=now,
        ))

    session.add(AuditLogOrm(
        entity_type="recipe", entity_id=recipe.recipe_id,
        user_id=uploaded_by_user_id, action="uploaded",
        changes={"file_count": len(files), "is_nonna_recipe": is_nonna_recipe},
        created_at=now,
    ))
    await session.commit()
    recipe_id = recipe.recipe_id
    log.info("recipe_uploaded", recipe_id=str(recipe_id))

    # Step 4 — enqueue ExtractionJob
    from shared_contracts.jobs.extraction import ExtractionJob
    job = ExtractionJob(
        job_id=uuid4(),
        idempotency_key=uuid4(),
        recipe_id=recipe_id,
        scan_paths=[sp for sp, _ in scan_data],
        requested_by_user_id=uploaded_by_user_id,
        requested_at=now,
        attempt=1,
        correlation_id=uuid4(),
    )
    try:
        await enqueue_job("extraction", job.model_dump_json())
    except Exception as exc:
        # Step 5 — enqueue failure: PENDING→FAILED (BR-STATUS-08, DP-U1-UPLOAD-01)
        log.critical("extraction_enqueue_failed", recipe_id=str(recipe_id), error=str(exc))
        fail_now = datetime.now(tz=timezone.utc)
        from sqlalchemy import update
        from backend_api.db.models import RecipeOrm as _RecipeOrm
        async with session.begin():
            await session.execute(
                update(_RecipeOrm)
                .where(_RecipeOrm.recipe_id == recipe_id, _RecipeOrm.processing_status == "PENDING")
                .values(processing_status="FAILED", updated_at=fail_now)
            )
            session.add(AuditLogOrm(
                entity_type="recipe", entity_id=recipe_id,
                user_id=uploaded_by_user_id, action="enqueue_failed",
                changes={"error": str(exc)},
                created_at=fail_now,
            ))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Extraction queue unavailable; recipe marked FAILED. Use /reprocess to retry once Redis recovers.",
        )

    return {"recipe_id": str(recipe_id), "status": "PENDING"}
