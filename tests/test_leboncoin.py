"""Source leboncoin (chantier leboncoin, étape 3A) : parseur, moteur contre le faux leboncoin,
isolation des plateformes (critère 4)."""

from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path

import asyncpg

from tests.fake_leboncoin.harness import fake_leboncoin
from tests.fake_vinted.harness import fake_vinted
from tests.test_engine import settings_for
from vscan.config import Settings
from vscan.logs import setup_logging
from vscan.scraper.engine import Engine
from vscan.sources import make_source
from vscan.sources.base import SearchQuery
from vscan.sources.leboncoin import LeboncoinSource, catalog_tree, euro_bounds, parse_ad

FIXTURE = Path(__file__).parent / "fixtures" / "leboncoin" / "search_forme_publique.json"


def lbc_settings(url: str, proxies: list[str], **kw: object) -> Settings:
    base: dict[str, object] = dict(
        platform="leboncoin",
        lbc_web_url=url,
        lbc_api_url=url,
        proxy_urls=",".join(proxies),
        proxy_interval_s=0.02,
        proxy_interval_min_s=0.01,
        request_timeout_s=5,
        catalog_feed_min_interval_s=0.5,
        backfill_max_depth=1,
        catalog_refresh_interval_s=3600,
    )
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


def test_parse_fixture_keeps_only_allowed_personal_data() -> None:
    data = json.loads(FIXTURE.read_text())
    src = LeboncoinSource(Settings(platform="leboncoin"))
    page = src.parse_page(data, SearchQuery(page=2))
    assert [it.id for it in page.items] == [2_871_000_001, 2_871_000_002]
    assert page.skipped == 1  # l'annonce sans prix
    assert page.current_page == 2 and page.total_entries == 1234 and page.per_page == 35
    a, b = page.items
    assert (a.title, a.price_cents, a.brand, a.condition, a.size) == (
        "Veste Levi's",
        4500,
        "Levi's",
        "Très bon état",
        "M",
    )
    assert (a.city, a.zipcode, a.seller_id, a.seller_business, a.catalog_id) == (
        "Lille",
        "59000",
        41_234,
        False,
        22,
    )
    assert a.photo_url == "https://img.leboncoin.fr/api/v1/lbcpb1/images/aa/thumb.jpg"
    assert a.url == "https://www.leboncoin.fr/ad/vetements/2871000001"
    # Prix en centimes quand il est donné, vendeur pro, url relative, sans photo.
    assert (b.price_cents, b.seller_business, b.brand, b.city) == (12_990, True, None, None)
    assert b.url == "https://www.leboncoin.fr/ad/2871000002" and b.photo_url is None
    # Jamais le nom du vendeur ni les coordonnées : l'Item n'a aucun champ pour eux.
    assert "Jean D." not in repr(page) and "50.63" not in repr(page)


def test_parse_ad_rejects_unsafe_links() -> None:
    raw = {"list_id": 7, "subject": "x", "price": [3], "url": "javascript:alert(1)"}
    raw["images"] = {"thumb_url": "javascript:alert(2)"}
    it = parse_ad(raw)
    assert it is not None and it.url == "https://www.leboncoin.fr/ad/7" and it.photo_url is None


def test_search_body_category_price_and_offset() -> None:
    src = make_source(Settings(platform="leboncoin", lbc_api_url="http://api.test"))
    assert isinstance(src, LeboncoinSource)
    req = src.search(SearchQuery(page=3, catalog_id=22, price_from_cents=500, price_to_cents=1000))
    assert req.method == "POST" and req.url == "http://api.test/finder/search"
    assert req.json is not None
    assert req.json["filters"]["category"] == {"id": "22"}
    assert req.json["filters"]["ranges"] == {"price": {"min": 5, "max": 9}}
    assert (req.json["offset"], req.json["limit"]) == (70, 35)
    assert req.json["sort_by"] == "time" and req.json["sort_order"] == "desc"
    assert "ranges" not in (src.search(SearchQuery()).json or {})["filters"]
    assert euro_bounds(0, None) == (None, None)


def test_catalog_tree_is_mode_and_objects_only() -> None:
    cats = catalog_tree()
    roots = sorted(c.title for c in cats.values() if c.parent_id is None)
    assert roots == ["Famille", "Loisirs", "Maison & jardin", "Mode", "Électronique"]
    leaves = {c.id for c in cats.values() if c.is_leaf}
    assert 22 in leaves and len(leaves) == 27
    assert not leaves & {2, 9, 10, 33}  # voitures, ventes immobilières, locations, emploi


