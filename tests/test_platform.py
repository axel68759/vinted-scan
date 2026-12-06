"""Plusieurs plateformes dans la même base (chantier leboncoin, étape 2 ; critères 5 et 7)."""

from __future__ import annotations

import uuid

import asyncpg

from tests.conftest import ADMIN_DSN
from tests.test_repo import item
from tests.test_stats import seed
from vscan.config import Settings
from vscan.db.migrate import _migrations, migrate
from vscan.db.repo import upsert_catalogs, upsert_items
from vscan.scraper.scheduler import Scheduler
from vscan.sources.base import Catalog
from vscan.stats import compute_market_stats, find_deals


async def test_same_id_on_two_platforms_are_two_items(clean: asyncpg.Pool) -> None:
    await upsert_items(clean, [item(1, price=1000)], source="feed", catalog_id=10)
    r = await upsert_items(
        clean,
        [item(1, price=4000, city="Lille", zipcode="59000", catalog_id=22)],
        source="feed",
        platform="leboncoin",
    )
    assert r.new_ids == [1]  # nouvelle pour leboncoin, même si Vinted a un id 1
    rows = await clean.fetch(
        "SELECT platform, price_cents, catalog_id, city, zipcode FROM items ORDER BY platform"
    )
    assert [tuple(x) for x in rows] == [
        ("leboncoin", 4000, 22, "Lille", "59000"),  # catégorie lue dans l'annonce
        ("vinted", 1000, 10, None, None),
    ]
    # Un changement de prix leboncoin ne touche ni l'annonce ni l'historique Vinted.
    await upsert_items(clean, [item(1, price=3500)], source="feed", platform="leboncoin")
    hist = await clean.fetch(
        "SELECT platform, count(*) FROM item_price_history GROUP BY 1 ORDER BY 1"
    )
    assert [tuple(x) for x in hist] == [("leboncoin", 2), ("vinted", 1)]
    assert await clean.fetchval("SELECT price_cents FROM items WHERE platform = 'vinted'") == 1000


async def test_deal_groups_never_mix_platforms(clean: asyncpg.Pool) -> None:
    """Critère 7 : même catégorie, marque et état sur deux plateformes = deux groupes."""
    await seed(clean)  # Vinted : grand groupe (cat. 10, Nike, Bon état) et une affaire, id 1
    await upsert_catalogs(
        clean, {10: Catalog(10, "Autre chose", None, None, 0, "Autre chose")}, "leboncoin"
    )
    # Leboncoin : 30 annonces très chères dans un groupe aux mêmes clés. Mélangées à Vinted,
    # elles tireraient la médiane vers le haut et feraient de toutes les annonces Vinted des
    # « affaires ».
    lbc = [item(5000 + i, price=50_000, brand="Nike", condition="Bon état") for i in range(30)]
    await upsert_items(clean, lbc, source="feed", catalog_id=10, platform="leboncoin")
    await compute_market_stats(clean, 30, "vinted")
    await compute_market_stats(clean, 30, "leboncoin")
    groups = await clean.fetch(
        "SELECT platform, n, median_cents FROM market_stats WHERE catalog_id = 10"
        " AND brand = 'Nike' ORDER BY platform"
    )
    assert [(g["platform"], g["n"]) for g in groups] == [("leboncoin", 30), ("vinted", 31)]
    assert groups[0]["median_cents"] == 50_000 and groups[1]["median_cents"] < 5000
    deals = await find_deals(clean, min_group=20, max_ratio=0.6)
    assert [(d["platform"], d["id"]) for d in deals] == [("vinted", 1)]
    # Recalculer une plateforme ne vide pas l'autre.
    await compute_market_stats(clean, 30, "leboncoin")
    assert await clean.fetchval("SELECT count(*) FROM market_stats WHERE platform = 'vinted'")
    # Le sous-arbre d'une catégorie reste dans sa plateforme.
    only_lbc = await find_deals(
        clean, min_group=20, max_ratio=0.6, catalog_id=10, platform="leboncoin"
    )
    assert only_lbc == []


