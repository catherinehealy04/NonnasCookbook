import uuid
from pathlib import Path

import aiofiles
from fastapi import UploadFile

from backend_api.exceptions import StorageError
from backend_api.settings import get_settings

ALLOWED_MIME_TYPES = frozenset({
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/pdf",
})


def validate_upload_files(files: list[UploadFile], max_files: int) -> None:
    """Validate file count and MIME types. Raises StorageError on failure."""
    if not files:
        raise StorageError("At least one file is required")
    if len(files) > max_files:
        raise StorageError(f"Too many files: maximum is {max_files}")
    for f in files:
        if f.content_type not in ALLOWED_MIME_TYPES:
            raise StorageError(
                f"Unsupported file type: {f.content_type!r}. "
                f"Allowed: {', '.join(sorted(ALLOWED_MIME_TYPES))}"
            )


async def write_scans(files: list[UploadFile]) -> list[tuple[str, str]]:
    """
    Write uploaded scan files to the storage root.
    Returns list of (relative_storage_path, mime_type) tuples in sort order.
    Files may be orphaned if the subsequent DB transaction fails — a storage
    audit tool handles cleanup (documented in deployment-architecture.md).
    """
    settings = get_settings()
    results: list[tuple[str, str]] = []
    for idx, upload_file in enumerate(files):
        ext = _ext_for_mime(upload_file.content_type)
        filename = f"{uuid.uuid4()}{ext}"
        abs_path = settings.storage_root / filename
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        content = await upload_file.read()
        async with aiofiles.open(abs_path, "wb") as f:
            await f.write(content)
        results.append((filename, upload_file.content_type))
    return results


def resolve_path(storage_path: str) -> Path:
    """Resolve a relative storage path to an absolute filesystem path."""
    settings = get_settings()
    return settings.storage_root / storage_path


def _ext_for_mime(mime_type: str | None) -> str:
    return {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "application/pdf": ".pdf",
    }.get(mime_type or "", "")
