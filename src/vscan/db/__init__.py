"""Accès Postgres (asyncpg)."""

from __future__ import annotations

from typing import Any

import asyncpg
from asyncpg.pool import PoolConnectionProxy

# Une connexion directe ou empruntée au pool.
type Conn = asyncpg.Connection[Any] | PoolConnectionProxy[Any]


async def connect_pool(dsn: str, *, min_size: int = 1, max_size: int = 10) -> asyncpg.Pool:
    pool = await asyncpg.create_pool(dsn, min_size=min_size, max_size=max_size)
    assert pool is not None
    return pool
