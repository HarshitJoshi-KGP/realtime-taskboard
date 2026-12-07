import json
from typing import Any
import redis.asyncio as redis
from app.core.config import settings

_redis: redis.Redis | None = None


async def get_redis() -> redis.Redis:
    global _redis
    if _redis is None:
        _redis = redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis


async def close_redis():
    global _redis
    if _redis:
        await _redis.aclose()
        _redis = None


async def publish_event(board_id: int, event: dict[str, Any]):
    r = await get_redis()
    channel = f"board:{board_id}"
    await r.publish(channel, json.dumps(event, default=str))


async def cache_board(board_id: int, data: dict, ttl: int = 20):
    r = await get_redis()
    await r.setex(f"board:cache:{board_id}", ttl, json.dumps(data, default=str))


async def get_cached_board(board_id: int) -> dict | None:
    r = await get_redis()
    raw = await r.get(f"board:cache:{board_id}")
    if raw:
        return json.loads(raw)
    return None


async def invalidate_board_cache(board_id: int):
    r = await get_redis()
    await r.delete(f"board:cache:{board_id}")


# ---------------------------------------------------------------------------
# Presence
#
# Each (board, user) has a *connection counter* in Redis that every server
# instance increments on connect and decrements on disconnect. A user is
# "online" while the counter is > 0, so a user with tabs open on two different
# instances is only reported as left when the LAST socket anywhere closes.
# The counter key carries a TTL that is refreshed by client heartbeats, so a
# crashed instance cannot leave a user online forever.
# ---------------------------------------------------------------------------
PRESENCE_TTL = 45


def _conn_key(board_id: int, user_id: int) -> str:
    return f"board:{board_id}:conn:{user_id}"


def _set_key(board_id: int) -> str:
    return f"board:{board_id}:presence_set"


async def add_connection(board_id: int, user_id: int, ttl: int = PRESENCE_TTL) -> int:
    """Register one more socket for the user. Returns the new total (1 == first)."""
    r = await get_redis()
    async with r.pipeline(transaction=True) as pipe:
        pipe.incr(_conn_key(board_id, user_id))
        pipe.expire(_conn_key(board_id, user_id), ttl)
        pipe.sadd(_set_key(board_id), str(user_id))
        pipe.expire(_set_key(board_id), ttl * 4)
        results = await pipe.execute()
    return int(results[0])


async def remove_connection(board_id: int, user_id: int) -> int:
    """Drop one socket. Returns how many remain across all instances (0 == gone)."""
    r = await get_redis()
    remaining = int(await r.decr(_conn_key(board_id, user_id)))
    if remaining <= 0:
        async with r.pipeline(transaction=True) as pipe:
            pipe.delete(_conn_key(board_id, user_id))
            pipe.srem(_set_key(board_id), str(user_id))
            await pipe.execute()
        return 0
    return remaining


async def refresh_presence(board_id: int, user_id: int, ttl: int = PRESENCE_TTL) -> None:
    """Heartbeat: keep the counter alive (recreating it if it had expired)."""
    r = await get_redis()
    key = _conn_key(board_id, user_id)
    async with r.pipeline(transaction=True) as pipe:
        pipe.set(key, 1, nx=True, ex=ttl)  # no-op if the counter still exists
        pipe.expire(key, ttl)
        pipe.sadd(_set_key(board_id), str(user_id))
        pipe.expire(_set_key(board_id), ttl * 4)
        await pipe.execute()


async def get_presence(board_id: int) -> list[int]:
    r = await get_redis()
    members = await r.smembers(_set_key(board_id))
    if not members:
        return []
    async with r.pipeline(transaction=False) as pipe:
        for m in members:
            pipe.exists(_conn_key(board_id, int(m)))
        flags = await pipe.execute()
    alive: list[int] = []
    stale: list[str] = []
    for m, ok in zip(members, flags):
        (alive if ok else stale).append(int(m) if ok else m)
    if stale:
        await r.srem(_set_key(board_id), *stale)
    return sorted(alive)
