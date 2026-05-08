"""Settings validation unit tests."""
import pytest
from pydantic import ValidationError

from extraction_worker.settings import Settings


class TestSettings:
    def test_defaults_are_stub_mode(self):
        s = Settings()
        assert s.model_mode == "stub"
        assert s.worker_concurrency == 1
        assert s.max_job_retries == 3
        assert s.health_port == 8092
        assert s.health_bind == "127.0.0.1"

    def test_invalid_model_mode_rejected(self):
        with pytest.raises(ValidationError):
            Settings(model_mode="invalid")

    def test_custom_values_accepted(self):
        s = Settings(
            model_mode="strict",
            worker_concurrency=2,
            max_pdf_pages=5,
            classifier_threshold=0.7,
        )
        assert s.model_mode == "strict"
        assert s.worker_concurrency == 2
        assert s.max_pdf_pages == 5
        assert s.classifier_threshold == 0.7
