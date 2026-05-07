import uuid
from datetime import datetime
from typing import Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    UUID, BigInteger, Boolean, Float, ForeignKey, Integer,
    String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class UserOrm(Base):
    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    recipes: Mapped[list["RecipeOrm"]] = relationship(back_populates="creator", foreign_keys="RecipeOrm.created_by_user_id")
    favourites: Mapped[list["FavouriteOrm"]] = relationship(back_populates="user")
    invitations_created: Mapped[list["InvitationOrm"]] = relationship(back_populates="creator", foreign_keys="InvitationOrm.created_by_user_id")


class InvitationOrm(Base):
    __tablename__ = "invitations"

    invitation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=False)
    used_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True)
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime]

    creator: Mapped["UserOrm"] = relationship(back_populates="invitations_created", foreign_keys=[created_by_user_id])


class RecipeOrm(Base):
    __tablename__ = "recipes"

    recipe_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Processing lifecycle
    processing_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    review_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    reprocessing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Content
    title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ingredients: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)
    instructions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)

    # Label sets
    cuisine: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)
    course: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)
    dietary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)
    season: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)

    # Numeric fields
    servings: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cook_time_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    prep_time_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Extraction provenance
    overall_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    confidence_report: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    classifier_version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    extraction_llm_version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Nonna provenance flag
    is_nonna_recipe: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Ownership
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=False)
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)

    # Soft delete
    deleted_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)

    # FTS (trigger-maintained; do not write directly)
    search_vector: Mapped[Optional[str]] = mapped_column(TSVECTOR, nullable=True)

    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    creator: Mapped["UserOrm"] = relationship(back_populates="recipes", foreign_keys=[created_by_user_id])
    scans: Mapped[list["RecipeScanOrm"]] = relationship(back_populates="recipe", cascade="all, delete-orphan")
    embeddings: Mapped[list["RecipeEmbeddingOrm"]] = relationship(back_populates="recipe", cascade="all, delete-orphan")
    favourited_by: Mapped[list["FavouriteOrm"]] = relationship(back_populates="recipe")


class RecipeScanOrm(Base):
    __tablename__ = "recipe_scans"

    scan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recipe_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=False)
    uploaded_at: Mapped[datetime]

    recipe: Mapped["RecipeOrm"] = relationship(back_populates="scans")


class RecipeEmbeddingOrm(Base):
    __tablename__ = "recipe_embeddings"

    embedding_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recipe_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(768), nullable=False)  # EMBEDDING_DIM = 768
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime]

    recipe: Mapped["RecipeOrm"] = relationship(back_populates="embeddings")


class FavouriteOrm(Base):
    __tablename__ = "favourites"
    __table_args__ = (UniqueConstraint("user_id", "recipe_id", name="uq_favourites_user_recipe"),)

    favourite_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    recipe_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime]

    user: Mapped["UserOrm"] = relationship(back_populates="favourites")
    recipe: Mapped["RecipeOrm"] = relationship(back_populates="favourited_by")


class MealPlanOrm(Base):
    __tablename__ = "meal_plans"

    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")

    # Request parameters
    plan_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target_days: Mapped[int] = mapped_column(Integer, nullable=False)
    servings_per_meal: Mapped[int] = mapped_column(Integer, nullable=False)
    dietary_filters: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)
    cuisine_preferences: Mapped[dict] = mapped_column(JSONB, nullable=False, default=list)
    exclude_recipe_ids: Mapped[list] = mapped_column(ARRAY(UUID(as_uuid=True)), nullable=False, default=list)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Result
    plan_data: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    plan_llm_version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    rag_retriever_version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    candidate_recipe_ids: Mapped[Optional[list]] = mapped_column(ARRAY(UUID(as_uuid=True)), nullable=True)

    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class JobResultOrm(Base):
    __tablename__ = "job_results"

    result_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idempotency_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    callback_type: Mapped[str] = mapped_column(String(30), nullable=False)
    response_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime]


class AuditLogOrm(Base):
    __tablename__ = "audit_log"

    log_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    changes: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime]
