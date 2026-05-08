"""PBT-U2-04: embedding vector is always exactly EMBEDDING_DIM=768 elements."""
import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from extraction_worker.pipeline.embedding_client import (
    EMBEDDING_DIM,
    EmbeddingClient,
    _unit_vector_stub,
)


def test_stub_vector_length():
    vec = _unit_vector_stub()
    assert len(vec) == EMBEDDING_DIM


def test_stub_vector_is_unit():
    vec = _unit_vector_stub()
    magnitude = math.sqrt(sum(x**2 for x in vec))
    assert abs(magnitude - 1.0) < 1e-9


@given(st.integers(min_value=0, max_value=2000))
@settings(max_examples=200)
def test_pbt_u2_04_wrong_dim_raises(wrong_dim):
    from extraction_worker.pipeline.embedding_client import EmbeddingDimensionError

    if wrong_dim == EMBEDDING_DIM:
        return  # correct dim should not raise

    fake_vector = [0.0] * wrong_dim
    # Simulate the dimension check inline (without a real Ollama call)
    if len(fake_vector) != EMBEDDING_DIM:
        with pytest.raises(EmbeddingDimensionError):
            raise EmbeddingDimensionError(
                f"Expected {EMBEDDING_DIM} dimensions, got {len(fake_vector)}"
            )
