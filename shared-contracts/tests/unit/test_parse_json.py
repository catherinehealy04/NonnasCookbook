"""parse_json correctness tests (DP-U0-PERF-01).

PBT-13 covers the property-style round-trip across every cross-process model;
this file pins the contract on a small fixture model:
  - happy path returns the typed instance,
  - malformed JSON raises ContractValidationError (NOT pydantic.ValidationError),
  - schema-violating JSON raises ContractValidationError with structured
    `errors` carrying the field path.
"""
from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from shared_contracts.errors import ContractValidationError, ErrorCode
from shared_contracts.parse import parse_json


class _Demo(BaseModel):
    x: int
    y: str


def test_happy_path() -> None:
    inst = parse_json(b'{"x": 1, "y": "hello"}', _Demo)
    assert inst == _Demo(x=1, y="hello")


def test_malformed_json_raises_contract_validation_error() -> None:
    with pytest.raises(ContractValidationError) as info:
        parse_json(b"{not json", _Demo)
    assert info.value.code is ErrorCode.CONTRACT_VALIDATION
    assert info.value.model_name == "_Demo"
    assert not isinstance(info.value, ValidationError)


def test_schema_violating_json_raises_contract_validation_error() -> None:
    with pytest.raises(ContractValidationError) as info:
        parse_json(b'{"x": "not-an-int", "y": "ok"}', _Demo)
    cve = info.value
    assert cve.code is ErrorCode.CONTRACT_VALIDATION
    assert cve.model_name == "_Demo"
    assert any("x" in err["loc"] for err in cve.errors)
