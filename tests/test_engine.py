from __future__ import annotations

import asyncio
import contextlib
import time

import asyncpg

from tests.fake_vinted.harness import fake_vinted
from vscan.config import Settings
from vscan.logs import SINK, setup_logging
from vscan.scraper.engine import Engine
from vscan.scraper.proxies import Outcome
from vscan.scraper.scheduler import Scheduler
from vscan.sources.base import SearchQuery


def settings_for(url: str, proxies: list[str], **kw: object) -> Settings:
    base: dict[str, object] = dict(
        vinted_web_url=url,
        vinted_api_url=url,
        proxy_urls=",".join(proxies),
        proxy_interval_s=0.02,
        proxy_interval_min_s=0.01,
        request_timeout_s=5,
        global_feed_interval_s=1.0,
        catalog_feed_min_interval_s=0.5,
        backfill_max_depth=1,
        catalog_refresh_interval_s=3600,
    )
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


BACKFILL_PAGES = "SELECT key, page FROM scrape_cursors WHERE kind = 'backfill'"


async def kv(pool: asyncpg.Pool, sql: str) -> dict[str, int]:
    return {r[0]: r[1] for r in await pool.fetch(sql)}


async def run_for(engine: Engine, seconds: float) -> None:
    task = asyncio.create_task(engine.run())
    await asyncio.sleep(seconds)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def test_engine_scrapes_resumes_and_survives_blocked_proxy(clean: asyncpg.Pool) -> None:
    setup_logging("WARNING", persist=False)
    async with fake_vinted(("p1", "p2"), initial=20000, rate=20) as h:
        s = settings_for(h.url, list(h.proxies.values()))
        h.admin("/__admin/fail", proxy="p2", status=429, seconds=3)
        engine = Engine(s, clean, {})
        await run_for(engine, 8)

        n = await clean.fetchval("SELECT count(*) FROM items")
        assert n > 2000
        with_cat = await clean.fetchval("SELECT count(*) FROM items WHERE catalog_id IS NOT NULL")
        assert with_cat > 1000
        # Chaque feuille du faux Vinted a eu au moins un passage de nouveautés.
        feeds = await clean.fetch(
            "SELECT key, runs, interval_s FROM scrape_cursors WHERE kind = 'catalog_feed'"
        )
        assert len(feeds) == 16 and all(r["runs"] >= 1 for r in feeds)
        # Le rattrapage avance et découpe les tranches qui atteignent le plafond de 960.
        states = {
            r[0]: r[1]
            for r in await clean.fetch(
                "SELECT state, count(*) FROM scrape_cursors WHERE kind = 'backfill' GROUP BY state"
            )
        }
        assert states.get("split", 0) >= 1
        # p2 a été bloqué puis mis en cooldown ; le scraper a continué sur p1.
        blocked = await clean.fetchval("SELECT coalesce(sum(http_429), 0) FROM metrics_minute")
        assert blocked >= 1
        assert await clean.fetchval("SELECT count(*) FROM proxy_state") == 2

        # Reprise : un nouveau moteur repart des curseurs en base, sans tout remettre à zéro.
        before = {
            r[0]: r[1]
            for r in await clean.fetch(
                "SELECT key, page FROM scrape_cursors WHERE kind = 'backfill'"
            )
        }
        sched = Scheduler(s, clean)
        await sched.load()
        assert {k: c.page for k, c in sched.cursors.items() if c.kind == "backfill"} == before
        assert any(p > 1 for p in before.values())
        await run_for(Engine(s, clean, {}), 2)
        after = {
            r[0]: r[1]
            for r in await clean.fetch(
                "SELECT key, page FROM scrape_cursors WHERE kind = 'backfill'"
            )
        }
        assert all(after.get(k, 0) >= p for k, p in before.items() if p > 1)
    assert (
        await clean.fetchval(
            "SELECT count(*) FROM (SELECT id FROM items GROUP BY id HAVING count(*) > 1) d"
        )
        == 0
    )


