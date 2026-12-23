import hashlib
import time

from redis import Redis, RedisError

from verity.errors import DemoLimitError, RateLimitedError, ServiceUnavailableError
from verity.logs import get_logger

logger = get_logger(__name__)


def check_rate_limit(redis: Redis, scope: str, subject: str, limit: int, seconds: int) -> None:
    """Fixed-window counter. The subject is hashed, so emails and addresses are not in Redis.

    If Redis is down the request is allowed and an error is logged. Blocking every login during a
    cache outage would turn a small fault into a full one.
    """
    window, elapsed = divmod(int(time.time()), seconds)
    digest = hashlib.sha256(subject.encode()).hexdigest()[:32]
    key = f"rate:{scope}:{digest}:{window}"
    try:
        with redis.pipeline() as pipe:
            pipe.incr(key)
            pipe.expire(key, seconds)
            count = pipe.execute()[0]
    except RedisError:
        logger.error("rate_limit_unavailable", scope=scope)
        return
    if count > limit:
        logger.warning("rate_limited", scope=scope)
        retry_after = seconds - elapsed
        raise RateLimitedError(
            f"Too many attempts. Try again in {retry_after} seconds.",
            details={"retry_after": retry_after},
        )


def check_daily_allowance(redis: Redis, scope: str, subject: str, limit: int, message: str) -> None:
    """A budget that starts again at midnight UTC.

    Unlike a rate limit it protects money, so without Redis the request is refused.
    """
    day = int(time.time()) // 86_400
    digest = hashlib.sha256(subject.encode()).hexdigest()[:32]
    key = f"allowance:{scope}:{digest}:{day}"
    try:
        with redis.pipeline() as pipe:
            pipe.incr(key)
            pipe.expire(key, 2 * 86_400)
            count = pipe.execute()[0]
    except RedisError as error:
        logger.error("allowance_unavailable", scope=scope)
        raise ServiceUnavailableError("The demo is unavailable right now.") from error
    if count > limit:
        logger.warning("allowance_used_up", scope=scope)
        raise DemoLimitError(message)
