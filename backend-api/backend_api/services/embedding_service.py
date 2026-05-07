from datetime import datetime, timezone
from uuid import UUID

import structlog
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import AuditLogOrm, RecipeEmbeddingOrm
from backend_api.domain.idempotency import IdempotencyGuard
from backend_api.exceptions import IdempotencyConflictError

log = structlog.get_logger()
EMBEDDING_DIM = 768


async def store_embedding_result(
    recipe_id: UUID,
    idempotency_key: UUID,
    embedding: list[float],
    model_version: str,
    raw_payload: bytes,
    session: AsyncSession,
) -> None:
    if len(embedding) != EMBEDDING_DIM:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Embedding dimension mismatch: expected {EMBEDDING_DIM}, got {len(embedding)}",
        )
    now = datetime.now(tz=timezone.utc)
    guard = IdempotencyGuard(session)
    try:
        async with session.begin():
            await guard.check_and_reserve(
                idempotency_key=idempotency_key,
                target_id=recipe_id,
                callback_type="embedding_result",
                payload_bytes=raw_payload,
            )
            session.add(RecipeEmbeddingOrm(
                recipe_id=recipe_id,
                embedding=embedding,
                model_version=model_version,
                created_at=now,
            ))
            session.add(AuditLogOrm(
                entity_type="recipe", entity_id=recipe_id,
                action="embedding_stored",
                changes={"model_version": model_version},
                created_at=now,
            ))
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "IDEMPOTENCY_CONFLICT",
                "created_at": exc.original_created_at.isoformat(),
            },
        )
    log.info("embedding_stored", recipe_id=str(recipe_id), model_version=model_version)