async def test_engine_waits_when_catalogs_unreachable_but_known(clean: asyncpg.Pool) -> None:
    setup_logging("WARNING", persist=False)
    await clean.execute(
        "INSERT INTO catalogs (id, title, depth, is_leaf, path) VALUES (3000, 'x', 1, true, 'x')"
    )
    s = settings_for("http://127.0.0.1:9", [], backfill_enabled=False)
    engine = Engine(s, clean, {})
    await asyncio.wait_for(engine.bootstrap(), 30)
    assert "feed:3000" in engine.scheduler.cursors
    await engine.fetcher.close()
    assert SINK.dropped == 0


async def test_blocked_proxy_page_is_retried_on_a_healthy_one(clean: asyncpg.Pool) -> None:
    """Un 429 sur un proxy ne met pas le flux en pause : la page est relancée sur un proxy sain
    (vérification finale du chantier : 60 s sans requête alors que deux proxies étaient sains)."""
    setup_logging("WARNING", persist=False)
    async with fake_vinted(("p1", "p2"), initial=3000) as h:
        s = settings_for(h.url, list(h.proxies.values()), backfill_enabled=False)
        engine = Engine(s, clean, {})
        await engine.bootstrap()
        h.admin("/__admin/fail", proxy="p1", status=429, seconds=60)
        # Le prochain proxy servi est p1 (bloqué) : on le force en tête de file.
        p1, p2 = engine.proxies.slots
        p2.next_at = p1.next_at + 0.5
        g = engine.scheduler.cursors["global"]
        await engine._feed(g)
        assert g.failures == 0 and g.last_run_at is not None, "flux en échec malgré p2 sain"
        assert p1.last_status == "429" and p2.last_status == "ok"
        await engine.fetcher.close()


async def test_no_retry_when_no_other_proxy_is_healthy(clean: asyncpg.Pool) -> None:
    """Sans autre proxy sain, pas de relance immédiate : l'échec est rendu et le curseur prend
    son backoff (jamais de boucle sans backoff)."""
    setup_logging("WARNING", persist=False)
    async with fake_vinted(("p1", "p2", "p3"), initial=3000) as h:
        s = settings_for(h.url, list(h.proxies.values()), backfill_enabled=False)
        engine = Engine(s, clean, {})
        await engine.bootstrap()
        h.admin("/__admin/fail", proxy="*", status=429, seconds=60)
        p1, p2, p3 = engine.proxies.slots
        p2.cooldown_until = p3.cooldown_until = time.monotonic() + 60
        g = engine.scheduler.cursors["global"]
        before = p1.requests_total
        # Une relance attendrait la fin d'un cooldown de 60 s : le délai la ferait échouer.
        await asyncio.wait_for(engine._feed(g), 10)
        assert g.failures == 1
        assert p1.requests_total - before == 1
        await engine.fetcher.close()


async def test_unreachable_proxy_is_not_retried_for_the_same_page(clean: asyncpg.Pool) -> None:
    """Une erreur réseau ne met pas tout de suite le proxy en cooldown : la relance doit quand
    même partir sur un autre proxy, pas revenir sur celui qui vient d'échouer (revue PR #12)."""
    setup_logging("WARNING", persist=False)
    async with fake_vinted(("p1", "p2"), initial=3000) as h:
        s = settings_for(h.url, list(h.proxies.values()), backfill_enabled=False)
        engine = Engine(s, clean, {})
        await engine.bootstrap()
        p1, p2 = engine.proxies.slots
        p1.url = "http://user:pass@127.0.0.1:1"  # rien n'écoute : connexion refusée
        p1.session_generation += 1
        # p1 redevient disponible (intervalle 0,02 s) bien avant p2 : sans exclusion, la
        # relance repartirait sur p1.
        p2.next_at = time.monotonic() + 1.0
        before = p1.requests_total
        r = await engine._fetch(SearchQuery(page=1), kind="global_feed")
        assert r.outcome is Outcome.OK and r.proxy == p2.label
        assert p1.requests_total - before == 1
        await engine.fetcher.close()