async def test_engine_scrapes_fake_leboncoin(clean: asyncpg.Pool) -> None:
    setup_logging("WARNING", persist=False)
    async with fake_leboncoin(("p1", "p2"), initial=4000, rate=10) as h:
        # Plafond bas : les tranches de prix atteignent le plafond et sont découpées.
        s = lbc_settings(h.url, list(h.proxies.values()), lbc_pagination_cap=70)
        engine = Engine(s, clean, {})
        task = asyncio.create_task(engine.run())
        try:
            await asyncio.sleep(8)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    row = await clean.fetchrow(
        "SELECT count(*) n, count(DISTINCT id) d, count(city) c, count(catalog_id) k,"
        " count(*) FILTER (WHERE platform <> 'leboncoin') other FROM items"
    )
    assert row is not None and row["n"] > 1000 and row["n"] == row["d"]
    assert row["c"] == row["n"] and row["k"] == row["n"] and row["other"] == 0
    cursors = await clean.fetch("SELECT DISTINCT platform, kind FROM scrape_cursors ORDER BY 2")
    assert [tuple(r) for r in cursors] == [("leboncoin", "backfill"), ("leboncoin", "catalog_feed")]
    assert await clean.fetchval("SELECT count(*) FROM scrape_cursors WHERE state = 'split'"), (
        "les tranches au plafond sont découpées"
    )
    assert await clean.fetchval("SELECT count(*) FROM catalogs WHERE platform = 'leboncoin'") == 32
    assert (
        await clean.fetchval("SELECT count(*) FROM proxy_state WHERE platform = 'leboncoin'") == 2
    )


async def _until(cond: object, limit_s: float) -> None:
    """Sonde l'état d'un autre composant (moteur, base) jusqu'à `limit_s` secondes."""

    async def wait() -> None:
        assert callable(cond)
        while not await cond():  # noqa: ASYNC110 (état d'un autre composant, sondé)
            await asyncio.sleep(0.05)

    await asyncio.wait_for(wait(), limit_s)


async def test_a_blocked_platform_halts_alone(clean: asyncpg.Pool) -> None:
    """Critère 4 : leboncoin bloqué -> son scraper s'arrête, celui de Vinted continue ; et un
    Vinted arrêté n'empêche pas leboncoin de tourner."""
    setup_logging("WARNING", persist=False)
    gov = dict(
        proxy_interval_s=0.2,
        proxy_interval_min_s=0.2,
        boost_min_interval_s=0.1,
        boost_tick_s=0.1,
        block_threshold=2,
        block_grace_s=0.2,
        proxy_cooldown_base_s=0.2,
        proxy_cooldown_max_s=0.4,
    )
    # Leboncoin a déjà subi un premier blocage (niveau 1) : le prochain l'arrête.
    await clean.execute("INSERT INTO rate_control (platform, level) VALUES ('leboncoin', 1)")
    async with (
        fake_vinted(("v1",), initial=20000, rate=20) as hv,
        fake_leboncoin(("l1",), initial=4000, rate=10) as hl,
    ):
        sv: dict[str, object] = {}
        sl: dict[str, object] = {}
        vinted = Engine(settings_for(hv.url, list(hv.proxies.values()), **gov), clean, sv)
        lbc = Engine(lbc_settings(hl.url, list(hl.proxies.values()), **gov), clean, sl)
        tasks = [asyncio.create_task(vinted.run()), asyncio.create_task(lbc.run())]

        async def count(p: str) -> int:
            return int(await clean.fetchval("SELECT count(*) FROM items WHERE platform = $1", p))

        try:
            await _until(lambda: _both_started(count), 20)
            hl.admin("/__admin/fail", proxy="*", status=403, seconds=120)

            async def lbc_halted() -> bool:
                return lbc.governor is not None and lbc.governor.halted

            await _until(lbc_halted, 40)
            v_before = await count("vinted")
            lbc_sent = sum(s.requests_total for s in lbc.proxies.slots)
            await asyncio.sleep(2.0)
            assert await count("vinted") > v_before, "Vinted continue pendant l'arrêt leboncoin"
            assert sum(s.requests_total for s in lbc.proxies.slots) == lbc_sent
            assert vinted.governor is not None and vinted.governor.level == 0
            levels: dict[str, int] = {
                r["platform"]: r["level"]
                for r in await clean.fetch("SELECT platform, level FROM rate_control")
            }
            assert levels.get("vinted", 0) == 0 and levels["leboncoin"] == 2
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # Inverse : Vinted arrêté (niveau 2 en base), leboncoin (débloqué) tourne.
    await clean.execute(
        "INSERT INTO rate_control (platform, level) VALUES ('vinted', 2), ('leboncoin', 0)"
        " ON CONFLICT (platform) DO UPDATE SET level = EXCLUDED.level"
    )
    async with (
        fake_vinted(("v1",), initial=20000, rate=20) as hv,
        fake_leboncoin(("l1",), initial=4000, rate=10) as hl,
    ):
        sv, sl = {}, {}
        vinted = Engine(settings_for(hv.url, list(hv.proxies.values()), **gov), clean, sv)
        lbc = Engine(lbc_settings(hl.url, list(hl.proxies.values()), **gov), clean, sl)
        tasks = [asyncio.create_task(vinted.run()), asyncio.create_task(lbc.run())]
        try:
            before = int(
                await clean.fetchval("SELECT count(*) FROM items WHERE platform = 'leboncoin'")
            )
            await asyncio.sleep(3.0)
            after = int(
                await clean.fetchval("SELECT count(*) FROM items WHERE platform = 'leboncoin'")
            )
            assert after > before, "leboncoin tourne pendant l'arrêt de Vinted"
            assert sum(s.requests_total for s in vinted.proxies.slots) == 0
            assert vinted.governor is not None and vinted.governor.halted
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def _both_started(count: object) -> bool:
    assert callable(count)
    return bool(await count("vinted") > 0 and await count("leboncoin") > 0)
