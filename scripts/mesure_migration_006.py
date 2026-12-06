"""Durée de la migration 006 (colonne `platform`) sur N annonces synthétiques (critère 5).

Base jetable sur le Postgres de test (127.0.0.1:55432), jamais la production.
Usage : uv run python scripts/mesure_migration_006.py 1000000
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid

import asyncpg

from vscan.db.migrate import _migrations, migrate

ADMIN = os.environ.get("VSCAN_TEST_ADMIN_DSN", "postgresql://vscan:vscan@localhost:55432/postgres")


async def main(n: int) -> None:
    name = f"vscan_mesure_{uuid.uuid4().hex[:8]}"
    admin = await asyncpg.connect(ADMIN)
    await admin.execute(f'CREATE DATABASE "{name}"')
    conn = await asyncpg.connect(ADMIN.rsplit("/", 1)[0] + "/" + name)
    try:
        await conn.execute(
            "CREATE TABLE schema_migrations (name text PRIMARY KEY,"
            " applied_at timestamptz NOT NULL DEFAULT now())"
        )
        for mig, sql in _migrations():
            if mig >= "006":
                break
            await conn.execute(sql)
            await conn.execute("INSERT INTO schema_migrations (name) VALUES ($1)", mig)
        t = time.perf_counter()
        await conn.execute(
            """
            INSERT INTO items (id, title, price_cents, brand, condition, catalog_id, url, source,
                               first_seen_at)
            SELECT g, 'annonce ' || g, 100 + g % 50000, 'marque' || g % 300, 'Bon état',
                   g % 2500, 'https://www.vinted.fr/items/' || g, 'catalog_feed',
                   now() - (g % 30) * interval '1 day'
            FROM generate_series(1, $1) g
            """,
            n,
        )
        await conn.execute(
            "INSERT INTO item_price_history (item_id, price_cents) SELECT id, price_cents FROM items"
        )
        await conn.execute("ANALYZE")
        size = await conn.fetchval("SELECT pg_size_pretty(pg_total_relation_size('items'))")
        print(f"remplissage : {time.perf_counter() - t:.1f} s, items = {size}")
        t = time.perf_counter()
        applied = await migrate(conn)
        print(f"migration {applied} sur {n} annonces : {time.perf_counter() - t:.1f} s")
    finally:
        await conn.close()
        await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        await admin.close()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1_000_000))
