"""Critère 8 du contrat : bonnes affaires sous la médiane d'un groupe assez grand."""

from __future__ import annotations

import asyncpg

from tests.test_repo import item
from vscan.db.repo import upsert_catalogs, upsert_items
from vscan.stats import compute_market_stats, find_deals, market_overview, refresh_market_snapshot
from vscan.vinted import Catalog


async def seed(pool: asyncpg.Pool) -> None:
    await upsert_catalogs(
        pool,
        {
            1: Catalog(1, "Hommes", None, None, 0, "Hommes", [10, 11]),
            10: Catalog(10, "Sneakers", None, 1, 1, "Hommes > Sneakers"),
            11: Catalog(11, "Vestes", None, 1, 1, "Hommes > Vestes"),
        },
    )
    # Grand groupe (catégorie 10, Nike, Bon état) : 30 annonces autour de 40 €, plus une à 10 €.
    big = [
        item(1000 + i, price=3500 + i * 30, brand="Nike", condition="Bon état") for i in range(30)
    ]
    big.append(item(1, price=1000, brand="Nike", condition="Bon état"))
    await upsert_items(pool, big, source="catalog_feed", catalog_id=10)
    # Petit groupe (catégorie 11) : 6 annonces, dont une très basse, mais groupe trop petit.
    small = [item(2000 + i, price=5000, brand="Zara", condition="Bon état") for i in range(5)]
    small.append(item(2, price=500, brand="Zara", condition="Bon état"))
    await upsert_items(pool, small, source="catalog_feed", catalog_id=11)


async def test_deal_listed_only_in_large_enough_group(clean: asyncpg.Pool) -> None:
    await seed(clean)
    assert await compute_market_stats(clean, 30) == 2
    median = await clean.fetchval(
        "SELECT median_cents FROM market_stats WHERE catalog_id = 10 AND brand = 'Nike'"
    )
    assert 3500 <= median <= 4500
    deals = await find_deals(clean, min_group=20, max_ratio=0.6)
    ids = [d["id"] for d in deals]
    assert ids == [1]  # l'annonce à 10 € du grand groupe, pas celle du petit groupe
    d = deals[0]
    assert d["ratio"] < 0.3 and d["group_n"] == 31 and d["catalog_path"] == "Hommes > Sneakers"
    # Recalcul idempotent (remplacement atomique).
    assert await compute_market_stats(clean, 30) == 2


async def test_market_overview_and_snapshot(clean: asyncpg.Pool) -> None:
    await seed(clean)
    m = await market_overview(clean, 30)
    assert m["top_catalogs"][0]["catalog_id"] == 10 and m["top_catalogs"][0]["n"] == 31
    assert {b["brand"] for b in m["top_brands"]} == {"Nike", "Zara"}
    assert sum(h["n"] for h in m["price_histogram"]) == 37
    assert m["daily"][0]["new_items"] == 37
    # Une catégorie parente couvre ses sous-catégories.
    sub = await market_overview(clean, 30, catalog_id=1)
    assert sum(h["n"] for h in sub["price_histogram"]) == 37
    only = await market_overview(clean, 30, catalog_id=11)
    assert sum(h["n"] for h in only["price_histogram"]) == 6
    await refresh_market_snapshot(clean, 30)
    assert await clean.fetchval("SELECT count(*) FROM market_snapshot") == 1
