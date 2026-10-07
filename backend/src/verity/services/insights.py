"""Figures for the dashboard and the admin analytics page. Everything is counted from rows."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from verity.auth.context import AccessContext
from verity.db.models import Conversation, Document, DocumentStatus, JobStatus
from verity.repositories import analytics, conversations, documents
from verity.repositories.analytics import DailyUsage, QueryTotals
from verity.repositories.documents import DocumentFilter


@dataclass(frozen=True, slots=True)
class Dashboard:
    documents: dict[DocumentStatus, int]
    recent_documents: list[Document]
    in_progress: list[Document]
    failed: list[Document]
    recent_conversations: list[Conversation]


@dataclass(frozen=True, slots=True)
class Analytics:
    since: datetime
    documents: dict[DocumentStatus, int]
    jobs: dict[JobStatus, int]
    failures: dict[str, int]
    queries: QueryTotals
    daily: list[DailyUsage]


def dashboard(db: Session, ctx: AccessContext) -> Dashboard:
    def recent(limit: int, status: DocumentStatus | None = None) -> list[Document]:
        return documents.search(db, ctx, DocumentFilter(limit=limit, status=status))[0]

    return Dashboard(
        documents=documents.counts_by_status(db, ctx),
        recent_documents=recent(5),
        in_progress=recent(5, DocumentStatus.PROCESSING) + recent(5, DocumentStatus.UPLOADED),
        failed=recent(5, DocumentStatus.FAILED),
        recent_conversations=conversations.search(db, ctx, None, 5, 0)[0],
    )


def organisation_analytics(db: Session, ctx: AccessContext, days: int) -> Analytics:
    ctx.require_admin()
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    since = today - timedelta(days=days - 1)
    org = ctx.organisation_id
    return Analytics(
        since=since,
        documents=documents.counts_by_status(db, ctx),
        jobs=analytics.job_counts(db, org, since),
        failures=analytics.failures_by_reason(db, org, since),
        queries=analytics.query_totals(db, org, since),
        daily=analytics.daily_usage(db, org, since),
    )


def suggested_questions(db: Session, ctx: AccessContext, limit: int = 4) -> list[str]:
    """Questions built from headings in documents the caller can read."""
    questions = []
    for title, heading in documents.sample_headings(db, ctx, limit):
        topic = heading.rsplit(" > ", 1)[-1].strip(" .:?0123456789")
        if topic and topic.lower() != title.lower():
            questions.append(f"What does {title} say about “{topic}”?")
        else:
            questions.append(f"What are the main points of “{title}”?")
    return questions
