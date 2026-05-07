"""Initial schema: all tables, FTS trigger, indexes

Revision ID: 0001
Revises:
Create Date: 2026-05-07
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Extensions ────────────────────────────────────────────────────────────
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # ── users ─────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("username", sa.String(100), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.CheckConstraint("role IN ('ADMIN', 'VIEWER')", name="ck_users_role"),
    )

    # ── invitations ───────────────────────────────────────────────────────────
    op.create_table(
        "invitations",
        sa.Column("invitation_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("used_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )

    # ── recipes ───────────────────────────────────────────────────────────────
    op.create_table(
        "recipes",
        sa.Column("recipe_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("processing_status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("review_status", sa.String(20), nullable=True),
        sa.Column("reprocessing_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("ingredients", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("instructions", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("cuisine", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("course", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("dietary", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("season", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("servings", sa.Integer, nullable=True),
        sa.Column("cook_time_minutes", sa.Integer, nullable=True),
        sa.Column("prep_time_minutes", sa.Integer, nullable=True),
        sa.Column("overall_confidence", sa.Float, nullable=True),
        sa.Column("confidence_report", postgresql.JSONB, nullable=True),
        sa.Column("classifier_version", sa.String(100), nullable=True),
        sa.Column("extraction_llm_version", sa.String(100), nullable=True),
        sa.Column("is_nonna_recipe", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("search_vector", postgresql.TSVECTOR, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.CheckConstraint(
            "processing_status IN ('PENDING','IN_PROGRESS','AWAITING_REVIEW','APPROVED','REJECTED','FAILED')",
            name="ck_recipes_processing_status",
        ),
        sa.CheckConstraint(
            "reprocessing_count >= 0",
            name="ck_recipes_reprocessing_count",
        ),
    )
    op.create_index("idx_recipes_processing_status", "recipes", ["processing_status"])
    op.create_index(
        "idx_recipes_approved_public", "recipes",
        ["processing_status", "deleted_at"],
        postgresql_where=sa.text("processing_status = 'APPROVED' AND deleted_at IS NULL"),
    )
    op.create_index(
        "idx_recipes_awaiting_review", "recipes",
        ["processing_status", "deleted_at"],
        postgresql_where=sa.text("processing_status = 'AWAITING_REVIEW' AND deleted_at IS NULL"),
    )
    for dim in ("cuisine", "course", "dietary", "season"):
        op.create_index(
            f"idx_recipes_{dim}", "recipes", [dim],
            postgresql_using="gin",
        )
    op.create_index("idx_recipes_search_vector", "recipes", ["search_vector"], postgresql_using="gin")

    # ── FTS trigger function ──────────────────────────────────────────────────
    op.execute("""
        CREATE OR REPLACE FUNCTION update_recipe_search_vector()
        RETURNS TRIGGER AS $$
        BEGIN
          NEW.search_vector :=
            setweight(to_tsvector('english', coalesce(NEW.title, '')),       'A') ||
            setweight(to_tsvector('english', coalesce(NEW.description, '')), 'B') ||
            setweight(
              to_tsvector('english', coalesce((
                SELECT string_agg(
                  coalesce(elem->>'name', '') || ' ' || coalesce(elem->>'raw', ''),
                  ' '
                )
                FROM jsonb_array_elements(NEW.ingredients) AS elem
              ), '')),
              'C'
            ) ||
            setweight(
              to_tsvector('english', coalesce((
                SELECT string_agg(elem::text, ' ')
                FROM jsonb_array_elements_text(NEW.instructions) AS elem
              ), '')),
              'D'
            );
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trig_recipe_search_vector
        BEFORE INSERT OR UPDATE ON recipes
        FOR EACH ROW EXECUTE FUNCTION update_recipe_search_vector();
    """)

    # ── recipe_scans ──────────────────────────────────────────────────────────
    op.create_table(
        "recipe_scans",
        sa.Column("scan_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("recipe_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("recipes.recipe_id", ondelete="CASCADE"), nullable=False),
        sa.Column("storage_path", sa.String(500), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("uploaded_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_recipe_scans_recipe_id", "recipe_scans", ["recipe_id"])

    # ── recipe_embeddings ─────────────────────────────────────────────────────
    op.create_table(
        "recipe_embeddings",
        sa.Column("embedding_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("recipe_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("recipes.recipe_id", ondelete="CASCADE"), nullable=False),
        sa.Column("embedding", sa.Column(type_=sa.types.NullType), nullable=False),  # VECTOR(768) via raw DDL below
        sa.Column("model_version", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    # pgvector VECTOR type requires raw DDL since SQLAlchemy Alembic autogen doesn't know it
    op.execute("ALTER TABLE recipe_embeddings ALTER COLUMN embedding TYPE vector(768) USING NULL::vector(768)")
    op.create_index("idx_recipe_embeddings_recipe_id", "recipe_embeddings", ["recipe_id"])
    op.execute(
        "CREATE INDEX idx_recipe_embeddings_vector ON recipe_embeddings "
        "USING ivfflat(embedding vector_cosine_ops) WITH (lists = 100)"
    )

    # ── favourites ────────────────────────────────────────────────────────────
    op.create_table(
        "favourites",
        sa.Column("favourite_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("recipe_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("recipes.recipe_id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.UniqueConstraint("user_id", "recipe_id", name="uq_favourites_user_recipe"),
    )
    op.create_index("idx_favourites_user_id", "favourites", ["user_id"])
    op.create_index("idx_favourites_recipe_id", "favourites", ["recipe_id"])

    # ── meal_plans ────────────────────────────────────────────────────────────
    op.create_table(
        "meal_plans",
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("processing_status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("plan_type", sa.String(30), nullable=False),
        sa.Column("target_days", sa.Integer, nullable=False),
        sa.Column("servings_per_meal", sa.Integer, nullable=False),
        sa.Column("dietary_filters", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("cuisine_preferences", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("exclude_recipe_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("plan_data", postgresql.JSONB, nullable=True),
        sa.Column("plan_llm_version", sa.String(100), nullable=True),
        sa.Column("rag_retriever_version", sa.String(100), nullable=True),
        sa.Column("candidate_recipe_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_meal_plans_user_id", "meal_plans", ["user_id"])
    op.create_index("idx_meal_plans_status", "meal_plans", ["processing_status"])

    # ── job_results ───────────────────────────────────────────────────────────
    op.create_table(
        "job_results",
        sa.Column("result_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("idempotency_key", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("callback_type", sa.String(30), nullable=False),
        sa.Column("response_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
        sa.CheckConstraint(
            "callback_type IN ('extraction_result','extraction_failure','embedding_result','meal_plan_result','meal_plan_failure')",
            name="ck_job_results_callback_type",
        ),
    )
    op.create_index("idx_job_results_key", "job_results", ["idempotency_key"], unique=True)

    # ── audit_log ─────────────────────────────────────────────────────────────
    op.create_table(
        "audit_log",
        sa.Column("log_id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("entity_type", sa.String(20), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=True),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("changes", postgresql.JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_audit_log_entity", "audit_log", ["entity_type", "entity_id"])
    op.create_index("idx_audit_log_created_at", "audit_log", ["created_at"])


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trig_recipe_search_vector ON recipes")
    op.execute("DROP FUNCTION IF EXISTS update_recipe_search_vector()")
    for table in ("audit_log", "job_results", "meal_plans", "favourites",
                  "recipe_embeddings", "recipe_scans", "recipes", "invitations", "users"):
        op.drop_table(table)
