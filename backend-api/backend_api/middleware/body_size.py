import structlog
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from shared_contracts.public.error import ErrorCode, ErrorResponse


class BodySizeMiddleware(BaseHTTPMiddleware):
    """
    Rejects non-multipart request bodies larger than max_bytes (NFR-U1-SEC-01).
    Multipart uploads are passed through; the upload handler enforces its own limit.
    Returns an ErrorResponse-shaped 413 body (PBT-04 compliance).
    """

    def __init__(self, app, max_bytes: int) -> None:
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next) -> Response:
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("multipart/"):
            return await call_next(request)

        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > self.max_bytes:
            return JSONResponse(
                status_code=413,
                content=ErrorResponse(
                    code=ErrorCode.VALIDATION_ERROR,
                    message="Request body too large",
                    details={
                        "max_bytes": self.max_bytes,
                        "content_length": int(content_length),
                    },
                    request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
                ).model_dump(mode="json"),
            )
        return await call_next(request)
