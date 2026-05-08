"""ClassifierService — U6 loader API in executor, stub mode (BR-U2-CLASS-01..05)."""
from __future__ import annotations

import asyncio
import dataclasses
from concurrent.futures import ThreadPoolExecutor

import structlog

log = structlog.get_logger(__name__)


@dataclasses.dataclass
class CategoryPredictions:
    """Worker-internal classification result."""

    meal_types: dict[str, float]
    cuisines: dict[str, float]
    dietary_labels: dict[str, float]
    overall_confidence: float


_STUB_PREDICTIONS = CategoryPredictions(
    meal_types={"main": 0.92},
    cuisines={"italian": 0.95},
    dietary_labels={"vegetarian": 0.88},
    overall_confidence=0.917,
)


class ClassifierService:
    def __init__(
        self,
        executor: ThreadPoolExecutor,
        model_mode: str,
        classifier_version: str,
        artefacts_path: str,
        classifier_threshold: float,
    ) -> None:
        self._executor = executor
        self._model_mode = model_mode
        self._classifier_version = classifier_version
        self._artefacts_path = artefacts_path
        self._threshold = classifier_threshold
        self._classifier = None
        self._loaded = False

    def load(self) -> None:
        """Load classifier artefact at startup (BR-U2-CLASS-01).

        In stub mode this is a no-op. In strict mode raises if artefact missing.
        """
        if self._model_mode == "stub":
            self._loaded = True
            return
        try:
            import ml_artefacts  # type: ignore[import]
            self._classifier = ml_artefacts.load_classifier(
                version=self._classifier_version,
                artefacts_path=self._artefacts_path,
            )
            self._loaded = True
            log.info("classifier_loaded", version=self._classifier_version)
        except Exception as exc:
            log.critical("classifier_load_failed", exc=str(exc))
            raise

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    async def classify(self, recipe_text: str) -> CategoryPredictions:
        """Run inference. Returns CategoryPredictions with labels above threshold."""
        if self._model_mode == "stub":
            return _STUB_PREDICTIONS

        loop = asyncio.get_running_loop()
        raw = await loop.run_in_executor(
            self._executor, self._classifier.predict, recipe_text
        )
        return self._filter_and_build(raw)

    def _filter_and_build(self, raw: dict) -> CategoryPredictions:
        """BR-U2-CLASS-03: keep only labels above CLASSIFIER_THRESHOLD.
        BR-U2-CLASS-04: overall_confidence = mean of labels that exceed threshold.
        """
        def _filter(dim: dict[str, float]) -> dict[str, float]:
            return {k: v for k, v in dim.items() if v > self._threshold}

        meal_types = _filter(raw.get("meal_types", {}))
        cuisines = _filter(raw.get("cuisines", {}))
        dietary_labels = _filter(raw.get("dietary_labels", {}))

        all_scores = list(meal_types.values()) + list(cuisines.values()) + list(dietary_labels.values())
        overall = sum(all_scores) / len(all_scores) if all_scores else 0.0

        return CategoryPredictions(
            meal_types=meal_types,
            cuisines=cuisines,
            dietary_labels=dietary_labels,
            overall_confidence=overall,
        )
