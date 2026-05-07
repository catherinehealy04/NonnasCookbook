"""NFR-U1-PERF-01: endpoint latency benchmarks against 500-recipe seed.
Budget: mean + 2σ ≤ threshold (inherited from U0 NFR-U0-PERF-01 convention).
"""
import pytest


BROWSE_BUDGET_MS = 200
SEARCH_BUDGET_MS = 500
DETAIL_BUDGET_MS = 100
POLL_BUDGET_MS = 100


def _assert_latency(benchmark_stats, budget_ms: float, name: str):
    mean = benchmark_stats["mean"] * 1000  # seconds → ms
    stddev = benchmark_stats["stddev"] * 1000
    actual = mean + 2 * stddev
    assert actual <= budget_ms, (
        f"{name} latency budget exceeded: mean+2σ={actual:.1f}ms > {budget_ms}ms"
    )


@pytest.mark.benchmark(group="api_latency")
async def test_browse_latency(benchmark, client, seeded_500_recipes):
    """Browse endpoint ≤ 200ms (mean + 2σ)."""
    async def call():
        return await client.get("/api/recipes?page_size=20")

    result = await benchmark.pedantic(call, rounds=5, warmup_rounds=1)
    _assert_latency(benchmark.stats, BROWSE_BUDGET_MS, "browse")


@pytest.mark.benchmark(group="api_latency")
async def test_search_latency(benchmark, client, seeded_500_recipes):
    """FTS search endpoint ≤ 500ms (mean + 2σ)."""
    async def call():
        return await client.get("/api/search?q=pasta")

    result = await benchmark.pedantic(call, rounds=5, warmup_rounds=1)
    _assert_latency(benchmark.stats, SEARCH_BUDGET_MS, "search")
