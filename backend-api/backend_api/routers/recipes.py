from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import UserOrm
from backend_api.db.session import get_session
from backend_api.services.auth_service import get_current_user, require_admin
from backend_api.services.recipe_service import (
    get_recipe_by_id,
    get_scan_file,
    restore_recipe,
    soft_delete_recipe,
)
from backend_api.services.review_service import (
    approve_recipe,
    patch_recipe,
    reject_recipe,
    reprocess_recipe,
)
from backend_api.services.search_service import browse_recipes, search_recipes
from backend_api.services.upload_service import upload_recipe

router = APIRouter()


@router.get("/recipes")
async def browse(
    cuisine: list[str] = Query(default=[]),
    dietary: list[str] = Query(default=[]),
    course: list[str] = Query(default=[]),
    season: list[str] = Query(default=[]),
    nonna_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await browse_recipes(
        current_user_id=current_user.user_id,
        session=session,
        cuisine=cuisine or None,
        dietary=dietary or None,
        course=course or None,
        season=season or None,
        nonna_only=nonna_only,
        page=page,
        page_size=page_size,
    )


@router.get("/search")
async def search(
    q: str = Query(..., min_length=1),
    cuisine: list[str] = Query(default=[]),
    dietary: list[str] = Query(default=[]),
    course: list[str] = Query(default=[]),
    season: list[str] = Query(default=[]),
    nonna_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await search_recipes(
        q=q,
        current_user_id=current_user.user_id,
        session=session,
        cuisine=cuisine or None,
        dietary=dietary or None,
        course=course or None,
        season=season or None,
        nonna_only=nonna_only,
        page=page,
        page_size=page_size,
    )


@router.post("/recipes/upload", status_code=202)
async def upload(
    files: list[UploadFile],
    is_nonna_recipe: bool = Form(default=False),
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    return await upload_recipe(
        files=files,
        is_nonna_recipe=is_nonna_recipe,
        uploaded_by_user_id=admin.user_id,
        session=session,
    )


@router.get("/recipes/{recipe_id}")
async def get_recipe(
    recipe_id: UUID,
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    recipe = await get_recipe_by_id(recipe_id, session, current_user.role)
    return recipe


@router.patch("/recipes/{recipe_id}")
async def patch(
    recipe_id: UUID,
    body: dict,
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    return await patch_recipe(recipe_id, admin.user_id, body, session)


@router.post("/recipes/{recipe_id}/approve")
async def approve(
    recipe_id: UUID,
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    return await approve_recipe(recipe_id, admin.user_id, session)


@router.post("/recipes/{recipe_id}/reject")
async def reject(
    recipe_id: UUID,
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    return await reject_recipe(recipe_id, admin.user_id, session)


@router.post("/recipes/{recipe_id}/reprocess")
async def reprocess(
    recipe_id: UUID,
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    return await reprocess_recipe(recipe_id, admin.user_id, session)


@router.delete("/recipes/{recipe_id}")
async def soft_delete(
    recipe_id: UUID,
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    recipe = await soft_delete_recipe(recipe_id, admin.user_id, session)
    return {"recipe_id": str(recipe.recipe_id), "processing_status": recipe.processing_status, "reprocessing_count": recipe.reprocessing_count}


@router.post("/recipes/{recipe_id}/restore")
async def restore(
    recipe_id: UUID,
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    recipe = await restore_recipe(recipe_id, admin.user_id, session)
    return {"recipe_id": str(recipe.recipe_id), "processing_status": recipe.processing_status, "reprocessing_count": recipe.reprocessing_count}


@router.get("/recipes/{recipe_id}/scans/{scan_id}")
async def stream_scan(
    recipe_id: UUID,
    scan_id: UUID,
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await get_scan_file(recipe_id, scan_id, current_user.role, session)
