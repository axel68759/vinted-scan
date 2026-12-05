"""Migrations SQL simples : fichiers `migrations/NNN_*.sql` appliqués dans l'ordre, une fois."""

from __future__ import annotations

import asyncio
from importlib import resources

import asyncpg

from vscan.config import get_settings
from vscan.db import Conn

# Verrou consultatif : deux processus ne migrent pas en même temps. Négatif pour ne jamais
# croiser les verrous par id d'annonce (positifs) de repo.upsert_items.
_LOCK_ID = -7_314_221


def _migrations() -> list[tuple[str, str]]:
    files = resources.files("vscan.db") / "migrations"
    out = [
        (f.name, f.read_text(encoding="utf-8")) for f in files.iterdir() if f.name.endswith(".sql")
    ]
    return sorted(out)


async def migrate(conn: Conn) -> list[str]:
    applied: list[str] = []
    await conn.execute("SELECT pg_advisory_lock($1)", _LOCK_ID)
    try:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r["name"] for r in await conn.fetch("SELECT name FROM schema_migrations")}
        for name, sql in _migrations():
            if name in done:
                continue
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute("INSERT INTO schema_migrations (name) VALUES ($1)", name)
            applied.append(name)
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", _LOCK_ID)
    return applied


async def _main() -> None:
    conn = await asyncpg.connect(get_settings().dsn())
    try:
        applied = await migrate(conn)
        print(f"migrations appliquées : {applied or 'aucune'}")
    finally:
        await conn.close()


def run() -> None:
    asyncio.run(_main())
