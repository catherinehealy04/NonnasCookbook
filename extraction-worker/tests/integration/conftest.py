"""Integration test fixtures — testcontainers Postgres + Redis (NFR-U2-TEST-02)."""
from __future__ import annotations

import asyncio
import uuid

import asyncpg
import pytest
import pytest_asyncio
from redis.asyncio import Redis
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer


@pytest.fixture(scope="session")
def postgres_container():
    with PostgresContainer("postgres:17") as pg:
        yield pg


@pytest.fixture(scope="session")
def redis_container():
    with RedisContainer("redis:7") as rd:
        yield rd


@pytest_asyncio.fixture(scope="session")
async def db_pool(postgres_container):
    dsn = postgres_container.get_connection_url().replace("psycopg2", "asyncpg").replace("+asyncpg", "")
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=3)

    # Minimal schema for tests
    await pool.execute("""
        CREATE TABLE IF NOT EXISTS recipes (
            recipe_id UUID PRIMARY KEY,
            processing_status VARCHAR(20) NOT NULL
        )
    """)
    await pool.execute("""
        CREATE TABLE IF NOT EXISTS recipe_scans (
            scan_id UUID PRIMARY KEY,
            recipe_id UUID REFERENCES recipes(recipe_id),
            storage_path TEXT NOT NULL,
            mime_type VARCHAR(100) NOT NULL
        )
    """)
    yield pool
    await pool.close()


@pytest_asyncio.fixture
async def redis_client(redis_container):
    url = f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}"
    client = Redis.from_url(url, decode_responses=False)
    yield client
    await client.flushall()
    await client.aclose()
