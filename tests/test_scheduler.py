"""Régressions de la relecture n° 1 de la PR #5 (planificateur)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from tests.test_repo import item
from vscan.config import Settings
from vscan.db.repo import upsert_items
from vscan.scraper.scheduler import (
    BACKFILL_SHARE,
    RETRY_DELAY_S,
    RETRY_MAX_S,
    Scheduler,
    feed_key,
    retry_delay,
)


def settings(**kw: object) -> Settings:
    return Settings(backfill_max_depth=3, backfill_cycle_s=0, **kw)  # type: ignore[arg-type]


async def test_attributed_counts_items_first_seen_without_catalog(clean: asyncpg.Pool) -> None:
    # Le flux global voit d'abord les annonces (sans catégorie)…
    await upsert_items(clean, [item(1), item(2)], source="global_feed")
    # … puis le flux de la catégorie : elles comptent comme « nouvelles pour ce flux ».
    res = await upsert_items(clean, [item(1), item(2), item(3)], source="feed", catalog_id=5)
    assert res.new == 1 and res.attributed == 2
    # Une fois rattachées, elles ne le sont plus.
    res = await upsert_items(clean, [item(1), item(2), item(3)], source="feed", catalog_id=5)
    assert res.new == 0 and res.attributed == 0


def test_retry_delay_backs_off_and_caps() -> None:
    assert retry_delay(1) == RETRY_DELAY_S
    assert retry_delay(2) == 2 * RETRY_DELAY_S
    assert retry_delay(3) > retry_delay(2)
    assert retry_delay(50) == RETRY_MAX_S


async def test_split_failure_leaves_parent_pending(clean: asyncpg.Pool) -> None:
    s = Scheduler(settings(), clean)
    await s.ensure_cursors([10])
    parent = next(c for c in s.cursors.values() if c.kind == "backfill")

    class BrokenPool:
        def acquire(self) -> object:
            raise asyncpg.PostgresConnectionError("coupure")

    s.db = BrokenPool()  # type: ignore[assignment]
    with pytest.raises(asyncpg.PostgresError):
        await s.split(parent)
    assert parent.state == "pending"
    assert all(c.parent_key is None for c in s.cursors.values())
    s.db = clean
    children = await s.split(parent)
    assert len(children) == 2 and parent.state == "split"
    state = await clean.fetchval("SELECT state FROM scrape_cursors WHERE key = $1", parent.key)
    assert state == "split"


async def test_new_cycle_resets_all_done_backfill_at_once(clean: asyncpg.Pool) -> None:
    s = Scheduler(settings(), clean)
    await s.ensure_cursors([10, 11])
    await clean.execute("UPDATE scrape_cursors SET state = 'done' WHERE kind = 'backfill'")
    for c in s.cursors.values():
        if c.kind == "backfill":
            c.state = "done"
            c.last_run_at = datetime.now(UTC) - timedelta(hours=1)
    assert await s.maybe_new_cycle()
    rows = await clean.fetch("SELECT state, cycle FROM scrape_cursors WHERE kind = 'backfill'")
    assert rows and {(r["state"], r["cycle"]) for r in rows} == {("pending", 1)}
    # Un rechargement (redémarrage) voit le même état que la mémoire.
    s2 = Scheduler(settings(), clean)
    await s2.load()
    assert {c.state for c in s2.cursors.values() if c.kind == "backfill"} == {"pending"}


async def test_cursors_of_retired_catalogs_are_removed(clean: asyncpg.Pool) -> None:
    s = Scheduler(settings(), clean)
    await s.ensure_cursors([10, 11])
    await s.ensure_cursors([10])
    assert all(c.catalog_id in (None, 10) for c in s.cursors.values())
    left = await clean.fetchval("SELECT count(*) FROM scrape_cursors WHERE catalog_id = 11")
    assert left == 0
    # Un arbre vide (échec de lecture) ne supprime rien.
    await s.ensure_cursors([])
    assert feed_key(10) in s.cursors


async def test_backfill_gets_its_share_when_feeds_are_always_due(clean: asyncpg.Pool) -> None:
    s = Scheduler(settings(), clean)
    await s.ensure_cursors(list(range(100, 140)))
    past = datetime.now(UTC) - timedelta(seconds=1)
    for c in s.cursors.values():
        c.next_run_at = past
    s.cursors.pop("global", None)
    kinds = []
    for _ in range(BACKFILL_SHARE * 4):
        picked = s.pick()
        assert picked is not None
        kinds.append(picked.kind)
        s.in_flight.add(picked.key)
    assert kinds.count("backfill") == 4
    assert kinds.count("catalog_feed") == BACKFILL_SHARE * 4 - 4
