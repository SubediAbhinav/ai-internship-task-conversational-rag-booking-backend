from __future__ import annotations

import os
from typing import Optional

from redis import Redis

# Redis configuration via environment variables
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))

# decode_responses=True -> return str instead of bytes
redis_client: Redis = Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    db=REDIS_DB,
    decode_responses=True,
)


def get_redis() -> Redis:
    """
    Return the shared Redis client.

    We don't connect on import; the client connects lazily on first command.
    """
    return redis_client


def ping_redis() -> bool:
    """
    Simple health check for Redis. Returns True if ping succeeds, False otherwise.
    """
    try:
        return bool(redis_client.ping())
    except Exception:
        return False