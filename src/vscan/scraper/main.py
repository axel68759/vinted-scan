"""Point d'entrée du scraper : migrations, logs, heartbeat, puis le moteur de scraping."""

from __future__ import annotations

import asyncio
import contextlib
import json
import signal
from datetime import UTC, datetime
from typing import Any

import asyncpg

from vscan import __version__
from vscan.config import Settings, get_settings
from vscan.db import connect_pool
from vscan.db.migrate import migrate
from vscan.logs import SINK, get_logger, register_secrets, setup_logging
from vscan.scraper.engine import Engine

log = get_logger("scraper")


async def heartbeat(
    pool: asyncpg.Pool, status: dict[str, Any], platform: str = "vinted", interval: float = 10.0
) -> None:
    started = datetime.now(UTC)
    while True:
        await pool.execute(
            """
            INSERT INTO scraper_heartbeat (platform, started_at, last_beat_at, version, status)
            VALUES ($4, $1, now(), $2, $3::jsonb)
            ON CONFLICT (platform) DO UPDATE SET last_beat_at = now(),
                started_at = EXCLUDED.started_at, version = EXCLUDED.version,
                status = EXCLUDED.status
            """,
            started,
            __version__,
            json.dumps(status, default=str),
            platform,
        )
        await asyncio.sleep(interval)


async def main(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    db_password = settings.db_password.get_secret_value()
    register_secrets(
        [*settings.proxy_list(), settings.dsn(), *([db_password] if len(db_password) >= 8 else [])]
    )
    setup_logging(settings.log_level)
    pool = await connect_pool(settings.dsn(), max_size=8)
    async with pool.acquire() as conn:
        applied = await migrate(conn)
    SINK.start(pool, platform=settings.platform)
    log.info("scraper.start", version=__version__, migrations=applied, platform=settings.platform)
    status: dict[str, Any] = {"state": "running"}
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    engine = Engine(settings, pool, status)
    tasks = [
        asyncio.create_task(heartbeat(pool, status, settings.platform), name="heartbeat"),
        asyncio.create_task(engine.run(), name="engine"),
    ]
    waiter = asyncio.create_task(stop.wait())
    done, _ = await asyncio.wait([*tasks, waiter], return_when=asyncio.FIRST_COMPLETED)
    for t in done:
        if t is not waiter and t.exception():
            log.error("scraper.crash", task=t.get_name(), error=repr(t.exception()))
    log.info("scraper.stop")
    for t in [*tasks, waiter]:
        t.cancel()
    await asyncio.gather(*tasks, waiter, return_exceptions=True)
    await asyncio.sleep(0.6)  # laisse le sink vider les derniers événements
    await SINK.stop()
    await pool.close()
    # Un arrêt sur crash sort en erreur : docker redémarre le conteneur.
    if any(t is not waiter and t.exception() for t in done):
        raise SystemExit(1)


def run() -> None:
    asyncio.run(main())
