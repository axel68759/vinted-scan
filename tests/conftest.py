from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import asyncpg
import pytest

from vscan.db.migrate import migrate

FIXTURES = Path(__file__).parent / "fixtures"
ADMIN_DSN = os.environ.get(
    "VSCAN_TEST_ADMIN_DSN", "postgresql://vscan:vscan@localhost:55432/postgres"
)


@pytest.fixture(scope="session")
async def db_dsn() -> AsyncIterator[str]:
    """Une base neuve par session de tests, migrée, supprimée à la fin."""
    name = f"vscan_test_{uuid.uuid4().hex[:8]}"
    admin = await asyncpg.connect(ADMIN_DSN)
    await admin.execute(f'CREATE DATABASE "{name}"')
    dsn = ADMIN_DSN.rsplit("/", 1)[0] + "/" + name
    conn = await asyncpg.connect(dsn)
    await migrate(conn)
    await conn.close()
    try:
        yield dsn
    finally:
        await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        await admin.close()


@pytest.fixture(scope="session")
async def pool(db_dsn: str) -> AsyncIterator[asyncpg.Pool]:
    p = await asyncpg.create_pool(db_dsn, min_size=1, max_size=5)
    assert p is not None
    yield p
    await p.close()


@pytest.fixture
async def clean(pool: asyncpg.Pool) -> asyncpg.Pool:
    await pool.execute(
        "TRUNCATE items, item_price_history, catalogs, scrape_cursors, scrape_events,"
        " metrics_minute, proxy_state, scraper_heartbeat, market_stats"
    )
    return pool
