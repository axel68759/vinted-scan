"""Healthcheck du conteneur scraper : le heartbeat en base doit avoir moins de 90 s."""

from __future__ import annotations

import asyncio
import sys

import asyncpg

from vscan.config import get_settings

MAX_AGE_S = 90


async def check() -> bool:
    settings = get_settings()
    conn = await asyncpg.connect(settings.dsn(), timeout=4)
    try:
        age = await conn.fetchval(
            "SELECT extract(epoch FROM now() - last_beat_at) FROM scraper_heartbeat"
            " WHERE platform = $1",
            settings.platform,
        )
    finally:
        await conn.close()
    return age is not None and float(age) < MAX_AGE_S


def main() -> None:
    try:
        ok = asyncio.run(check())
    except (OSError, asyncpg.PostgresError, TimeoutError):
        ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
