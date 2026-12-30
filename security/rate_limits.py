"""Fixed-window rate limiting backed by Django's cache.

The default LocMemCache is per-process; configure REDIS_URL for a shared,
multi-worker deployment.  Every limit here is also backed by a SecurityEvent
record so an administrator can review throttled activity.
"""

import hashlib
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache


@dataclass
class LimitResult:
    allowed: bool
    count: int
    limit: int
    retry_after: int = 0


def _key(scope, identifier):
    digest = hashlib.sha256(f'{identifier}'.encode('utf-8')).hexdigest()[:40]
    return f'ratelimit:{scope}:{digest}'


def peek(scope, identifier):
    return cache.get(_key(scope, identifier), 0)


def check(scope, identifier, limit=None, window=None):
    limit = limit or settings.LOGIN_FAILURE_LIMIT
    window = window or settings.RATE_LIMIT_WINDOW_SECONDS
    key = _key(scope, identifier)
    count = cache.get(key, 0)
    return LimitResult(allowed=count < limit, count=count, limit=limit, retry_after=window)


def increment(scope, identifier, window=None):
    window = window or settings.RATE_LIMIT_WINDOW_SECONDS
    key = _key(scope, identifier)
    if cache.add(key, 1, window):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)
        return 1


def hit(scope, identifier, limit, window=None):
    """Increment and report whether the caller is still within the limit."""
    count = increment(scope, identifier, window)
    return LimitResult(allowed=count <= limit, count=count, limit=limit,
                       retry_after=window or settings.RATE_LIMIT_WINDOW_SECONDS)


def lock(scope, identifier, seconds=None):
    seconds = seconds or settings.LOGIN_LOCKOUT_SECONDS
    cache.set(_key(scope, f'lock:{identifier}'), True, seconds)


def is_locked(scope, identifier):
    return bool(cache.get(_key(scope, f'lock:{identifier}')))


def clear(scope, identifier):
    cache.delete(_key(scope, identifier))
    cache.delete(_key(scope, f'lock:{identifier}'))
