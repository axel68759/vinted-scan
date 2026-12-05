from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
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


TEST_DB_CONTAINER = "vscan-test-db"


async def _ensure_postgres() -> None:
    """Démarre un Postgres jetable (docker) si aucun n'écoute : `uv run pytest -q` suffit."""
    try:
        conn = await asyncpg.connect(ADMIN_DSN, timeout=3)
        await conn.close()
        return
    except (OSError, asyncpg.PostgresError, TimeoutError):
        pass
    docker = shutil.which("docker")
    if docker is None or "VSCAN_TEST_ADMIN_DSN" in os.environ:
        raise RuntimeError(f"Postgres de test injoignable ({ADMIN_DSN}) et docker absent")
    exists = subprocess.run(  # noqa: ASYNC221
        [docker, "inspect", TEST_DB_CONTAINER], capture_output=True, check=False
    )
    if exists.returncode != 0:
        subprocess.run(  # noqa: ASYNC221
            [
                docker,
                "run",
                "-d",
                "--name",
                TEST_DB_CONTAINER,
                "-e",
                "POSTGRES_USER=vscan",
                "-e",
                "POSTGRES_PASSWORD=vscan",
                "-p",
                "127.0.0.1:55432:5432",
                "postgres:16-alpine",
            ],
            check=True,
            capture_output=True,
        )
    else:
        subprocess.run([docker, "start", TEST_DB_CONTAINER], check=True, capture_output=True)  # noqa: ASYNC221
    for _ in range(60):
        try:
            conn = await asyncpg.connect(ADMIN_DSN, timeout=2)
            await conn.close()
            return
        except (OSError, asyncpg.PostgresError, TimeoutError):
            await asyncio.sleep(0.5)
    raise RuntimeError("Postgres de test n'a pas démarré")


@pytest.fixture(scope="session")
async def db_dsn() -> AsyncIterator[str]:
    """Une base neuve par session de tests, migrée, supprimée à la fin."""
    await _ensure_postgres()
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
        " metrics_minute, proxy_state, scraper_heartbeat, market_stats, proxy_traffic, rate_control"
    )
    return pool


@pytest.fixture(autouse=True)
def _no_proxy_bypass(monkeypatch: pytest.MonkeyPatch) -> None:
    """Le VPS définit NO_PROXY=127.0.0.1 : curl contournerait alors les faux proxies locaux."""
    for var in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(var, raising=False)
