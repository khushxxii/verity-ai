"""Database models.

Every tenant-owned table carries `organisation_id`, even where it could be derived through a
parent row. That lets one row-level security policy cover each table and lets composite foreign
keys stop a child row from pointing at another organisation's parent.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from verity.config import EMBEDDING_DIMENSIONS
from verity.db.base import Base, CreatedAtMixin, IdMixin


class Role(StrEnum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class CollectionVisibility(StrEnum):
    ORGANISATION = "organisation"
    RESTRICTED = "restricted"


class AccessLevel(StrEnum):
    READ = "read"
    WRITE = "write"


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SUPERSEDED = "superseded"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    # Retrieval found nothing relevant enough, so the model was not called.
    NO_EVIDENCE = "no_evidence"
    # The model replied without a single valid citation.
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


def _enum(kind: type[StrEnum], name: str) -> Enum:
    # Stored as text with a check constraint. Adding a value is then an ordinary migration.
    return Enum(
        kind,
        name=name,
        native_enum=False,
        length=20,
        create_constraint=True,
        values_callable=lambda members: [member.value for member in members],
    )


def _timestamp() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True))


class User(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True)  # stored lower case
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))


class Organisation(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "organisations"

    name: Mapped[str] = mapped_column(String(120))


class Membership(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organisation_id", "user_id"),)

    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))

    user: Mapped[User] = relationship()
    organisation: Mapped[Organisation] = relationship()


class UserSession(IdMixin, CreatedAtMixin, Base):
    """A login session. Only a hash of the cookie token is stored."""

    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organisation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("organisations.id", ondelete="SET NULL")
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Invitation(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "invitations"

    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = _timestamp()

    organisation: Mapped[Organisation] = relationship()


class Collection(IdMixin, CreatedAtMixin, Base):
    """The unit of access control. A document inherits the access of its collection."""

    __tablename__ = "collections"
    __table_args__ = (
        UniqueConstraint("organisation_id", "name"),
        UniqueConstraint("id", "organisation_id"),
    )

    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500), default="")
    visibility: Mapped[CollectionVisibility] = mapped_column(
        _enum(CollectionVisibility, "visibility"), default=CollectionVisibility.ORGANISATION
    )


class CollectionGrant(CreatedAtMixin, Base):
    """Access to a restricted collection for one member."""

    __tablename__ = "collection_grants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "organisation_id"],
            ["collections.id", "collections.organisation_id"],
            ondelete="CASCADE",
        ),
        # Removing someone from the organisation removes their grants.
        ForeignKeyConstraint(
            ["organisation_id", "user_id"],
            ["memberships.organisation_id", "memberships.user_id"],
            ondelete="CASCADE",
        ),
    )

    collection_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    organisation_id: Mapped[UUID] = mapped_column()
    access: Mapped[AccessLevel] = mapped_column(_enum(AccessLevel, "access"))


class Document(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "organisation_id"],
            ["collections.id", "collections.organisation_id"],
            ondelete="RESTRICT",
        ),
        # Per collection rather than per organisation: an organisation-wide check would tell
        # someone that a file exists in a collection they cannot see.
        UniqueConstraint("collection_id", "content_sha256"),
        UniqueConstraint("id", "organisation_id"),
        Index("ix_documents_organisation_id_created_at", "organisation_id", "created_at"),
    )

    organisation_id: Mapped[UUID] = mapped_column()
    collection_id: Mapped[UUID] = mapped_column()
    uploaded_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(500))

    status: Mapped[DocumentStatus] = mapped_column(
        _enum(DocumentStatus, "status"), default=DocumentStatus.UPLOADED
    )
    # The only job allowed to write results. A re-index replaces it, which makes an older
    # job that is still running discard its work.
    current_job_id: Mapped[UUID | None] = mapped_column()
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_message: Mapped[str | None] = mapped_column(String(500))
    indexed_at: Mapped[datetime | None] = _timestamp()
    page_count: Mapped[int | None] = mapped_column(Integer)
    word_count: Mapped[int | None] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    flagged_chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    author: Mapped[str | None] = mapped_column(String(300))

    collection: Mapped[Collection] = relationship(viewonly=True)
    uploaded_by: Mapped[User | None] = relationship()


class DocumentSection(IdMixin, Base):
    """Extracted text of one page (PDF) or one heading's section (other formats)."""

    __tablename__ = "document_sections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("document_id", "position"),
    )

    organisation_id: Mapped[UUID] = mapped_column()
    document_id: Mapped[UUID] = mapped_column()
    position: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text)


