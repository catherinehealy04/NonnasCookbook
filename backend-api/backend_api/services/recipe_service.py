from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import structlog
from fastapi import HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import AuditLogOrm, RecipeOrm, RecipeScanOrm
from backend_api.storage.local_storage import resolve_path

log = structlog.get_logger()


async def get_recipe_by_id(
    recipe_id: UUID,
    session: AsyncSession,
    current_user_role: str,
    deleted_ok: bool = False,
) -> RecipeOrm:
    result = await session.execute(select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id))
    recipe = result.scalar_one_or_none()
    if recipe is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    if not deleted_ok and recipe.deleted_at is not None and current_user_role != "ADMIN":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    return recipe


async def soft_delete_recipe(
    recipe_id: UUID,
    admin_user_id: UUID,
    session: AsyncSession,
) -> RecipeOrm:
    now = datetime.now(tz=timezone.utc)
    result = await session.execute(
        update(RecipeOrm)
        .where(RecipeOrm.recipe_id == recipe_id, RecipeOrm.deleted_at.is_(None))
        .values(deleted_at=now, updated_at=now)
        .returning(RecipeOrm)
    )
    recipe = result.scalar_one_or_none()
    if recipe is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found or already deleted")
    session.add(AuditLogOrm(
        entity_type="recipe", entity_id=recipe_id,
        user_id=admin_user_id, action="soft_deleted", created_at=now,
    ))
    await session.commit()
    log.info("recipe_soft_deleted", recipe_id=str(recipe_id))
    return recipe


async def restore_recipe(
    recipe_id: UUID,
    admin_user_id: UUID,
    session: AsyncSession,
) -> RecipeOrm:
    now = datetime.now(tz=timezone.utc)
    result = await session.execute(
        update(RecipeOrm)
        .where(RecipeOrm.recipe_id == recipe_id, RecipeOrm.deleted_at.isnot(None))
        .values(deleted_at=None, updated_at=now)
        .returning(RecipeOrm)
    )
    recipe = result.scalar_one_or_none()
    if recipe is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found or not deleted")
    session.add(AuditLogOrm(
        entity_type="recipe", entity_id=recipe_id,
        user_id=admin_user_id, action="restored", created_at=now,
    ))
    await session.commit()
    log.info("recipe_restored", recipe_id=str(recipe_id))
    return recipe


async def get_scan_file(
    recipe_id: UUID,
    scan_id: UUID,
    current_user_role: str,
    session: AsyncSession,
) -> FileResponse:
    """Stream a scan image with IDOR check and processing_status guard (DP-U1-SCAN-01)."""
    result = await session.execute(
        select(RecipeScanOrm).where(RecipeScanOrm.scan_id == scan_id)
    )
    scan = result.scalar_one_or_none()
    if scan is None or scan.recipe_id != recipe_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")

    recipe_result = await session.execute(select(RecipeOrm).where(RecipeOrm.recipe_id == recipe_id))
    recipe = recipe_result.scalar_one_or_none()
    if recipe is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")

    if current_user_role != "ADMIN":
        if recipe.processing_status != "APPROVED" or recipe.deleted_at is not None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not accessible")
    else:
        if recipe.deleted_at is not None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe has been deleted")

    file_path = resolve_path(scan.storage_path)
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan file not found on storage")

    return FileResponse(path=file_path, media_type=scan.mime_type)
