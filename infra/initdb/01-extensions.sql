-- Postgres init script — runs automatically on first container start.
-- Executed by /docker-entrypoint-initdb.d/ in filename order.
-- All SQL here runs as the superuser against POSTGRES_DB.

-- pgvector: needed by U1 (semantic search) and U3 (RAG retrieval).
CREATE EXTENSION IF NOT EXISTS vector;

-- pg_trgm: needed by U1 for trigram full-text search (LIKE / ILIKE optimisation).
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Index type guidance for U1's Alembic migrations:
--   Use HNSW (not IVFFlat) for recipe embeddings:
--     CREATE INDEX ON recipes USING hnsw (embedding vector_cosine_ops);
--   HNSW delivers lower query latency with no training step for < 50k vectors.
--   IVFFlat requires VACUUM + re-training as the table grows.