class Chunk(IdMixin, Base):
    """One passage. Its id is derived from its place and text (see `verity.ingestion.pipeline`),
    so re-indexing an unchanged document keeps old citations working.
    """

    __tablename__ = "chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            ondelete="CASCADE",
        ),
        Index("ix_chunks_document_id_position", "document_id", "position"),
        Index("ix_chunks_organisation_id", "organisation_id"),
        Index("ix_chunks_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        CheckConstraint("char_end > char_start", name="char_range"),
    )

    organisation_id: Mapped[UUID] = mapped_column()
    document_id: Mapped[UUID] = mapped_column()
    position: Mapped[int] = mapped_column(Integer)
    section_position: Mapped[int] = mapped_column(Integer)
    # Offsets into the section's content, so the viewer can highlight the exact passage.
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    # Set when the text looks like instructions aimed at a language model.
    injection_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    # Vectors from different models are not comparable, so retrieval filters on this.
    embedding_model: Mapped[str] = mapped_column(String(120))
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(heading, '')), 'A') || "
            "setweight(to_tsvector('english', content), 'B')",
            persisted=True,
        ),
        deferred=True,
    )


class IngestionJob(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            ondelete="CASCADE",
        ),
        Index("ix_ingestion_jobs_organisation_id_created_at", "organisation_id", "created_at"),
    )

    organisation_id: Mapped[UUID] = mapped_column()
    document_id: Mapped[UUID] = mapped_column(index=True)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus, "status"), default=JobStatus.QUEUED)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = _timestamp()
    finished_at: Mapped[datetime | None] = _timestamp()
    error_code: Mapped[str | None] = mapped_column(String(60))


class Conversation(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("id", "organisation_id"),
        Index("ix_conversations_owner", "organisation_id", "user_id", "updated_at"),
    )

    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "organisation_id"],
            ["conversations.id", "conversations.organisation_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("conversation_id", "position"),
        UniqueConstraint("id", "organisation_id"),
    )

    organisation_id: Mapped[UUID] = mapped_column()
    conversation_id: Mapped[UUID] = mapped_column()
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[MessageRole] = mapped_column(_enum(MessageRole, "role"))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[AnswerStatus | None] = mapped_column(_enum(AnswerStatus, "status"))
    # How the answer was produced: provider, model, retrieval settings and timings.
    trace: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    sources: Mapped[list["MessageSource"]] = relationship(
        order_by="MessageSource.marker", passive_deletes=True
    )


class MessageSource(IdMixin, Base):
    """A passage given to the model for one answer.

    The text is not copied here. It is read from the chunk when the conversation is opened, under
    the reader's current permissions, so revoking access also hides old citations.
    """

    __tablename__ = "message_sources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["message_id", "organisation_id"],
            ["messages.id", "messages.organisation_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("message_id", "marker"),
    )

    organisation_id: Mapped[UUID] = mapped_column()
    message_id: Mapped[UUID] = mapped_column()
    marker: Mapped[int] = mapped_column(Integer)
    # Null once the document is deleted or re-indexed.
    chunk_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="SET NULL"), index=True
    )
    document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )
    # Kept without a foreign key, so that access can still be judged after a deletion.
    collection_id: Mapped[UUID] = mapped_column()
    cited: Mapped[bool] = mapped_column(Boolean)
    # Share of the citing sentence's key terms found in the passage. Null when not cited.
    support: Mapped[float | None] = mapped_column(Float)
    # The part of the chunk that best matches the claim, as offsets into the chunk.
    excerpt_start: Mapped[int] = mapped_column(Integer)
    excerpt_end: Mapped[int] = mapped_column(Integer)
    similarity: Mapped[float | None] = mapped_column(Float)


class QueryMetric(IdMixin, CreatedAtMixin, Base):
    """Measurements for one question. Holds no question or answer text."""

    __tablename__ = "query_metrics"
    __table_args__ = (
        Index("ix_query_metrics_organisation_id_created_at", "organisation_id", "created_at"),
    )

    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[AnswerStatus] = mapped_column(_enum(AnswerStatus, "status"))
    passages_retrieved: Mapped[int] = mapped_column(Integer)
    citations: Mapped[int] = mapped_column(Integer)
    retrieval_ms: Mapped[int] = mapped_column(Integer)
    generation_ms: Mapped[int] = mapped_column(Integer)
    total_ms: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    embedding_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))


# Tables protected by a row-level security policy on organisation_id.
TENANT_TABLES = (
    "collections",
    "collection_grants",
    "documents",
    "document_sections",
    "chunks",
    "ingestion_jobs",
    "conversations",
    "messages",
    "message_sources",
    "query_metrics",
)
