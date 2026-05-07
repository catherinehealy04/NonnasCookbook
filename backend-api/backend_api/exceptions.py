from datetime import datetime
from uuid import UUID


class IdempotencyConflictError(Exception):
    def __init__(self, original_created_at: datetime) -> None:
        self.original_created_at = original_created_at
        super().__init__(f"Idempotency conflict: already processed at {original_created_at}")


class InvalidTransitionError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)


class ConcurrentModificationError(Exception):
    def __init__(self, entity_id: UUID) -> None:
        self.entity_id = entity_id
        super().__init__(f"Concurrent modification detected for entity {entity_id}")


class EnqueueError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)


class StorageError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
