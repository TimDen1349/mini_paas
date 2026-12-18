# worker/services/db.py
from __future__ import annotations

import asyncpg

_pool: asyncpg.Pool | None = None


def set_pool(pool: asyncpg.Pool) -> None:
    global _pool
    _pool = pool


def get_pool() -> asyncpg.Pool | None:
    return _pool
