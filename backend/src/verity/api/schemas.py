"""Request and response bodies. Database models are never returned directly."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from verity.db.models import (
    AccessLevel,
    AnswerStatus,
    CollectionVisibility,
    Document,
    DocumentStatus,
    JobStatus,
    MessageRole,
    Role,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# Length matters more than symbols (NIST SP 800-63B). The maximum bounds the hashing work.
Password = Annotated[str, StringConstraints(min_length=12, max_length=200)]
Token = Annotated[str, StringConstraints(min_length=20, max_length=100)]


class Input(BaseModel):
    # An unknown field is a mistake or a probe, so it is refused rather than ignored.
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterInput(Input):
    name: Name
    email: EmailStr
    password: Password
    invitation_token: Token | None = None


class LoginInput(Input):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class PasswordInput(Input):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    new_password: Password


class OrganisationInput(Input):
    name: Name


class TokenInput(Input):
    token: Token


class RoleInput(Input):
    role: Role


class InvitationInput(Input):
    email: EmailStr
    role: Role


class CollectionInput(Input):
    name: Name
    description: Annotated[str, StringConstraints(max_length=500)] = ""
    visibility: CollectionVisibility = CollectionVisibility.ORGANISATION


class CollectionPatch(Input):
    name: Name | None = None
    description: Annotated[str, StringConstraints(max_length=500)] | None = None
    visibility: CollectionVisibility | None = None


class GrantInput(Input):
    access: AccessLevel


class DocumentPatch(Input):
    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
        | None
    ) = None
    collection_id: UUID | None = None


class ConversationPatch(Input):
    title: Title


class AskInput(Input):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=2000)
    ]
    conversation_id: UUID | None = None
    collection_ids: list[UUID] | None = Field(default=None, max_length=50)


class SearchInput(Input):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]
    collection_ids: list[UUID] | None = Field(default=None, max_length=50)


class UserOut(Output):
    id: UUID
    name: str
    email: str


class OrganisationOut(Output):
    id: UUID
    name: str


class MembershipOut(BaseModel):
    organisation: OrganisationOut
    role: Role


class AssistantInfo(BaseModel):
    provider: str
    model: str
    # False when a required key is missing. The interface then explains what to set.
    ready: bool


class DemoInfo(BaseModel):
    expires_at: datetime
    uploads_per_day: int


class AuthOptions(BaseModel):
    """What the sign-in page offers."""

    demo: bool
    registration: bool


class MeOut(BaseModel):
    user: UserOut
    organisation: OrganisationOut | None
    role: Role | None
    organisations: list[MembershipOut]
    assistant: AssistantInfo
    # Set for guests of a public demo.
    demo: DemoInfo | None
    max_upload_bytes: int


class MemberOut(BaseModel):
    user: UserOut
    role: Role
    joined_at: datetime


class InvitationOut(Output):
    id: UUID
    email: str
    role: Role
    expires_at: datetime


class InvitationCreated(InvitationOut):
    # Shown once. Only its hash is stored.
    link: str


class InvitationPreview(BaseModel):
    organisation_name: str
    email: str
    role: Role
    has_account: bool


class CollectionRef(Output):
    id: UUID
    name: str
    visibility: CollectionVisibility


class CollectionOut(CollectionRef):
    description: str
    document_count: int
    can_write: bool


class GrantOut(Output):
    user_id: UUID
    access: AccessLevel


class DocumentOut(BaseModel):
    id: UUID
    title: str
    filename: str
    file_type: str
    size_bytes: int
    status: DocumentStatus
    error_code: str | None
    error_message: str | None
    collection: CollectionRef
    uploaded_by: str | None
    created_at: datetime
    indexed_at: datetime | None
    page_count: int | None
    word_count: int | None
    chunk_count: int
    flagged_chunk_count: int
    author: str | None

    @classmethod
    def of(cls, document: Document) -> Self:
        return cls(
            id=document.id,
            title=document.title,
            filename=document.filename,
            file_type=document.file_type,
            size_bytes=document.size_bytes,
            status=document.status,
            error_code=document.error_code,
            error_message=document.error_message,
            collection=CollectionRef.model_validate(document.collection),
            uploaded_by=document.uploaded_by.name if document.uploaded_by else None,
            created_at=document.created_at,
            indexed_at=document.indexed_at,
            page_count=document.page_count,
            word_count=document.word_count,
            chunk_count=document.chunk_count,
            flagged_chunk_count=document.flagged_chunk_count,
            author=document.author,
        )


class DocumentPage(BaseModel):
    items: list[DocumentOut]
    total: int


class DocumentDetail(DocumentOut):
    can_edit: bool


class SectionOut(Output):
    position: int
    page_number: int | None
    heading: str | None
    content: str


class ChunkOut(Output):
    id: UUID
    position: int
    section_position: int
    char_start: int
    char_end: int
    page_number: int | None
    heading: str | None
    token_count: int
    injection_flag: bool


class DocumentContent(BaseModel):
    sections: list[SectionOut]
    chunks: list[ChunkOut]


class ConversationOut(Output):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationPage(BaseModel):
    items: list[ConversationOut]
    total: int


class SourceOut(Output):
    marker: int
    cited: bool
    document_id: UUID | None
    document_title: str
    chunk_id: UUID | None
    page_number: int | None
    heading: str | None
    content: str | None
    excerpt_start: int
    excerpt_end: int
    support: float | None
    similarity: float | None
    available: bool


class MessageOut(Output):
    id: UUID
    role: MessageRole
    content: str
    created_at: datetime
    status: AnswerStatus | None
    trace: dict[str, Any] | None
    sources: list[SourceOut]
    withheld: bool


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class StartedEvent(Output):
    type: Literal["started"] = "started"
    conversation_id: UUID
    title: str


class SourcesEvent(Output):
    type: Literal["sources"] = "sources"
    sources: list[SourceOut]


class DeltaEvent(Output):
    type: Literal["delta"] = "delta"
    text: str


class FinishedEvent(Output):
    type: Literal["finished"] = "finished"
    message: MessageOut


class FailedEvent(Output):
    type: Literal["failed"] = "failed"
    message: str


class SearchResult(BaseModel):
    document_id: UUID
    document_title: str
    chunk_id: UUID
    page_number: int | None
    heading: str | None
    content: str
    similarity: float


class DashboardOut(BaseModel):
    documents: dict[DocumentStatus, int]
    recent_documents: list[DocumentOut]
    in_progress: list[DocumentOut]
    failed: list[DocumentOut]
    recent_conversations: list[ConversationOut]


class QueryTotalsOut(Output):
    questions: int
    retrieved: int
    answered: int
    failed: int
    average_total_ms: float | None
    p95_total_ms: float | None
    average_retrieval_ms: float | None
    average_generation_ms: float | None
    input_tokens: int
    output_tokens: int
    embedding_tokens: int
    cost_usd: Decimal


class DailyUsageOut(Output):
    day: date
    questions: int
    average_retrieval_ms: float
    average_generation_ms: float
    tokens: int
    cost_usd: Decimal


class AnalyticsOut(Output):
    since: datetime
    documents: dict[DocumentStatus, int]
    jobs: dict[JobStatus, int]
    failures: dict[str, int]
    queries: QueryTotalsOut
    daily: list[DailyUsageOut]
