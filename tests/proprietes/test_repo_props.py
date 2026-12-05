from __future__ import annotations

import asyncpg
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.test_repo import item
from vscan.db.repo import upsert_items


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
