"""Hypothesis profiles for U0 property tests.

  * `dev` — 50 examples, fast feedback during local iteration.
  * `ci` — 100 examples, default in `fast` CI.
  * `nightly` — 1000 examples, used by the scheduled nightly job.

Choose via `HYPOTHESIS_PROFILE=ci pytest tests/property` (the default profile
is `dev`).
"""
from __future__ import annotations

import os

from hypothesis import HealthCheck, Verbosity, settings


settings.register_profile("dev", max_examples=50, verbosity=Verbosity.normal)
settings.register_profile(
    "ci",
    max_examples=100,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "nightly",
    max_examples=1000,
    suppress_health_check=[HealthCheck.too_slow],
    deadline=None,
)

settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))
