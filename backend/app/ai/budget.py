"""Coordinate per-provider request budgets across the API and prefork workers."""

import time
from contextlib import contextmanager
from functools import lru_cache
from uuid import uuid4

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import settings


@lru_cache
def broker():
    return redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=0.3,
        socket_timeout=0.4,
        retry=Retry(NoBackoff(), 0),
    )


class Exhausted(Exception):
    pass


@contextmanager
def permit(provider):
    key = f"civic:budget:{provider}"
    minute = f"{key}:{int(time.time() // 60)}"
    slot = str(uuid4())
    pool = broker()
    started = time.time()
    try:
        acquired = pool.eval(
            """
        redis.call('ZREMRANGEBYSCORE',KEYS[2],'-inf',ARGV[1])
        if redis.call('ZCARD',KEYS[2])>=tonumber(ARGV[2]) or redis.call('EXISTS',KEYS[3])==1 then return 0 end
        local n=redis.call('INCR',KEYS[1])
        redis.call('EXPIRE',KEYS[1],90)
        if n>tonumber(ARGV[3]) then return 0 end
        redis.call('ZADD',KEYS[2],ARGV[4],ARGV[5])
        redis.call('EXPIRE',KEYS[2],180)
        return 1
        """,
            3,
            minute,
            key,
            key + ":paused",
            started,
            settings.provider_concurrency,
            settings.provider_rpm,
            started + 125,
            slot,
        )
    except redis.RedisError:
        raise Exhausted from None
    if not acquired:
        raise Exhausted
    try:
        yield
    finally:
        try:
            pool.zrem(key, slot)
        except redis.RedisError:
            pass


def pause(provider):
    try:
        broker().setex(f"civic:budget:{provider}:paused", 60, "1")
    except redis.RedisError:
        pass
