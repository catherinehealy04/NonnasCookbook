"""PBT-U2-03: no label in CategoryPredictions has probability below CLASSIFIER_THRESHOLD."""
from hypothesis import given, settings
from hypothesis import strategies as st

from extraction_worker.pipeline.classifier_service import ClassifierService


def _make_service(threshold: float) -> ClassifierService:
    from concurrent.futures import ThreadPoolExecutor
    svc = ClassifierService(
        executor=ThreadPoolExecutor(max_workers=1),
        model_mode="stub",
        classifier_version="test",
        artefacts_path="/tmp",
        classifier_threshold=threshold,
    )
    svc.load()
    return svc


def _make_raw_predictions(labels: dict[str, float]) -> dict:
    return {
        "meal_types": labels,
        "cuisines": labels,
        "dietary_labels": labels,
    }


@given(
    threshold=st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
    labels=st.dictionaries(
        st.text(min_size=1, max_size=20),
        st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
        max_size=10,
    ),
)
@settings(max_examples=300)
def test_pbt_u2_03_no_label_below_threshold(threshold, labels):
    from concurrent.futures import ThreadPoolExecutor
    svc = ClassifierService(
        executor=ThreadPoolExecutor(max_workers=1),
        model_mode="strict",  # use real _filter_and_build path
        classifier_version="test",
        artefacts_path="/tmp",
        classifier_threshold=threshold,
    )
    raw = _make_raw_predictions(labels)
    result = svc._filter_and_build(raw)

    for dim in (result.meal_types, result.cuisines, result.dietary_labels):
        for label, prob in dim.items():
            assert prob > threshold, (
                f"Label {label!r} with prob {prob} should be > threshold {threshold}"
            )
