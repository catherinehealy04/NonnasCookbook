from prometheus_client import Counter, generate_latest

dlq_counter = Counter(
    "extraction_dlq_total",
    "Number of jobs pushed to a dead-letter queue",
    ["error_type", "queue"],
)


def generate_metrics() -> bytes:
    return generate_latest()
