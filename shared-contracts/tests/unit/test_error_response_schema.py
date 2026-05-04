"""ErrorResponse JSON Schema sanity check (LC-U0-04, DP-U0-ERR-02).

`ErrorResponse.code` is typed as `ErrorCode` (a StrEnum); Pydantic v2 expands
the enum into JSON Schema as `enum: [...]`. Verify every ErrorCode member is
present so OpenAPI consumers see the closed set.
"""
from __future__ import annotations

from shared_contracts.errors import ErrorCode, ErrorResponse


def test_error_response_schema_includes_every_error_code() -> None:
    schema = ErrorResponse.model_json_schema()

    # Pydantic v2 emits referenced enums under `$defs/<name>`.
    code_def = schema["$defs"]["ErrorCode"]
    enum_values = set(code_def["enum"])

    expected = {member.value for member in ErrorCode}
    assert enum_values == expected


def test_error_response_field_names_are_camel_case_on_wire() -> None:
    """PublicAPIModel converts snake_case to camelCase via alias_generator."""
    payload = ErrorResponse(
        code=ErrorCode.NOT_FOUND,
        message="missing",
        request_id="req-123",
        details=None,
    )
    dumped = payload.model_dump(by_alias=True)
    assert "requestId" in dumped
    assert "request_id" not in dumped
