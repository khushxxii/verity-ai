from fastapi import APIRouter, Response
from redis import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from verity.api.deps import Db, RedisClient

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    """The process is running."""
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response, db: Db, redis: RedisClient) -> dict[str, str]:
    """The dependencies answer. Load balancers should use this one."""
    checks = {"database": "ok", "redis": "ok"}
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        checks["database"] = "unavailable"
    try:
        redis.ping()
    except RedisError:
        checks["redis"] = "unavailable"
    if checks["database"] != "ok":
        # Redis alone does not fail the check: reading and asking still work without it.
        response.status_code = 503
    return checks
