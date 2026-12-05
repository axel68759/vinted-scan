"""Essai réel minimal : arbre des catégories + 2 pages d'une catégorie, via le Fetcher."""

import asyncio

from vscan.config import Settings
from vscan.logs import setup_logging
from vscan.scraper.client import Fetcher
from vscan.scraper.metrics import Metrics
from vscan.scraper.proxies import ProxyPool
from vscan.vinted import flatten_catalogs, iter_leaves, search_params


async def main() -> None:
    setup_logging("INFO", persist=False)
    s = Settings(proxy_urls="", proxy_interval_s=2.0)
    f = Fetcher(s, ProxyPool.from_settings(s), Metrics())
    try:
        cats = flatten_catalogs(await f.catalog_tree())
        leaves = list(iter_leaves(cats))
        print(f"catégories={len(cats)} feuilles={len(leaves)}")
        for page in (1, 2):
            r = await f.items(search_params(page=page, catalog_id=leaves[0].id))
            assert r.page is not None
            it = r.page.items[0]
            print(
                f"page={page} outcome={r.outcome} n={len(r.page.items)} total={r.page.total_entries} "
                f"exemple: {it.title[:30]!r} {it.price_cents}c brand={it.brand} cond={it.condition}"
            )
    finally:
        await f.close()


asyncio.run(main())
