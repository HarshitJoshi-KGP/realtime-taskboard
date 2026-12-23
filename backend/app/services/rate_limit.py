"""Fixed-window limits kept in Redis, so every instance shares one count."""
import hashlib
import logging

from fastapi import Request
from redis.exceptions import RedisError

from app.services.redis_service import get_redis

logger = logging.getLogger("taskboard.limit")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _key(name: str) -> str:
    return "limit:" + hashlib.sha256(name.encode()).hexdigest()  # no emails or addresses in Redis


async def over_limit(name: str, limit: int, window: int) -> bool:
    """Count one more use of `name`; True once it passes `limit` within `window` seconds."""
    try:
        r = await get_redis()
        async with r.pipeline(transaction=True) as pipe:
            pipe.set(_key(name), 0, nx=True, ex=window)
            pipe.incr(_key(name))
            count = (await pipe.execute())[1]
        return int(count) > limit
    except RedisError:
        logger.warning("rate limit skipped: Redis unavailable")
        return False


async def count_of(name: str) -> int:
    try:
        return int(await (await get_redis()).get(_key(name)) or 0)
    except RedisError:
        return 0


async def reset(name: str) -> None:
    try:
        await (await get_redis()).delete(_key(name))
    except RedisError:
        pass
