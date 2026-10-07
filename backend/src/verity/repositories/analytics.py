from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Date, case, cast, func, select
from sqlalchemy.orm import Session

from verity.db.models import AnswerStatus, IngestionJob, JobStatus, QueryMetric


@dataclass(frozen=True, slots=True)
class QueryTotals:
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


@dataclass(frozen=True, slots=True)
class DailyUsage:
    day: date
    questions: int
    average_retrieval_ms: float
    average_generation_ms: float
    tokens: int
    cost_usd: Decimal


def query_totals(db: Session, organisation_id: UUID, since: datetime) -> QueryTotals:
    metric = QueryMetric
    generated = case((metric.generation_ms > 0, metric.generation_ms))
    row = db.execute(
        select(
            func.count(),
            func.count().filter(metric.passages_retrieved > 0),
            func.count().filter(metric.status == AnswerStatus.ANSWERED),
            func.count().filter(metric.status == AnswerStatus.FAILED),
            func.avg(metric.total_ms),
            func.percentile_cont(0.95).within_group(metric.total_ms),
            func.avg(metric.retrieval_ms),
            func.avg(generated),
            func.coalesce(func.sum(metric.input_tokens), 0),
            func.coalesce(func.sum(metric.output_tokens), 0),
            func.coalesce(func.sum(metric.embedding_tokens), 0),
            func.coalesce(func.sum(metric.cost_usd), 0),
        ).where(metric.organisation_id == organisation_id, metric.created_at >= since)
    ).one()
    return QueryTotals(*row)  # type: ignore[call-arg]


def daily_usage(db: Session, organisation_id: UUID, since: datetime) -> list[DailyUsage]:
    metric = QueryMetric
    day = cast(func.timezone("UTC", metric.created_at), Date).label("day")
    rows = db.execute(
        select(
            day,
            func.count(),
            func.avg(metric.retrieval_ms),
            func.avg(metric.generation_ms),
            func.sum(metric.input_tokens + metric.output_tokens + metric.embedding_tokens),
            func.sum(metric.cost_usd),
        )
        .where(metric.organisation_id == organisation_id, metric.created_at >= since)
        .group_by(day)
        .order_by(day)
    )
    return [DailyUsage(*row) for row in rows]


def job_counts(db: Session, organisation_id: UUID, since: datetime) -> dict[JobStatus, int]:
    rows = db.execute(
        select(IngestionJob.status, func.count())
        .where(IngestionJob.organisation_id == organisation_id, IngestionJob.created_at >= since)
        .group_by(IngestionJob.status)
    )
    found = {row[0]: row[1] for row in rows}
    return {status: found.get(status, 0) for status in JobStatus}


def failures_by_reason(db: Session, organisation_id: UUID, since: datetime) -> dict[str, int]:
    rows = db.execute(
        select(IngestionJob.error_code, func.count())
        .where(
            IngestionJob.organisation_id == organisation_id,
            IngestionJob.created_at >= since,
            IngestionJob.status == JobStatus.FAILED,
        )
        .group_by(IngestionJob.error_code)
        .order_by(func.count().desc())
    )
    return {row[0] or "unknown": row[1] for row in rows}
