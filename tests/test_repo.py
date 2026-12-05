from __future__ import annotations

import asyncpg
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vscan.db.repo import upsert_catalogs, upsert_items
from vscan.vinted import Catalog, Item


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


@settings(
    max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(st.lists(st.tuples(st.integers(1, 50), st.integers(0, 5000)), max_size=40))
async def test_upsert_idempotent(clean: asyncpg.Pool, batch: list[tuple[int, int]]) -> None:
    await clean.execute("TRUNCATE items, item_price_history")
    items = [item(i, p) for i, p in batch]
    await upsert_items(clean, items, source="feed")
    snap1 = await clean.fetch("SELECT id, price_cents FROM items ORDER BY id")
    hist1 = await clean.fetchval("SELECT count(*) FROM item_price_history")
    again = await upsert_items(clean, items, source="feed")
    assert again.new == 0 and again.price_changed == 0
    assert await clean.fetch("SELECT id, price_cents FROM items ORDER BY id") == snap1
    assert await clean.fetchval("SELECT count(*) FROM item_price_history") == hist1
    # Dernière valeur gagnante pour un id répété dans le lot.
    last = {i: p for i, p in batch}
    assert {r["id"]: r["price_cents"] for r in snap1} == last


async def test_upsert_catalogs(clean: asyncpg.Pool) -> None:
    cats = {1: Catalog(1, "A", None, None, 0, "A", [2]), 2: Catalog(2, "B", None, 1, 1, "A > B")}
    assert await upsert_catalogs(clean, cats) == 2
    assert await upsert_catalogs(clean, cats) == 2
    rows = await clean.fetch("SELECT id, is_leaf FROM catalogs ORDER BY id")
    assert [(r["id"], r["is_leaf"]) for r in rows] == [(1, False), (2, True)]
