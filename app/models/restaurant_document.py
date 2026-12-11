from typing import TYPE_CHECKING, Any, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Column, Index, Text
from sqlmodel import Field, Relationship

from app.models.base import TimestampMixin

EMBEDDING_DIMENSIONS = 1024  # must match Settings.embedding_dimensions

if TYPE_CHECKING:
    from app.models.branch import Branch


class RestaurantDocument(TimestampMixin, table=True):
    __tablename__ = "restaurant_document"
    __table_args__ = (
        Index(
            "ix_restaurant_document_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(max_length=255, nullable=False)
    document_type: str = Field(max_length=80, nullable=False, index=True)
    content: str = Field(sa_type=Text, nullable=False)
    source_identifier: str | None = Field(default=None, max_length=255, index=True)
    branch_id: int | None = Field(
        default=None,
        foreign_key="branch.id",
        ondelete="SET NULL",
        index=True,
    )
    content_hash: str = Field(max_length=128, index=True, nullable=False)
    metadata_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_type=JSON,
        nullable=False,
    )
    embedding_status: str | None = Field(default=None, max_length=40)
    embedding: list[float] | None = Field(
        default=None,
        sa_column=Column(Vector(EMBEDDING_DIMENSIONS), nullable=True),
    )

    branch: Optional["Branch"] = Relationship(back_populates="documents")
