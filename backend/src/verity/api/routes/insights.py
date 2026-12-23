from typing import Annotated

from fastapi import APIRouter, Query

from verity.api import schemas
from verity.api.deps import Access, Db
from verity.services import insights

router = APIRouter(tags=["insights"])


@router.get("/dashboard")
def dashboard(ctx: Access, db: Db) -> schemas.DashboardOut:
    data = insights.dashboard(db, ctx)
    return schemas.DashboardOut(
        documents=data.documents,
        recent_documents=[schemas.DocumentOut.of(d) for d in data.recent_documents],
        in_progress=[schemas.DocumentOut.of(d) for d in data.in_progress],
        failed=[schemas.DocumentOut.of(d) for d in data.failed],
        recent_conversations=[
            schemas.ConversationOut.model_validate(c) for c in data.recent_conversations
        ],
    )


@router.get("/analytics")
def analytics(
    ctx: Access, db: Db, days: Annotated[int, Query(ge=1, le=90)] = 30
) -> schemas.AnalyticsOut:
    """Usage of the whole organisation. Admins only."""
    return schemas.AnalyticsOut.model_validate(insights.organisation_analytics(db, ctx, days))
