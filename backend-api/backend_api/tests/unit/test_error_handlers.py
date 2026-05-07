"""PBT-04: every non-2xx response validates as ErrorResponse.
PBT-05: ErrorCode → HTTP status mapping.
"""
from shared_contracts.public.error import ErrorResponse, ErrorCode
from shared_contracts._internal.maps import HTTP_STATUS_TO_ERROR_CODE


def test_error_response_shape(client):
    """GET a non-existent path → 404, body must validate as ErrorResponse."""
    resp = client.get("/api/nonexistent-path-xyz")
    assert resp.status_code == 404
    body = resp.json()
    # Must parse as ErrorResponse shape
    er = ErrorResponse(**body)
    assert er.code is not None
    assert er.message is not None


def test_error_response_on_validation_error(client):
    """POST with missing required fields → 422, body must validate as ErrorResponse."""
    resp = client.post("/api/auth/login", json={})
    assert resp.status_code == 422
    er = ErrorResponse(**resp.json())
    assert er.code == ErrorCode.VALIDATION_ERROR


def test_error_code_status_map_coverage():
    """PBT-05: all values in HTTP_STATUS_TO_ERROR_CODE map to a valid ErrorCode."""
    for http_status, code in HTTP_STATUS_TO_ERROR_CODE.items():
        assert isinstance(http_status, int)
        assert isinstance(code, ErrorCode)
