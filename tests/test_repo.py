from __future__ import annotations

import asyncpg

from vscan.db.repo import upsert_catalogs, upsert_items
from vscan.sources.vinted import Catalog, Item


def item(i: int, price: int = 1000, **kw: object) -> Item:
    base = dict(
        id=i,
        title=f"t{i}",
        price_cents=price,
        currency="EUR",
        total_price_cents=None,
        brand="Nike",
        size="M",
        condition="Bon état",
        seller_id=1,
        seller_business=False,
        url=f"https://x/{i}",
        photo_url=None,
        favourite_count=0,
        view_count=0,
        promoted=False,
    )
    base.update(kw)
    return Item(**base)  # type: ignore[arg-type]


async def test_upsert_new_then_update_and_price_history(clean: asyncpg.Pool) -> None:
    r1 = await upsert_items(clean, [item(1), item(2)], source="feed")
    assert sorted(r1.new_ids) == [1, 2] and r1.updated == 0
    r2 = await upsert_items(clean, [item(1, price=800), item(2)], source="feed", catalog_id=7)
    assert r2.new == 0 and r2.updated == 2 and r2.price_changed == 1
    rows = await clean.fetch(
        "SELECT item_id, price_cents FROM item_price_history ORDER BY seen_at, item_id"
    )
    assert [(r["item_id"], r["price_cents"]) for r in rows] == [(1, 1000), (2, 1000), (1, 800)]
    assert await clean.fetchval("SELECT catalog_id FROM items WHERE id = 2") == 7
    # Une source sans catégorie n'efface pas la catégorie connue.
    await upsert_items(clean, [item(2)], source="feed", catalog_id=None)
    assert await clean.fetchval("SELECT catalog_id FROM items WHERE id = 2") == 7


async def test_upsert_catalogs(clean: asyncpg.Pool) -> None:
    cats = {1: Catalog(1, "A", None, None, 0, "A", [2]), 2: Catalog(2, "B", None, 1, 1, "A > B")}
    assert await upsert_catalogs(clean, cats) == 2
    assert await upsert_catalogs(clean, cats) == 2
    rows = await clean.fetch("SELECT id, is_leaf FROM catalogs ORDER BY id")
    assert [(r["id"], r["is_leaf"]) for r in rows] == [(1, False), (2, True)]


async def test_concurrent_upserts_of_same_new_items(clean: asyncpg.Pool) -> None:
    """Deux lots simultanés avec les mêmes annonces nouvelles, dans l'ordre inverse :
    pas d'interblocage, chaque annonce comptée une seule fois comme nouvelle."""
    import asyncio

    a = [item(i) for i in range(100, 160)]
    b = list(reversed(a))
    for _ in range(5):
        await clean.execute("TRUNCATE items, item_price_history")
        r1, r2 = await asyncio.gather(
            upsert_items(clean, a, source="feed"), upsert_items(clean, b, source="feed")
        )
        assert r1.new + r2.new == 60 and r1.updated + r2.updated == 60
        assert await clean.fetchval("SELECT count(*) FROM item_price_history") == 60


async def test_huge_price_fits(clean: asyncpg.Pool) -> None:
    r = await upsert_items(clean, [item(1, price=2_500_000_000)], source="feed")
    assert r.new == 1
    assert await clean.fetchval("SELECT price_cents FROM items WHERE id = 1") == 2_500_000_000


async def test_large_batch_is_chunked(clean: asyncpg.Pool) -> None:
    r = await upsert_items(clean, [item(i) for i in range(1, 1001)], source="feed")
    assert r.new == 1000 and await clean.fetchval("SELECT count(*) FROM items") == 1000


async def test_hostile_text_is_stored(clean: asyncpg.Pool) -> None:
    from vscan.sources.vinted import parse_item

    it = parse_item({"id": 5, "title": "a\x00b\ud800c", "price": {"amount": "1"}})
    assert it is not None
    assert (await upsert_items(clean, [it], source="feed")).new == 1
    assert await clean.fetchval("SELECT title FROM items WHERE id = 5") == "ab?c"


async def test_catalogs_missing_from_tree_stop_being_leaves(clean: asyncpg.Pool) -> None:
    a = Catalog(1, "A", None, None, 0, "A")
    b = Catalog(2, "B", None, None, 0, "B")
    await upsert_catalogs(clean, {1: a, 2: b})
    await upsert_catalogs(clean, {1: a})
    rows = await clean.fetch("SELECT id, is_leaf FROM catalogs ORDER BY id")
    assert [(r["id"], r["is_leaf"]) for r in rows] == [(1, True), (2, False)]