async def test_cursors_are_per_platform(clean: asyncpg.Pool) -> None:
    s = Settings(backfill_enabled=False)
    v = Scheduler(s, clean, platform="vinted")
    lbc = Scheduler(s, clean, global_feed=False, platform="leboncoin")
    await v.load()
    await lbc.load()
    assert await v.ensure_cursors([22, 23]) == 3  # global + 2 catégories
    assert await lbc.ensure_cursors([22]) == 1  # mêmes clés « feed:22 », autre plateforme
    rows = await clean.fetch("SELECT platform, key FROM scrape_cursors ORDER BY 1, 2")
    assert [tuple(r) for r in rows] == [
        ("leboncoin", "feed:22"),
        ("vinted", "feed:22"),
        ("vinted", "feed:23"),
        ("vinted", "global"),
    ]
    # Rechargés depuis la base, chaque planificateur ne voit que ses propres curseurs.
    fresh = Scheduler(s, clean, global_feed=False, platform="leboncoin")
    await fresh.load()
    assert sorted(fresh.cursors) == ["feed:22"]
    assert all(c.catalog_id == 22 for c in fresh.cursors.values())
    # Le retrait des catégories disparues ne touche que sa plateforme.
    await lbc.ensure_cursors([99])
    assert (
        await clean.fetchval("SELECT count(*) FROM scrape_cursors WHERE platform = 'vinted'") == 3
    )
    # Une plateforme sans flux global retire un curseur « global » hérité.
    await clean.execute(
        "INSERT INTO scrape_cursors (platform, key, kind)"
        " VALUES ('leboncoin', 'global', 'global_feed')"
    )
    again = Scheduler(s, clean, global_feed=False, platform="leboncoin")
    await again.load()
    await again.ensure_cursors([99])
    assert "global" not in again.cursors
    assert not await clean.fetchval(
        "SELECT count(*) FROM scrape_cursors WHERE platform = 'leboncoin' AND key = 'global'"
    )


async def test_migration_006_keeps_vinted_data() -> None:
    """Critère 5 : une base à l'état 005, avec des données Vinted, passe en 006 sans perte."""
    name = f"vscan_mig_{uuid.uuid4().hex[:8]}"
    admin = await asyncpg.connect(ADMIN_DSN)
    await admin.execute(f'CREATE DATABASE "{name}"')
    conn = await asyncpg.connect(ADMIN_DSN.rsplit("/", 1)[0] + "/" + name)
    try:
        before_006 = [(n, sql) for n, sql in _migrations() if n < "006"]
        await conn.execute(
            "CREATE TABLE schema_migrations (name text PRIMARY KEY,"
            " applied_at timestamptz NOT NULL DEFAULT now())"
        )
        for n, sql in before_006:
            await conn.execute(sql)
            await conn.execute("INSERT INTO schema_migrations (name) VALUES ($1)", n)
        await conn.execute(
            """
            INSERT INTO catalogs (id, title, depth, is_leaf, path) VALUES (10, 'S', 0, true, 'S');
            INSERT INTO items (id, title, price_cents, catalog_id, url, source)
                SELECT g, 't' || g, 100 * g, 10, 'https://x/' || g, 'catalog_feed'
                FROM generate_series(1, 500) g;
            INSERT INTO item_price_history (item_id, price_cents)
                SELECT id, price_cents FROM items;
            INSERT INTO scrape_cursors (key, kind, catalog_id)
                VALUES ('feed:10', 'catalog_feed', 10);
            INSERT INTO scraper_heartbeat (id, started_at, last_beat_at, version)
                VALUES (1, now(), now(), '0.1');
            INSERT INTO market_snapshot (id, payload) VALUES (1, '{}');
            UPDATE proxy_traffic SET bytes = 1234;
            UPDATE rate_control SET level = 1;
            """
        )
        assert await migrate(conn) == ["006_platform.sql"]
        counts = {
            t: await conn.fetchval(
                f"SELECT count(*) FILTER (WHERE platform = 'vinted') || '/' || count(*) FROM {t}"
            )
            for t in (
                "items",
                "item_price_history",
                "catalogs",
                "scrape_cursors",
                "scraper_heartbeat",
                "proxy_traffic",
                "rate_control",
            )
        }
        assert counts == {
            "items": "500/500",
            "item_price_history": "500/500",
            "catalogs": "1/1",
            "scrape_cursors": "1/1",
            "scraper_heartbeat": "1/1",
            "proxy_traffic": "1/1",
            "rate_control": "1/1",
        }
        assert (
            await conn.fetchval("SELECT bytes FROM proxy_traffic WHERE platform = 'vinted'") == 1234
        )
        assert await conn.fetchval("SELECT level FROM rate_control WHERE platform = 'vinted'") == 1
        assert await conn.fetchval("SELECT scope FROM market_snapshot") == "vinted"
        # Revue #22 : statistiques de la colonne dès la migration (estimations de l'API).
        assert await conn.fetchval(
            "SELECT count(*) FROM pg_stats WHERE tablename = 'items' AND attname = 'platform'"
        )
        assert await conn.fetchval("SELECT sum(price_cents) FROM items") == 100 * 500 * 501 // 2
    finally:
        await conn.close()
        await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        await admin.close()
